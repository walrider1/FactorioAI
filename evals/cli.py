"""Evals for the brain bot: measured progress, stage by stage. See evals/README.md.

    python -m evals scan [RUN ...]                    saves of runs/local runs, with the stage each is good for
    python -m evals checkpoint add RUN:SAVE [--id ID] [--note TEXT]
    python -m evals run SCENARIO (--checkpoint ID | --seed N) [--profile rules|full] [--budget MIN] [--label TEXT]
    python -m evals suite NAME [--profile rules|full] [--label TEXT] [--parallel N] [--detach]
    python -m evals status | stop
    python -m evals score RUN_DIR [--scenario full] [--label TEXT] [--record]
    python -m evals backfill                          score every old runs/local run as scenario "full"
    python -m evals board                             rewrite evals/SCOREBOARD.md from evals/results.jsonl
    python -m evals compare REF_A REF_B [--profile P] REF = a label or a commit prefix

Eval games live in runs/eval (the stream's monitor and watchdog never look there). Each worker has its own Docker
slot (config/eval-worker<N>.yaml, container prefix fpeval<N>).
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import yaml

from . import score as sc

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "evals"
RUNS_LOCAL = ROOT / "runs" / "local"
EVAL_RUNS = ROOT / "runs" / "eval"
CKPT_STORE = EVAL_RUNS / "_checkpoints"
ACTIVE = EVAL_RUNS / "_active"
LOGS = EVAL_RUNS / "_logs"
STOP_SUITES = EVAL_RUNS / "_stop_suites"   # `evals stop` writes it: a running suite starts no more evals
RESULTS = HERE / "results.jsonl"
CKPTS = HERE / "checkpoints.yaml"
BOARD = HERE / "SCOREBOARD.md"
ARENA = ROOT / ".venv" / "Scripts" / "arena.exe"
PY = ROOT / ".venv" / "Scripts" / "python.exe"
NO_WINDOW = 0x08000000 | 0x00000200          # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
_launch_lock = threading.Lock()


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def cfg() -> dict:
    return yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))


def checkpoints() -> dict:
    if not CKPTS.exists():
        return {}
    return yaml.safe_load(CKPTS.read_text(encoding="utf-8")) or {}


def git_rev() -> tuple[str, bool]:
    try:
        rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                             timeout=20).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "bots", "arena", "lua", "evals/score.py"],
                               cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
        return rev or "unknown", bool(dirty)
    except (OSError, subprocess.SubprocessError):
        return "unknown", False


def live(run: Path) -> dict:
    try:
        return json.loads((run / "bot_live.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def record(row: dict) -> None:
    with open(RESULTS, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


def results() -> list[dict]:
    if not RESULTS.exists():
        return []
    out = []
    for line in RESULTS.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


# ---------------------------------------------------------------- checkpoints

def save_minute(state: dict) -> float:
    return float(state.get("tick") or 0) / sc.TICKS_PER_MIN


def find_run(ref: str) -> Path:
    """A run folder: a path, or a run id in runs/local or runs/eval (eval games make the newest checkpoints)."""
    p = Path(ref)
    if p.exists():
        return p
    for base in (RUNS_LOCAL, EVAL_RUNS):
        if (base / ref).exists():
            return base / ref
    sys.exit(f"no run {ref} in runs/local or runs/eval")


def era(run: Path) -> str:
    """zones: the floorplan path (worlds started with zones on); free: the older free-form path."""
    lv = live(run)
    if lv.get("zones"):
        return "zones"
    return "free" if lv else "?"


def cmd_scan(args) -> None:
    runs = [find_run(r) for r in args.runs] if args.runs else \
        sorted(p for p in RUNS_LOCAL.iterdir() if p.is_dir())
    for run in runs:
        saves = sorted((run / "saves").glob("*.session.json"), key=lambda p: save_minute(json.loads(
            p.read_text(encoding="utf-8")))) if (run / "saves").exists() else []
        if not saves:
            continue
        series, miles = sc.samples(run)
        if not series:
            continue
        print(f"\n{run.name}  ({era(run)})")
        last = None
        for p in saves:
            st = json.loads(p.read_text(encoding="utf-8"))
            name = st["name"]
            if not (run / "saves" / f"{name}.bot.pkl").exists() or not (run / "saves" / st["file"]).exists():
                continue
            m = save_minute(st)
            stage, r = sc.stage_at(series, miles, m)
            if args.all or stage != last:
                print(f"  {name:28s} min {m:6.0f}  {stage:12s} red {r['red']:5.1f} green {r['green']:5.1f} "
                      f"blue {r['blue']:4.1f} plastic {r['plastic']:5.1f}  miles {r['techs']}")
            last = stage


def cmd_checkpoint_add(args) -> None:
    run_id, _, save = args.ref.partition(":")
    run = find_run(run_id)
    st_path = run / "saves" / f"{save}.session.json"
    if not st_path.exists():
        sys.exit(f"no save {save} in {run}")
    st = json.loads(st_path.read_text(encoding="utf-8"))
    series, miles = sc.samples(run)
    m = save_minute(st)
    stage, r = sc.stage_at(series, miles, m)
    cid = args.id or f"{stage}-{run_id[-6:]}"
    dest = CKPT_STORE / cid
    dest.mkdir(parents=True, exist_ok=True)
    for f in (st["file"], f"{save}.session.json", f"{save}.bot.pkl", f"{save}.bot.json"):
        if (run / "saves" / f).exists():
            shutil.copy2(run / "saves" / f, dest / f)
    # what had been made by then: an eval from this checkpoint counts only what its own game makes after it
    (dest / "base.json").write_text(json.dumps({"minute": m, "totals": sc.totals_at(series, m), "rates": r}),
                                    encoding="utf-8")
    data = checkpoints()
    data[cid] = {"run": run_id, "save": save, "seed": st.get("seed"), "minute": round(m, 1), "stage": stage,
                 "era": era(run), "rates": r, "added": datetime.now().strftime("%Y-%m-%d"),
                 "note": args.note or ""}
    CKPTS.write_text("# Checkpoint library: saves the stage evals start from (files in runs/eval/_checkpoints/<id>,\n"
                     "# not in git; `python -m evals checkpoint add` copies them from runs/local).\n"
                     + yaml.safe_dump(data, sort_keys=True, allow_unicode=True), encoding="utf-8")
    say(f"checkpoint {cid}: {run_id}:{save} at minute {m:.0f}, stage {stage}, {r}")


# ---------------------------------------------------------------- running

def worker_config(w: int) -> Path:
    base = yaml.safe_load((ROOT / "config" / "competition-vet.yaml").read_text(encoding="utf-8"))
    f = base["factorio"]
    f.update(slots=1, container_prefix=f"fpeval{w}", rcon_base_port=27400 + 10 * w, game_base_port=34400 + 10 * w)
    base["gateway"]["port"] = 8800 + w
    path = ROOT / "config" / f"eval-worker{w}.yaml"
    path.write_text("# written by python -m evals: one eval game slot\n" + yaml.safe_dump(base, sort_keys=False),
                    encoding="utf-8")
    return path


def kill_tree(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=60)


def docker_clean(w: int) -> None:
    ids = subprocess.run(["docker", "ps", "-aq", "--filter", f"label=arena=fpeval{w}"], capture_output=True,
                         text=True, timeout=60).stdout.split()
    if ids:
        subprocess.run(["docker", "rm", "-f", *ids], capture_output=True, timeout=120)


def spent_today() -> float:
    today = datetime.now().strftime("%Y-%m-%d")
    return sum(float(r.get("cost_usd") or 0) for r in results()
               if r.get("profile") == "full" and str(r.get("started", "")).startswith(today))


def run_one(scenario: str, *, checkpoint: str | None = None, seed: int | None = None, profile: str = "rules",
            label: str = "", worker: int = 0, budget: float | None = None, suite: str = "") -> dict:
    conf = cfg()
    scen = dict(conf["scenarios"][scenario])
    if budget:
        scen["budget_min"] = float(budget)
    if profile == "full" and spent_today() >= conf["budget"]["eval_daily_usd"]:
        say(f"skip {scenario}: today's full-profile eval spend is past ${conf['budget']['eval_daily_usd']}")
        return {}
    rev, dirty = git_rev()
    eval_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
    LOGS.mkdir(parents=True, exist_ok=True)
    ACTIVE.mkdir(parents=True, exist_ok=True)
    cfg_path = worker_config(worker)
    docker_clean(worker)
    argv = [str(ARENA), "--config", str(cfg_path), "local-run", "--runs-dir", "runs/eval", "--monitor", "0",
            "--no-replay-page", "--backend", "factorio", *conf["profiles"][profile]["flags"]]
    start_min = 0.0
    if checkpoint:
        ck = checkpoints().get(checkpoint)
        if ck is None:
            sys.exit(f"no checkpoint {checkpoint} in {CKPTS}")
        src = CKPT_STORE / checkpoint
        if not src.exists():
            sys.exit(f"checkpoint files missing: {src} (python -m evals checkpoint add {ck['run']}:{ck['save']})")
        run_dir = EVAL_RUNS / eval_id
        (run_dir / "saves").mkdir(parents=True)
        for f in src.iterdir():
            shutil.copy2(f, run_dir / ("eval_base.json" if f.name == "base.json" else f"saves/{f.name}"))
        start_min = float(ck["minute"])
        argv += ["--resume", f"{eval_id}:{ck['save']}"]
        where = checkpoint
    else:
        seed = seed or conf["seeds"][0]
        argv += ["--task", "freeplay-open", "--seed", str(seed)]
        run_dir = None
        where = f"seed {seed}"
    log_path = LOGS / f"{eval_id}.log"
    with _launch_lock:                  # a fresh game's folder is named by the arena: find it before the next starts
        before = {p.name for p in EVAL_RUNS.iterdir() if p.is_dir()}
        # this checkout's arena and bots first: the venv is shared (a junction to freeplay's), and its editable
        # install points arena.exe at freeplay\, the stream's checkout. Before 2026-12-06 every eval ran that code
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in (str(ROOT), os.environ.get("PYTHONPATH")) if p)}
        proc = subprocess.Popen(argv, cwd=ROOT, stdout=open(log_path, "ab"), stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, env=env)
        say(f"[w{worker}] {scenario} on {where} ({profile}, budget {scen['budget_min']:g} min) pid {proc.pid}")
        if run_dir is None:
            t0 = time.time()
            while run_dir is None and time.time() - t0 < 600 and proc.poll() is None:
                new = [p for p in EVAL_RUNS.iterdir() if p.is_dir() and p.name not in before
                       and not p.name.startswith("_")]
                if new:
                    run_dir = max(new, key=lambda p: p.stat().st_mtime)
                time.sleep(3)
            if run_dir is None:
                kill_tree(proc.pid)
                docker_clean(worker)
                row = {"eval_id": eval_id, "scenario": scenario, "where": where, "profile": profile,
                       "commit": rev, "dirty": dirty, "label": label, "suite": suite, "status": "no_start",
                       "pass": False, "started": datetime.now().isoformat(timespec="seconds"),
                       "log": str(log_path.relative_to(ROOT))}
                record(row)
                return row
    act = ACTIVE / f"{eval_id}.json"
    act.write_text(json.dumps({"eval_id": eval_id, "run": str(run_dir), "pid": proc.pid, "worker": worker,
                               "scenario": scenario, "where": where, "profile": profile, "start_min": start_min,
                               "budget_min": scen["budget_min"], "started": time.time()}), encoding="utf-8")
    started = datetime.now().isoformat(timespec="seconds")
    status = "ended_early"
    b = conf["budget"]
    last_min, last_move, stop_at = None, time.time(), None
    try:
        while proc.poll() is None:
            time.sleep(15)
            lv = live(run_dir)
            gm = lv.get("game_minute")
            if gm is not None and gm != last_min:
                last_min, last_move = gm, time.time()
            if (run_dir / "_stop_eval").exists() and stop_at is None:
                (run_dir / "control.json").write_text(json.dumps({"cmd": "stop", "at": time.time()}),
                                                      encoding="utf-8")
                stop_at, status = time.time(), "stopped"
            if stop_at is None and gm is not None and float(gm) - start_min >= scen["budget_min"]:
                (run_dir / "control.json").write_text(json.dumps({"cmd": "stop", "at": time.time()}),
                                                      encoding="utf-8")
                stop_at, status = time.time(), "done"
                say(f"[w{worker}] {scenario} on {where}: budget reached at minute {gm:.0f}; asking the bot to stop")
            if stop_at is not None and time.time() - stop_at > b["stop_grace_real_min"] * 60:
                say(f"[w{worker}] did not stop in time: ending it")
                break
            if stop_at is None and time.time() - last_move > b["stall_real_min"] * 60:
                status = "stalled"
                say(f"[w{worker}] {scenario} on {where}: no game progress for {b['stall_real_min']} min: ending it")
                break
    finally:
        if proc.poll() is None:
            kill_tree(proc.pid)
        docker_clean(worker)
        act.unlink(missing_ok=True)
    m = sc.score(run_dir, scen, start=start_min if checkpoint else None)
    if status == "ended_early" and m.get("played_min", 0) >= scen["budget_min"] - 1:
        status = "done"
    if not m.get("scored"):
        status = "no_data"              # the game never answered a stats call: it did not really play
    row = {"eval_id": eval_id, "scenario": scenario, "where": where, "profile": profile, "commit": rev,
           "dirty": dirty, "label": label, "suite": suite, "status": status, "started": started,
           "ended": datetime.now().isoformat(timespec="seconds"), "run": str(run_dir.relative_to(ROOT)),
           "log": str(log_path.relative_to(ROOT)), **m}
    if status != "done":
        row["pass"] = False
    record(row)
    say(f"[w{worker}] {scenario} on {where}: {status}, pass={row['pass']}, t_target={row.get('t_target')}, "
        f"end rates {row.get('end_rates')}, dead {row.get('dead_min')}, ${row.get('cost_usd')}")
    write_board()
    return row


def cmd_run(args) -> None:
    if not args.checkpoint and not args.seed and cfg()["scenarios"][args.scenario]["start"] != "fresh":
        sys.exit(f"{args.scenario} starts from a checkpoint: give --checkpoint")
    run_one(args.scenario, checkpoint=args.checkpoint, seed=args.seed, profile=args.profile, label=args.label,
            worker=args.worker, budget=args.budget)


def cmd_suite(args) -> None:
    if args.detach:
        detach([a for a in sys.argv[1:] if a != "--detach"])
        return
    conf = cfg()
    items = list(conf["suites"][args.name])
    n = args.parallel or conf["budget"]["parallel"]
    say(f"suite {args.name}: {len(items)} evals, {n} at a time, profile {args.profile}, label {args.label!r}")
    queue = list(items)
    lock = threading.Lock()
    began = time.time()

    def worker(w: int) -> None:
        while True:
            with lock:
                if not queue or (STOP_SUITES.exists() and STOP_SUITES.stat().st_mtime > began):
                    return                  # `python -m evals stop`: no more evals start
                it = queue.pop(0)
            try:
                run_one(it["scenario"], checkpoint=it.get("checkpoint"), seed=it.get("seed"), profile=args.profile,
                        label=args.label, worker=w, budget=it.get("budget_min"), suite=args.name)
            except Exception as exc:  # noqa: BLE001 - one broken eval must not end the suite
                say(f"[w{w}] {it} failed to run: {exc!r}")
            time.sleep(5)

    threads = [threading.Thread(target=worker, args=(args.first_worker + w,)) for w in range(n)]
    for t in threads:
        t.start()
        time.sleep(20)                  # stagger the game boots
    for t in threads:
        t.join()
    write_board()
    say(f"suite {args.name} done: see {BOARD.relative_to(ROOT)}")


def detach(argv: list[str]) -> None:
    """Start `python -m evals <argv>` in its own process (outlives this shell and the Claude app); log in runs/eval."""
    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / f"suite-{time.strftime('%Y%m%d-%H%M%S')}.log"
    inner = f'"{PY}" -m evals {" ".join(argv)} > "{log}" 2>&1'
    cmd = f'cmd.exe /c "{inner}"'
    ps = ("$si = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow = [uint16]0}; "
          f"$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{{CommandLine = '{cmd}'; "
          f"CurrentDirectory = '{ROOT}'; ProcessStartupInformation = $si}}; \"pid=$($r.ProcessId) rv=$($r.ReturnValue)\"")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60)
    say(f"detached: {out.stdout.strip()} log {log.relative_to(ROOT)}")


def cmd_status(args) -> None:
    acts = sorted(ACTIVE.glob("*.json")) if ACTIVE.exists() else []
    if not acts:
        print("no eval running")
    for a in acts:
        d = json.loads(a.read_text(encoding="utf-8"))
        lv = live(Path(d["run"]))
        gm = float(lv.get("game_minute") or d["start_min"])
        print(f"{d['eval_id']} w{d['worker']} {d['scenario']} on {d['where']} ({d['profile']}): "
              f"{gm - d['start_min']:.0f}/{d['budget_min']:g} game min, {lv.get('status', '?')}, "
              f"{(time.time() - d['started']) / 60:.0f} real min")


def cmd_stop(args) -> None:
    STOP_SUITES.parent.mkdir(parents=True, exist_ok=True)
    STOP_SUITES.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")   # suites start nothing new
    for a in (sorted(ACTIVE.glob("*.json")) if ACTIVE.exists() else []):
        d = json.loads(a.read_text(encoding="utf-8"))
        (Path(d["run"]) / "_stop_eval").write_text("stop", encoding="utf-8")
        print("stop asked:", d["eval_id"])


# ---------------------------------------------------------------- scoring and the board

def cmd_score(args) -> None:
    run = Path(args.run_dir)
    run = run if run.exists() else RUNS_LOCAL / args.run_dir
    scen = dict(cfg()["scenarios"][args.scenario])
    if args.budget:
        scen["budget_min"] = args.budget
    m = sc.score(run, scen, start=args.start)
    row = {"eval_id": run.name, "scenario": args.scenario, "where": f"run {run.name}", "profile": args.profile,
           "commit": args.commit or "", "dirty": False, "label": args.label, "suite": "", "status": "done",
           "started": datetime.fromtimestamp(run.stat().st_ctime).isoformat(timespec="seconds"),
           "run": str(run), **m}
    print(json.dumps(row, indent=1))
    if args.record:
        record(row)
        write_board()


def cmd_backfill(args) -> None:
    have = {(r.get("eval_id"), r.get("scenario")) for r in results()}
    scen = cfg()["scenarios"]["full"]
    for run in sorted(p for p in RUNS_LOCAL.iterdir() if p.is_dir()):
        if (run.name, "full") in have:
            continue
        lv = live(run)
        if float(lv.get("game_minute") or 0) < 120:
            continue
        m = sc.score(run, scen, start=0.0)
        if not m.get("scored"):
            continue
        row = {"eval_id": run.name, "scenario": "full", "where": f"seed {_seed(run)}", "profile": "stream",
               "commit": "history", "dirty": False, "label": f"history-{era(run)}", "suite": "",
               "status": "done", "started": _run_date(run.name), "run": str(run.relative_to(ROOT)), **m}
        record(row)
        say(f"{run.name} ({era(run)}): {m['points']} points, reached {m['reached'][-3:]}")
    write_board()


def _seed(run: Path):
    try:
        return json.loads((run / "launch.json").read_text(encoding="utf-8"))["argv"][-1]
    except Exception:  # noqa: BLE001
        return "?"


def _run_date(name: str) -> str:
    try:
        return datetime.strptime(name[:15], "%Y%m%d-%H%M%S").isoformat(timespec="seconds")
    except ValueError:
        return ""


def group_key(r: dict) -> str:
    return f"{r.get('label') or '-'} @ {r.get('commit')}{'+' if r.get('dirty') else ''}"


def summarize(rows: list[dict]) -> dict:
    """Per scenario: passes / evals, median minutes to target (passes only), median points, worst dead minutes."""
    out = {}
    for s in sorted({r["scenario"] for r in rows}):
        rs = [r for r in rows if r["scenario"] == s and r.get("status") in ("done", "stopped", "stalled",
                                                                            "ended_early", "no_start")]
        if not rs:
            continue
        ts = [r["t_target"] for r in rs if r.get("pass") and r.get("t_target") is not None]
        dead = [max((r.get("dead_min") or {}).values(), default=0) for r in rs]
        out[s] = {"pass": sum(1 for r in rs if r.get("pass")), "n": len(rs),
                  "t_med": round(statistics.median(ts), 1) if ts else None,
                  "points_med": round(statistics.median([r.get("points") or 0 for r in rs])),
                  "dead_max": max(dead, default=0),
                  "fail_min_med": round(statistics.median([r.get("failed_goal_min") or 0 for r in rs]), 1),
                  "cost": round(sum(float(r.get("cost_usd") or 0) for r in rs), 2)}
    return out


def write_board() -> None:
    rows = results()
    lines = ["# Eval scoreboard", "",
             "Written by `python -m evals board` from evals/results.jsonl. Don't edit it by hand.",
             "Every minute is a game minute from the eval's start. \"pass\" = passes / evals.", ""]
    order = ["boot", "red-to-green", "green-to-plastic", "blue-chain", "full"]
    for profile in ("rules", "full", "stream"):
        prow = [r for r in rows if r.get("profile") == profile]
        if not prow:
            continue
        lines += [f"## Profile: {profile}", "",
                  "| batch (label @ commit) | date | " + " | ".join(order) + " |",
                  "|---|---|" + "---|" * len(order)]
        groups: dict[str, list[dict]] = {}
        for r in prow:
            groups.setdefault(group_key(r), []).append(r)
        recent = sorted(groups.items(), key=lambda kv: max(str(r.get("started", "")) for r in kv[1]),
                        reverse=True)[:15]
        for key, rs in recent:
            s = summarize(rs)
            cells = []
            for name in order:
                v = s.get(name)
                if not v:
                    cells.append("")
                    continue
                txt = f"{v['pass']}/{v['n']}"
                if v["t_med"] is not None:
                    txt += f", {v['t_med']:g} min"
                if name == "full":
                    txt += f", {v['points_med']} pts"
                if v["dead_max"]:
                    txt += f", dead {v['dead_max']:g}"
                cells.append(txt)
            date = max(str(r.get("started", ""))[:10] for r in rs)
            lines.append(f"| {key} | {date} | " + " | ".join(cells) + " |")
        lines.append("")
    lines += ["## Last 25 evals", "",
              "| started | scenario | where | profile | batch | status | pass | to target | end rates /min | dead min | "
              "failed-goal min | $ |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: str(r.get("started", "")), reverse=True)[:25]:
        rates = ", ".join(f"{k} {v:g}" for k, v in (r.get("end_rates") or {}).items()
                          if k in ("red", "green", "blue", "purple", "yellow", "plastic-bar"))
        dead = ", ".join(f"{k} {v:g}" for k, v in (r.get("dead_min") or {}).items())
        lines.append(f"| {str(r.get('started', ''))[:16]} | {r['scenario']} | {r.get('where', '')} | "
                     f"{r.get('profile')} | {group_key(r)} | {r.get('status')} | {'yes' if r.get('pass') else 'no'} | "
                     f"{r.get('t_target') if r.get('t_target') is not None else ''} | {rates} | {dead} | "
                     f"{r.get('failed_goal_min', '')} | {r.get('cost_usd', '')} |")
    BOARD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def cmd_board(args) -> None:
    write_board()
    print(BOARD.read_text(encoding="utf-8"))


def cmd_compare(args) -> None:
    rows = [r for r in results() if not args.profile or r.get("profile") == args.profile]

    def pick(ref: str) -> list[dict]:
        return [r for r in rows if r.get("label") == ref or str(r.get("commit", "")).startswith(ref)]
    a, b = summarize(pick(args.a)), summarize(pick(args.b))
    if not a or not b:
        sys.exit(f"no results for {args.a if not a else args.b}")
    print(f"{'scenario':18s} {'A ' + args.a:>24s} {'B ' + args.b:>24s}  verdict")
    worse = False
    for s in sorted(set(a) | set(b)):
        va, vb = a.get(s), b.get(s)
        if not va or not vb:
            print(f"{s:18s} {'-' if not va else va['pass']:>24} {'-' if not vb else vb['pass']:>24}")
            continue
        ra, rb = va["pass"] / va["n"], vb["pass"] / vb["n"]
        verdict = "better" if rb > ra else "WORSE" if rb < ra else "same pass rate"
        if rb == ra and va["t_med"] and vb["t_med"]:
            d = vb["t_med"] - va["t_med"]
            verdict = f"faster by {-d:g} min" if d < -5 else f"SLOWER by {d:g} min" if d > 15 else verdict
        if vb["dead_max"] > max(va["dead_max"], 15):
            verdict += f"; science dead {vb['dead_max']:g} min"
        worse = worse or "WORSE" in verdict or "SLOWER" in verdict or "dead" in verdict
        fa = f"{va['pass']}/{va['n']} t={va['t_med']} pts={va['points_med']}"
        fb = f"{vb['pass']}/{vb['n']} t={vb['t_med']} pts={vb['points_med']}"
        print(f"{s:18s} {fa:>24s} {fb:>24s}  {verdict}")
    print("\nverdict:", "B is worse somewhere: do not ship it as is" if worse else "B is no worse")


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    ap = argparse.ArgumentParser(prog="python -m evals", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scan")
    p.add_argument("runs", nargs="*")
    p.add_argument("--all", action="store_true", help="every save, not only where the stage changes")
    p.set_defaults(fn=cmd_scan)
    p = sub.add_parser("checkpoint")
    s2 = p.add_subparsers(dest="sub", required=True)
    q = s2.add_parser("add")
    q.add_argument("ref", help="RUN_ID:SAVE_NAME from runs/local")
    q.add_argument("--id")
    q.add_argument("--note")
    q.set_defaults(fn=cmd_checkpoint_add)
    p = sub.add_parser("run")
    p.add_argument("scenario")
    p.add_argument("--checkpoint")
    p.add_argument("--seed", type=int)
    p.add_argument("--profile", default="rules", choices=["rules", "full"])
    p.add_argument("--budget", type=float)
    p.add_argument("--label", default="")
    p.add_argument("--worker", type=int, default=0)
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("suite")
    p.add_argument("name")
    p.add_argument("--profile", default="rules", choices=["rules", "full"])
    p.add_argument("--label", default="")
    p.add_argument("--parallel", type=int)
    p.add_argument("--first-worker", type=int, default=0, help="game slots from here on (another checkout's suite has the first)")
    p.add_argument("--detach", action="store_true")
    p.set_defaults(fn=cmd_suite)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("stop").set_defaults(fn=cmd_stop)
    p = sub.add_parser("score")
    p.add_argument("run_dir")
    p.add_argument("--scenario", default="full")
    p.add_argument("--start", type=float)
    p.add_argument("--budget", type=float)
    p.add_argument("--profile", default="stream")
    p.add_argument("--commit", default="")
    p.add_argument("--label", default="")
    p.add_argument("--record", action="store_true")
    p.set_defaults(fn=cmd_score)
    sub.add_parser("backfill").set_defaults(fn=cmd_backfill)
    sub.add_parser("board").set_defaults(fn=cmd_board)
    p = sub.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--profile")
    p.set_defaults(fn=cmd_compare)
    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
