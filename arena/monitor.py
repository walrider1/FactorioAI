"""The live monitor: a read-only page of what every run on this machine is doing.

    arena monitor                 -> http://127.0.0.1:8730   (every run under runs/)
    arena local-run ... --monitor -> the same page, started next to the run (on by default)
    http://127.0.0.1:8730/overlay -> the stream overlay for OBS (follows the run that is playing; ?run=ID pins one)
    http://127.0.0.1:8730/screen  -> full-screen stream cards (?mode=upgrading|bugs|starting|between|brb|ending)

It only reads files the server and the bot already write into each run's folder:

    meta.json, result.json    the server: task, map, final score
    actions.jsonl             the server: every API call with its result, budgets and live score
    bot_live.json             the brain bot: current goal, activity, strategist, base (bots/brain/telemetry.py)
    bot_events.jsonl          the brain bot: strategist calls, goals, milestones

Organizer-only: it binds to 127.0.0.1 and serves nothing a team sends. Other bots show their API calls,
budgets and score; the brain bot also shows its thinking.

Saves (brain bot on the factorio backend): the Saves tab lists runs/<id>/saves and can ask a running bot to
save, or to save and stop (it writes control.json; the bot takes it between goals), and can carry a stopped run
on from any save (it starts `arena local-run --resume <id>:<save>` with the flags in the run's launch.json).
Those requests need the X-Arena-Monitor header and a localhost Host, so another web page cannot send them.
"""

from __future__ import annotations

import bisect
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = Path(__file__).with_name("monitor.html")
OVERLAY = Path(__file__).with_name("overlay.html")      # the stream overlay (an OBS browser source)
SCREENS = Path(__file__).with_name("screens.html")      # full-screen stream cards: /screen?mode=upgrading|bugs|...
RUN_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
TAIL_BYTES = 400_000


def _json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _tail_lines(path: Path, nbytes: int = TAIL_BYTES) -> list[dict]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - nbytes))
            chunk = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    lines = chunk.splitlines()
    if size > nbytes and lines:
        lines = lines[1:]                     # the first line was cut in half
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def _head_scan(path: Path, max_lines: int = 40) -> dict | None:
    """The run's first scan (ore patches and water), from the start of the action log."""
    try:
        with open(path, encoding="utf-8") as fh:
            for _ in range(max_lines):
                line = fh.readline()
                if not line:
                    break
                row = json.loads(line)
                if row.get("action", {}).get("type") == "scan" and row.get("ok"):
                    return row.get("data")
    except (OSError, ValueError):
        pass
    return None


# ---------------------------------------------------------------- real time, for the people watching
# The bot thinks in game time; viewers see real time since the run started. A run's action log stamps every action
# with the wall clock ("t") and the game tick ("tick_after"), so it maps one to the other. Real time counts only
# while the run plays: a gap of more than GAP seconds between actions (stopped, saved, resumed later) adds nothing.
GAP = 120.0
CLOCK_LOCK = threading.Lock()        # one reader at a time: a page polls again while the first read of a long log runs
_T_RE = re.compile(rb'"t":([0-9]+(?:\.[0-9]+)?)')
_TICK_RE = re.compile(rb'"tick_after":([0-9]+)')


class RealClock:
    """Game tick -> real seconds played, read incrementally from a run's actions.jsonl."""

    def __init__(self, path: Path):
        self.path, self.off = path, 0
        self.ticks: list[int] = []
        self.real: list[float] = []          # real seconds played at each sample
        self.last_t: float | None = None
        self.played = 0.0
        self.earned: dict[str, float] = {}   # achievement id -> the game minute the log first shows it

    def update(self) -> "RealClock":
        try:
            size = self.path.stat().st_size
            if size < self.off:              # a new file: start over
                self.__init__(self.path)
            if size == self.off:
                return self
            with open(self.path, "rb") as fh:
                fh.seek(self.off)
                chunk = fh.read()
        except OSError:
            return self
        end = chunk.rfind(b"\n")
        if end < 0:
            return self
        self.off += end + 1
        for line in chunk[:end].split(b"\n"):
            mt, mk = _T_RE.search(line), _TICK_RE.search(line)
            if not mt:
                continue
            t = float(mt.group(1))
            if self.last_t is not None:
                self.played += min(max(0.0, t - self.last_t), GAP)
            self.last_t = t
            if mk:
                tick = int(mk.group(1))
                if not self.ticks or tick >= self.ticks[-1]:
                    self.ticks.append(tick)
                    self.real.append(self.played)
            if b'"type":"stats"' in line[:400]:
                try:
                    self._earn(json.loads(line).get("data") or {})
                except (ValueError, TypeError, AttributeError):
                    pass                     # a cut or odd line
        return self

    def _earn(self, stats: dict) -> None:
        """The game's milestones, and the packs machines made (hand-crafted ones left out), from a production
        reading. The log only grows, so what is earned stays earned through bot restarts and save reloads."""
        for mid, tick in dict(stats.get("milestones") or {}).items():
            self.earned.setdefault(mid, tick / 3600)
        items = dict(stats.get("items") or {})
        for aid, pack in MACHINE_MADE.items():
            row = items.get(pack) or {}
            if (row.get("made") or 0) - (row.get("hand_made") or 0) >= MACHINE_MADE_BAR:
                self.earned.setdefault(aid, stats["tick"] / 3600)

    def now(self, wall: float) -> float:
        """Real seconds played up to `wall` (the clock runs on while actions keep coming)."""
        if self.last_t is None:
            return 0.0
        return self.played + (min(wall - self.last_t, GAP) if wall - self.last_t < GAP else 0.0)

    def at_tick(self, tick: float) -> float | None:
        if not self.ticks:
            return None
        import bisect
        i = bisect.bisect_left(self.ticks, tick)
        if i <= 0:
            return self.real[0]
        if i >= len(self.ticks):
            return self.real[-1]
        t0, t1 = self.ticks[i - 1], self.ticks[i]
        r0, r1 = self.real[i - 1], self.real[i]
        return r0 + (r1 - r0) * ((tick - t0) / (t1 - t0) if t1 > t0 else 0.0)

    def ratio(self) -> float:
        """Real seconds per game second lately (to turn recent game durations into real ones)."""
        n = len(self.ticks)
        if n < 2:
            return 1.0
        j = max(0, n - 400)
        dt, dr = self.ticks[-1] - self.ticks[j], self.real[-1] - self.real[j]
        return (dr / (dt / 60.0)) if dt > 0 else 1.0


def real_minutes(clock: RealClock, game_minutes: dict) -> dict:
    out = {}
    for k, v in (game_minutes or {}).items():
        if isinstance(v, (int, float)):
            r = clock.at_tick(v * 3600)
            if r is not None:
                out[k] = round(r / 60, 2)
    return out


def last_action(tail: list[dict]) -> dict:
    """What the action log says the bot did last: wall time, game tick, a verb and its object, and where the
    character is. Lets the overlay stay right while a bot works without reporting (Atlas's opening)."""
    out: dict = {}
    for r in reversed(tail):
        a = r.get("action") or {}
        d = r.get("data") or {}
        tick = r.get("tick_after") or d.get("tick")
        if tick and "tick" not in out:
            out["tick"] = tick
        if "acted" not in out and a.get("type") not in (None, "observe", "stats", "scan"):
            out["acted"] = r.get("t")
            out["act"] = a.get("type")
            techs = a.get("techs") if isinstance(a.get("techs"), list) else [a.get("tech")]
            out["act_what"] = a.get("entity") or a.get("recipe") or a.get("item") or (techs[0] if techs else None)
        pos = d.get("position") if isinstance(d.get("position"), dict) else None
        if pos and "act_pos" not in out:
            out["act_pos"] = [round(pos["x"], 1), round(pos["y"], 1)]
        if len(out) >= 5:
            break
    return out


def _short_action(a: dict) -> str:
    t = a.get("type", "?")
    if t == "batch":
        ops = a.get("ops") or []
        kinds = sorted({o.get("type") for o in ops})
        return f"{len(ops)} ops: {', '.join(kinds)}"
    keep = {k: v for k, v in a.items() if k != "type" and v not in (None, False, [], "full", 2000)}
    for k in ("x", "y", "x1", "y1", "x2", "y2"):
        if isinstance(keep.get(k), float):
            keep[k] = round(keep[k], 1)
    return " ".join(f"{k}={v}" for k, v in keep.items())[:120]


# What viewers see earned, along the road to the rocket: (id, label on the ladder or None, name, what it means).
# One with a label is a stage of the ladder; the others only pop up. The ids are the task's milestones, plus the three
# below. Milestones the crew earns by hand (the first technologies, researched with hand-crafted packs) are left out.
ACHIEVEMENTS = [
    ("power-on", "Power", "Power on", "The first steam engine is making electricity"),
    ("red-auto", "Red sci", "Red science automated", "Machines make it on their own, not by hand"),
    ("green-auto", "Green sci", "Green science automated", "Machines make it on their own, not by hand"),
    ("oil", "Oil", "Oil is flowing", "The first pumpjack is bringing up crude oil"),
    ("plastics", None, "Plastic unlocked", "The labs worked out how to make it from oil and coal"),
    ("plastic-auto", "Plastic", "Plastic automated", "Chemical plants make 30 bars a minute"),
    ("blue-tech", None, "Blue science unlocked", "The labs are done: now it needs a factory"),
    ("blue-auto", "Blue sci", "Blue science automated", "Machines make it on their own, not by hand"),
    ("purple-tech", None, "Purple science unlocked", "The labs are done: now it needs a factory"),
    ("purple-made", "Purple sci", "Purple science automated", "Machines have made the first 50 packs"),
    ("yellow-tech", None, "Yellow science unlocked", "The labs are done: now it needs a factory"),
    ("yellow-made", "Yellow sci", "Yellow science automated", "Machines have made the first 50 packs"),
    ("silo", "Silo tech", "Rocket silo unlocked", "The last research before the rocket is done"),
    ("silo-built", "Silo", "Rocket silo built", "Now it needs 100 rocket parts"),
    ("rocket", "Launch", "Rocket launched", "From nothing to space"),
]
STAGES = [a[0] for a in ACHIEVEMENTS if a[1]]
# The purple and yellow milestones ask for 10 a minute, more than their first factories are built for (6): run
# 20261204-125903 made 768 purple packs without one. Their stage is the first packs machines made instead.
MACHINE_MADE = {"purple-made": "production-science-pack", "yellow-made": "utility-science-pack"}
MACHINE_MADE_BAR = 50


def earned(live: dict) -> dict[str, float]:
    """Achievement id -> game minute, from the bot's live file: the game's milestones and the bot's silo stamp.
    RealClock.earned (the action log) has the rest, and goes first where both know."""
    out = {k: v / 3600 for k, v in (live.get("milestones") or {}).items() if isinstance(v, (int, float))}
    silo = (live.get("stage_minutes") or {}).get("Silo built")
    return {**out, "silo-built": silo} if isinstance(silo, (int, float)) else out


def in_order(got: dict[str, float]) -> dict[str, float]:
    """The ladder is one line: reaching a stage clears every earlier one, at that minute if not sooner."""
    out, t = dict(got), float("inf")
    for aid in reversed(STAGES):
        t = min(t, got.get(aid, t))
        if t < float("inf"):
            out[aid] = t
    return out


def achievements(got: dict[str, float], clock: RealClock) -> list[dict]:
    """The overlay's achievements in road order; `at` is in real minutes. The stage in hand is the one after the
    furthest reached."""
    got = in_order(got)
    real = real_minutes(clock, got)
    far = max((i for i, aid in enumerate(STAGES) if aid in got), default=-1)
    now = STAGES[far + 1] if far + 1 < len(STAGES) else None
    return [{"id": aid, "short": label, "name": name, "line": line, "done": aid in got, "at": real.get(aid),
             "status": "done" if aid in got else "now" if aid == now else "todo"}
            for aid, label, name, line in ACHIEVEMENTS]


def personal_best(runs: list[tuple[str, dict]]) -> dict | None:
    """The run to race (it got furthest down the road; the earlier one there on a tie) and the best time any run
    ever cleared each stage in (a "gold" split beats it). `runs` is [(run id, its splits)], the live run left out."""
    best: dict[str, float] = {}
    pb = None
    for rid, sp in runs:
        sp = {k: v for k, v in sp.items() if k in STAGES}
        if not sp:
            continue
        for k, v in sp.items():
            best[k] = min(best.get(k, v), v)
        far = max(STAGES.index(k) for k in sp)
        key = (far, -sp[STAGES[far]])
        if pb is None or key > pb[0]:
            pb = (key, rid, sp)
    if pb is None:
        return None
    return {"run": pb[1], "splits": pb[2], "best": best, "runs": sum(1 for _, sp in runs if sp)}


SAVE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ROOT = Path(__file__).resolve().parent.parent


def saves(d: Path) -> list[dict]:
    """A run's saves, newest first: the game, the session and the bot's state under one name."""
    folder = d / "saves"
    out = []
    for st in sorted(folder.glob("*.session.json"), key=lambda p: p.stat().st_mtime, reverse=True) \
        if folder.exists() else []:
        name = st.name[:-len(".session.json")]
        info, bot = _json(st) or {}, _json(folder / f"{name}.bot.json") or {}
        out.append({"name": name, "minute": round((info.get("tick") or 0) / 3600, 1), "saved_at": info.get("saved_at"),
                    "kind": bot.get("kind"), "milestones": len(bot.get("milestones") or []),
                    "sites": bot.get("sites"), "complete": (folder / f"{name}.zip").exists()
                    and (folder / f"{name}.bot.pkl").exists()})
    return out


def _running(d: Path) -> bool:
    live = _json(d / "bot_live.json") or {}
    return not (d / "result.json").exists() and live.get("status") in ("playing", "starting") \
        and time.time() - live.get("updated", 0) < 60


def request_control(d: Path, cmd: str) -> dict:
    if cmd not in ("save", "stop"):
        return {"ok": False, "error": "cmd is save or stop"}
    if not _running(d):
        return {"ok": False, "error": "the run is not playing"}
    (d / "control.json").write_text(json.dumps({"cmd": cmd, "at": time.time()}), encoding="utf-8")
    return {"ok": True, "note": "the bot saves at its next safe point, between goals"}


def request_resume(d: Path, save: str) -> dict:
    """Start `arena local-run --resume` for a stopped run, in its own process (it outlives this page)."""
    if _running(d):
        return {"ok": False, "error": "the run is still playing: stop it first"}
    if not SAVE_NAME.match(save or "") or not any(s["name"] == save and s["complete"] for s in saves(d)):
        return {"ok": False, "error": f"no complete save {save!r}"}
    launch = _json(d / "launch.json") or {}
    argv = [a for a in launch.get("argv") or [] if isinstance(a, str)]
    if "local-run" not in argv:
        return {"ok": False, "error": "this run has no launch.json (start it with arena local-run)"}
    log_path = d / f"resume-{time.strftime('%Y%m%d-%H%M%S')}.log"
    cmd = [sys.executable, "-c", "import sys; from arena.cli import main; main(sys.argv[1:])",
           *argv, "--resume", f"{d.name}:{save}", "--monitor", "0"]
    # no console window (DETACHED_PROCESS made every console child, like docker, open its own window)
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | 0x08000000} \
        if os.name == "nt" else {"start_new_session": True}
    with open(log_path, "ab") as fh:
        subprocess.Popen(cmd, cwd=str(ROOT), stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **flags)
    return {"ok": True, "log": log_path.name, "note": "the game loads in about a minute; this run's page picks it up"}


def stream_schedule(path: Path) -> dict | None:
    """The stream's daily hours (set from the phone app, kept by stream/watchdog.py) for viewers, with this PC's
    time zone: {"start": "10:00", "end": "19:00", "tz": "CET"}. None when there is no schedule."""
    sched = ((_json(path) or {}).get("schedule") or {})
    if not sched.get("enabled") or not sched.get("start") or not sched.get("end"):
        return None
    off = datetime.now().astimezone().utcoffset()
    hours = int(off.total_seconds() // 3600) if off is not None else 0
    tz = {1: "CET", 2: "CEST", 0: "UTC"}.get(hours, f"UTC{hours:+d}")
    return {"start": sched["start"], "end": sched["end"], "tz": tz}


def upgrade_notes(watch: Path) -> dict | None:
    """What the model doing this self-upgrade wrote for viewers (runs/watch/upgrade_notes.json, written by
    stream/watchdog.py --upgrade-notes or by its fix session). None unless the notes carry the current upgrade's
    number and are newer than the counters' last reset, so an earlier upgrade's notes never show."""
    f, st = watch / "upgrade_notes.json", _json(watch / "stats.json") or {}

    def short(v, n: int) -> str:
        v = " ".join(str(v or "").split())
        return v if len(v) <= n else v[: n - 1].rstrip() + "\u2026"
    try:
        n = _json(f)
        written = time.strftime("%Y%m%d-%H%M%S", time.gmtime(f.stat().st_mtime))
        if int(n["upgrade"]) != int(st.get("upgrades") or 0) or written < (st.get("since") or ""):
            return None
        fixes = [short(x, 170) for x in n["fixes"] if str(x or "").strip()] if isinstance(n["fixes"], list) else []
        return {"title": short(n.get("title"), 80), "fixes": fixes[:5], "by": short(n.get("by"), 40)} if fixes else None
    except (OSError, TypeError, KeyError, ValueError, AttributeError):
        return None


def overlay_show(watch: Path, wall: float | None = None) -> dict | None:
    """A panel the overlay should show now, on demand: runs/watch/overlay_show.json is
    {"panel": "production", "until": <unix time>}. None once `until` has passed (or without the file)."""
    try:
        n = _json(watch / "overlay_show.json") or {}
        until = float(n.get("until") or 0)
        if until > (time.time() if wall is None else wall) and isinstance(n.get("panel"), str):
            return {"panel": n["panel"][:40], "until": until}
    except (TypeError, ValueError, AttributeError):
        pass
    return None


# ---------------------------------------------------------------- the science graph (overlay "Production" card)
# Machine-made packs per minute, from the stats answers in the action log: made - hand_made, cumulative totals; an item
# missing from a sample is unchanged (evals/score.py samples/total_at/rate, reimplemented here: arena never imports
# evals). The live log is over a gigabyte, so it is read once from the end, then only what was added since.
SCIENCE = (("automation-science-pack", "red"), ("logistic-science-pack", "green"), ("chemical-science-pack", "blue"),
           ("production-science-pack", "purple"), ("utility-science-pack", "yellow"))
PROD_WINDOW = 120.0       # game minutes on the graph
PROD_KEEP = 150.0         # game minutes of samples kept
PROD_BUCKET = 2.0         # game minutes per point
PROD_NOW = 10.0           # the "current" rate: over the last 10 game minutes
PROD_EVERY = 10.0         # read the log again at most every 10 s
PROD_CHUNK = 40_000_000   # first load: read back from the end in steps of this many bytes...
PROD_MAX_BACK = 800_000_000   # ...until the samples cover PROD_KEEP minutes, or this much (stats lines are ~1 per 2
                              # game minutes among ~36 KB lines: 40 MB is only ~18 game minutes of the live run)
_STATS = b'"type":"stats"'
# The card's second page, "the factory": what the base makes per minute, by stage (machine-made for crafted items; for
# ores "made" is what was mined; fluids are units). An item shows once any has been made.
FACTORY = (("mining", (("iron-ore", "iron ore"), ("copper-ore", "copper ore"), ("coal", "coal"), ("stone", "stone"))),
           ("smelting", (("iron-plate", "iron plate"), ("copper-plate", "copper plate"), ("steel-plate", "steel"),
                         ("stone-brick", "stone brick"))),
           ("parts", (("iron-gear-wheel", "gears"), ("copper-cable", "copper cable"),
                      ("electronic-circuit", "green circuits"), ("advanced-circuit", "red circuits"),
                      ("engine-unit", "engines"))),
           ("oil", (("crude-oil", "crude oil"), ("petroleum-gas", "petroleum gas"), ("plastic-bar", "plastic"),
                    ("sulfur", "sulfur"), ("lubricant", "lubricant"), ("sulfuric-acid", "sulfuric acid"))))
_TRACKED = tuple(i for i, _ in SCIENCE) + tuple(i for _, rows in FACTORY for i, _ in rows)
# Where the bot's time goes (stream chat asked): each action owns the wall time until the next one, at most SPLIT_CAP s,
# over the last SPLIT_MINUTES real minutes, by kind. The same reads as the science feed this: no extra pass on the log.
SPLIT_MINUTES = 30.0
SPLIT_CAP = 30.0
SPLIT_KIND = {"move": "walking", "craft": "handcrafting", "place": "building", "rotate": "building",
              "pickup": "picking up", "observe": "looking", "mine": "mining by hand", "insert": "moving items",
              "take": "moving items", "transfer": "moving items", "extract": "moving items"}
_ACT = re.compile(rb'"t":([0-9.]+),.*?"action":\{"type":"([a-z_]+)"')


def _act(line: bytes) -> tuple[float, str] | None:
    m = _ACT.search(line[:300])
    return (float(m.group(1)), SPLIT_KIND.get(m.group(2).decode(), "other")) if m else None


def time_split(acts, minutes: float = SPLIT_MINUTES, cap: float = SPLIT_CAP) -> list[dict]:
    """[(unix t, kind)] in order -> [{"what", "share"}] over the last `minutes` before the newest action, biggest first
    (the newest action has no end yet and counts nothing)."""
    acts = list(acts)
    tot: dict[str, float] = {}
    for (t0, what), (t1, _) in zip(acts, acts[1:]):
        if t0 >= acts[-1][0] - minutes * 60:
            tot[what] = tot.get(what, 0.0) + min(max(t1 - t0, 0.0), cap)
    s = sum(tot.values())
    return sorted(({"what": w, "share": round(v / s, 3)} for w, v in tot.items() if v), key=lambda r: -r["share"])


class Production:
    """One run's science samples, kept between requests: [(game minute, {pack: machine-made total})]."""

    def __init__(self, path: Path):
        self.path = path
        self.off: int | None = None          # bytes of the log read so far (up to the last whole line)
        self.samples: deque = deque()
        self.last: dict[str, float] = {}     # last known total per pack (a sample lists only what it lists)
        self.read_bytes = 0                  # every byte read, ever (the tests check only new bytes are read)
        self.checked = float("-inf")         # when the log was last looked at (wall clock)
        self.lock = threading.Lock()
        self._view: dict | None = None
        self.power_kw: float | None = None   # electricity made at the last reading
        self.acts: deque = deque()           # (unix t, kind) of every action in the last SPLIT_MINUTES (time_split)

    def _acts(self, acts) -> None:
        self.acts.extend(a for a in acts if a)
        while self.acts and self.acts[0][0] < self.acts[-1][0] - SPLIT_MINUTES * 60:
            self.acts.popleft()

    # ------------------------------------------------------------ reading
    def update(self, wall: float | None = None, force: bool = False) -> "Production":
        wall = time.time() if wall is None else wall
        with self.lock:
            if not force and wall - self.checked < PROD_EVERY:
                return self
            self.checked = wall
            try:
                size = self.path.stat().st_size
                if self.off is None or size < self.off or size - self.off > 4 * PROD_CHUNK:
                    self._first(size)        # a new file, or so much new that reading back from the end is shorter
                elif size > self.off:
                    with open(self.path, "rb") as fh:
                        fh.seek(self.off)
                        chunk = fh.read(size - self.off)
                    self.read_bytes += len(chunk)
                    end = chunk.rfind(b"\n")
                    if end >= 0:             # a half-written last line waits for the next read
                        self.off += end + 1
                        lines = chunk[:end].split(b"\n")
                        for line in lines:
                            self._line(line)
                        self._acts(map(_act, lines))
                        self._view = None
            except OSError:
                pass
            return self

    def _first(self, size: int) -> None:
        """Read back from the end of the log in chunks until the stats lines cover PROD_KEEP game minutes."""
        self.samples.clear()
        self.last = {}
        self._view = None
        self.acts.clear()
        acts: list = []                      # (t, kind) of every line read, in file order
        lines: list[bytes] = []              # stats lines, in file order
        pos, tail, first_tick, last_tick = size, b"", None, None
        with open(self.path, "rb") as fh:
            while pos > 0 and size - pos < PROD_MAX_BACK:
                start = max(0, pos - PROD_CHUNK)
                fh.seek(start)
                chunk = fh.read(pos - start) + tail
                self.read_bytes += pos - start
                if pos == size:              # the very end: a half-written line is read later, from self.off
                    end = chunk.rfind(b"\n")
                    self.off = start + end + 1 if end >= 0 else start
                    chunk = chunk[:end + 1] if end >= 0 else b""
                tail, body = b"", chunk
                if start > 0:                # the first line began in the chunk before: carry it back to it
                    cut = chunk.find(b"\n")
                    tail, body = (chunk, b"") if cut < 0 else (chunk[:cut], chunk[cut + 1:])
                body = body.split(b"\n")
                got = [ln for ln in body if _STATS in ln[:300]]
                lines[:0] = got
                acts[:0] = map(_act, body)
                if got:
                    first_tick = _tick(got[0])
                    last_tick = _tick(got[-1]) if last_tick is None else last_tick
                pos = start
                if first_tick is not None and last_tick is not None and last_tick - first_tick >= PROD_KEEP * 3600:
                    break
        if self.off is None:
            self.off = 0
        for ln in lines:
            self._line(ln)
        self._acts(acts)

    def _line(self, line: bytes) -> None:
        if _STATS not in line[:300]:
            return
        try:
            d = json.loads(line).get("data") or {}
            self.add(d.get("tick"), d.get("items"), d.get("fluids"), d.get("power"))
        except (ValueError, TypeError, AttributeError):
            pass                             # a cut or odd line

    def add(self, tick, items, fluids=None, power=None) -> None:
        """One stats answer. The game clock going back (a save loaded) rewinds the samples to that point."""
        if not isinstance(tick, (int, float)) or not isinstance(items, dict) or not items:
            return
        minute = tick / 3600.0
        if self.samples and minute < self.samples[-1][0]:
            while self.samples and self.samples[-1][0] >= minute:
                self.samples.pop()
            self.last = dict(self.samples[-1][1]) if self.samples else {}
        both = {**(fluids if isinstance(fluids, dict) else {}), **items}
        for item in _TRACKED:
            row = both.get(item)
            if isinstance(row, dict):
                self.last[item] = max(0.0, float(row.get("made") or 0) - float(row.get("hand_made") or 0))
        if isinstance(power, dict) and isinstance(power.get("production_kw"), (int, float)):
            self.power_kw = float(power["production_kw"])
        self.samples.append((minute, dict(self.last)))
        while self.samples and self.samples[0][0] < minute - PROD_KEEP:
            self.samples.popleft()

    # ------------------------------------------------------------ the numbers
    def total_at(self, item: str, minute: float, smooth: bool = False) -> float:
        """Machine-made total at `minute`: the last sample at or before it (evals' total_at), or, smooth, a straight
        line between the samples either side (the graph's points: samples come every one to two minutes, so steps
        would make a 2-minute bucket read 0 or double)."""
        s = self.samples
        if not s:
            return 0.0
        if minute <= s[0][0]:
            return float(s[0][1].get(item, 0))
        if minute >= s[-1][0]:
            return float(s[-1][1].get(item, 0))
        i = bisect.bisect_right(self._minutes(), minute)       # s[i-1] <= minute < s[i]
        (m0, a), (m1, b) = s[i - 1], s[i]
        v0 = float(a.get(item, 0))
        if not smooth or m1 <= m0:
            return v0
        return v0 + (float(b.get(item, 0)) - v0) * (minute - m0) / (m1 - m0)

    def _minutes(self) -> list[float]:
        if getattr(self, "_mins_n", None) != (len(self.samples), self.samples[-1][0] if self.samples else None):
            self._mins = [m for m, _ in self.samples]
            self._mins_n = (len(self.samples), self.samples[-1][0] if self.samples else None)
        return self._mins

    def rate(self, item: str, a: float, b: float, smooth: bool = False) -> float:
        if b <= a:
            return 0.0
        return max(0.0, self.total_at(item, b, smooth) - self.total_at(item, a, smooth)) / (b - a)

    def view(self) -> dict:
        """The graph: one point per PROD_BUCKET game minutes over the last PROD_WINDOW (None before the first sample),
        and each pack's rate over the last PROD_NOW minutes."""
        with self.lock:
            if self._view is not None:
                return self._view
            if not self.samples:
                out = {"minute": None, "t": [], "sciences": [], "factory": [], "power_mw": None, "samples": 0}
            else:
                first, now = self.samples[0][0], self.samples[-1][0]
                n = int(PROD_WINDOW / PROD_BUCKET)
                ends = [now - PROD_WINDOW + PROD_BUCKET * (i + 1) for i in range(n)]
                sci = []
                for item, key in SCIENCE:
                    pts = [round(self.rate(item, e - PROD_BUCKET, e, smooth=True), 2) if e - PROD_BUCKET >= first - 1e-9
                           else None for e in ends]
                    a = max(now - PROD_NOW, first)
                    cur = self.rate(item, a, now) if now - a >= 1.0 else 0.0
                    sci.append({"item": item, "key": key, "now": round(cur, 1), "points": pts,
                                "total": round(self.total_at(item, now)), "max": max((p or 0) for p in pts)})
                a = max(now - PROD_NOW, first)
                fac = []
                for group, rows in FACTORY:
                    for item, label in rows:
                        if not self.total_at(item, now):
                            continue
                        pts = [round(self.rate(item, e - PROD_BUCKET, e, smooth=True), 1)
                               if e - PROD_BUCKET >= first - 1e-9 else None for e in ends]
                        fac.append({"item": item, "label": label, "group": group, "points": pts,
                                    "now": round(self.rate(item, a, now), 1) if now - a >= 1.0 else 0.0,
                                    "max": max((p or 0) for p in pts)})
                out = {"minute": round(now, 2), "from": round(max(first, now - PROD_WINDOW), 2),
                       "window": PROD_WINDOW, "bucket": PROD_BUCKET, "now_over": PROD_NOW,
                       "t": [round(e, 2) for e in ends], "sciences": sci, "factory": fac,
                       "power_mw": None if self.power_kw is None else round(self.power_kw / 1000, 1),
                       "samples": len(self.samples)}
            out["time_split"] = time_split(self.acts)
            self._view = out
            return out


_TICK_DATA = re.compile(rb'"data":\{"tick":([0-9]+)')


def _tick(line: bytes) -> int | None:
    m = _TICK_DATA.search(line)
    if m:
        return int(m.group(1))
    try:
        return int((json.loads(line).get("data") or {}).get("tick"))
    except (ValueError, TypeError, AttributeError):
        return None


class Runs:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._cache: dict[tuple[Path, str], tuple[float, object]] = {}
        self._prod: dict[Path, Production] = {}
        self._prod_lock = threading.Lock()

    def production(self, d: Path, wall: float | None = None) -> dict:
        """The overlay's science graph for a run (read on from where the last request stopped, at most every 10 s)."""
        with self._prod_lock:
            p = self._prod.get(d)
            if p is None:
                p = self._prod[d] = Production(d / "actions.jsonl")
        return {"id": d.name, **p.update(wall).view(), "now": time.time()}

    def _cached(self, path: Path, kind: str, read):
        """A file's parsed form, read again only when the file changes (the overlay asks every second)."""
        try:
            mt = path.stat().st_mtime
        except OSError:
            return None
        hit = self._cache.get((path, kind))
        if hit and hit[0] == mt:
            return hit[1]
        val = read(path)
        self._cache[(path, kind)] = (mt, val)
        return val

    def clock(self, d: Path) -> RealClock:
        """The run's real-time clock, kept between requests and read on from where it stopped."""
        if not hasattr(self, "_clocks"):
            self._clocks = {}
        c = self._clocks.get(d)
        if c is None:
            c = self._clocks[d] = RealClock(d / "actions.jsonl")
        with CLOCK_LOCK:
            return c.update()

    def personal_best(self, d: Path, same_map: bool = False) -> dict | None:
        """The best earlier run of the same task (on the same map, if asked) to race, as splits."""
        meta = _json(d / "meta.json") or {}
        others, maps = [], {}
        for o in self.dirs():
            if o == d:
                continue
            om = self._cached(o / "meta.json", "meta", lambda p: {k: (_json(p) or {}).get(k) for k in ("task", "map")}) or {}
            if om.get("task") != meta.get("task") or (same_map and om.get("map") != meta.get("map")):
                continue
            sp = self._cached(o / "bot_live.json", "earned", lambda p: earned(_json(p) or {}))
            if sp:                                       # raced in real time: each run's own clock
                clock = self.clock(o)
                sp = real_minutes(clock, in_order({**sp, **clock.earned}))
            if sp:
                others.append((o.name, sp))
                maps[o.name] = om.get("map")
        pb = personal_best(others)
        if pb:
            pb["map"], pb["same_map"] = maps.get(pb["run"]), same_map
        return pb

    def dirs(self) -> list[Path]:
        found = []
        # runs/eval holds the evals' games (evals/): never the stream's run, so the overlay and the watchdog skip it
        for base in (self.root, *[p for p in self.root.glob("*") if p.is_dir() and not RUN_ID.match(p.name)
                                  and p.name != "eval"]):
            for d in base.glob("*"):
                if d.is_dir() and RUN_ID.match(d.name) and (d / "meta.json").exists():
                    found.append(d)
        return sorted(found, key=lambda d: d.name, reverse=True)

    def find(self, run_id: str) -> Path | None:
        if not RUN_ID.match(run_id):
            return None
        return next((d for d in self.dirs() if d.name == run_id), None)

    def listing(self, limit: int = 40) -> list[dict]:
        out = []
        for d in self.dirs()[:limit]:
            meta = _json(d / "meta.json") or {}
            result = _json(d / "result.json")
            live = d / "bot_live.json"
            out.append({"id": d.name, "task": meta.get("task"), "map": meta.get("map"),
                        "started": meta.get("started_at"),
                        "status": (result or {}).get("status") or "active",
                        "score": (result or {}).get("score"), "brain": live.exists()})
        return out

    def latest(self) -> Path | None:
        """The run that is playing now, else the newest one: the stream overlay follows it on its own."""
        dirs = self.dirs()
        return next((d for d in dirs if _running(d)), dirs[0] if dirs else None)

    def overlay(self, d: Path, same_map: bool = False) -> dict:
        """What the stream overlay shows, light enough to ask for every second: the bot's live state, the task's
        milestones, the score (from the last few lines of the action log only), this run's achievements and
        the personal best to race."""
        meta = _json(d / "meta.json") or {}
        task = meta.get("task_config") or {}
        tail = _tail_lines(d / "actions.jsonl", 6000)
        last = {"score": next((r.get("score") for r in reversed(tail) if r.get("score") is not None), None)}
        live = _json(d / "bot_live.json") or {}
        result = _json(d / "result.json")
        stale = live.get("status") in ("playing", "starting") and time.time() - live.get("updated", 0) > 30
        keep = ("status", "game_minute", "activity", "current_goal", "queue", "stage", "research", "milestones",
                "rates", "watchdog", "overseer", "strategist", "strategist_name", "doctrine", "assessor", "fixer",
                "events", "results", "alerts", "updated", "minutes_left")
        out = {k: live.get(k) for k in keep}
        rm = live.get("roadmap") or {}
        out["roadmap"] = {k: rm.get(k) for k in ("stages", "power", "science", "plates", "research")} if rm else None
        out["sites"] = len(live.get("base") or [])
        # the overlay's world map: ore patches and oil wells the bot found, its sites, where it is
        out["world"] = {"patches": live.get("patches") or [], "oil_wells": live.get("oil_wells") or [],
                        "position": live.get("position"),
                        "sites": [{"kind": s.get("kind"), "at": s.get("at") or s.get("near")}
                                  for s in (live.get("base") or []) if s.get("at") or s.get("near")]}
        sup = live.get("supervisor") or {}
        out["supervisor_notes"] = (sup.get("notes") or [])[-4:]
        out["design"] = live.get("design")                  # the brain's factory designer, live (viz.py)
        out["zones"] = live.get("zones")                    # the brain's floorplan: its rev (the picture: below)
        clock = self.clock(d)
        real = {"now": round(clock.now(time.time()) / 60, 3), "ratio": round(clock.ratio(), 4),
                "game": round((clock.ticks[-1] if clock.ticks else 0) / 3600, 3)}
        atlas = _json(d / "atlas_live.json")                # the Atlas bot's plan-and-build feed (if it is Atlas)
        if atlas is not None:
            plan = d / "atlas_plan.json"
            atlas["plan_rev"] = int(plan.stat().st_mtime) if plan.exists() else None
            atlas.update(last_action(tail))                  # the game's own record: clock, last act, position
        return {"id": d.name, "title": task.get("title"), "map": meta.get("map"), "atlas": atlas,
                "milestones": [{"id": m["id"], "name": m["name"], "points": m["points"]}
                               for m in (task.get("score") or {}).get("milestones", [])],
                "score": (result or {}).get("score", last.get("score")), "finished": bool(result),
                "stale": stale, "live": out, "now": time.time(),
                "achievements": achievements({**earned(live), **clock.earned}, clock),
                "pb": self.personal_best(d, same_map), "real": real,
                "stream": self.stream_counters(d)}

    def stream_counters(self, d: Path | None = None) -> dict:
        """The show's counters: which run of the stream this is, and how many self-upgrades so far.
        runs/watch/stats.json (kept by stream/watchdog.py): {"since": "YYYYMMDD-HHMMSS" (UTC, like run ids),
        "upgrades": n, "upgrading": bool, "first_run": n (the number the first run since then gets, default 1)}.
        Without it, every run of the task counts."""
        st = _json(self.root / "watch" / "stats.json") or {}
        d = d or self.latest()
        out = {"upgrades": int(st.get("upgrades") or 0), "upgrading": bool(st.get("upgrading")), "run_no": None,
               "schedule": stream_schedule(self.root / "watch" / "stream.json"),
               "show": overlay_show(self.root / "watch")}
        if d is None:
            return out
        task = (_json(d / "meta.json") or {}).get("task")
        since = st.get("since") or ""
        names = sorted(o.name for o in self.dirs() if o.name >= since and self._cached(
            o / "meta.json", "task", lambda p: (_json(p) or {}).get("task")) == task)
        if d.name not in names:                 # the run that was playing when the counters were reset
            names.insert(0, d.name)
        out["run_no"] = names.index(d.name) + max(1, int(st.get("first_run") or 1))
        return out

    def detail(self, d: Path) -> dict:
        meta = _json(d / "meta.json") or {}
        task = meta.get("task_config") or {}
        rows = _tail_lines(d / "actions.jsonl")
        actions = [{"seq": r.get("seq"), "t": r.get("t"), "tick": r.get("tick_after"),
                    "type": r.get("action", {}).get("type"), "args": _short_action(r.get("action", {})),
                    "ok": r.get("ok"), "code": r.get("code"), "charged": r.get("charged")} for r in rows[-80:]]
        last = rows[-1] if rows else {}
        stats = next((r.get("data") for r in reversed(rows) if r.get("action", {}).get("type") == "stats"
                      and r.get("ok")), None)
        pos = None
        for r in reversed(rows):
            data = r.get("data") or {}
            if isinstance(data.get("position"), dict):
                pos = [data["position"].get("x"), data["position"].get("y")]
                break
        live = _json(d / "bot_live.json")
        if live and live.get("status") in ("playing", "starting") and time.time() - live.get("updated", 0) > 30:
            live["stale"] = True                  # the bot stopped writing (crashed or killed)
        return {
            "id": d.name, "task": {"id": task.get("id"), "title": task.get("title"), "clock": task.get("clock"),
                                   "ticks": (task.get("budgets") or {}).get("ticks"),
                                   "milestones": [{"id": m["id"], "name": m["name"], "points": m["points"]}
                                                  for m in (task.get("score") or {}).get("milestones", [])]},
            "map": meta.get("map"), "seed": meta.get("seed"), "started": meta.get("started_at"),
            "spectator_port": (meta.get("backend") or {}).get("spectator_port_udp"),
            "result": _json(d / "result.json"),
            "budgets": last.get("budgets"), "score": last.get("score"), "last_tick": last.get("tick_after"),
            "last_call": last.get("t"), "calls": last.get("seq"),
            "actions": actions[::-1], "stats": stats, "position": pos,
            "scan": _head_scan(d / "actions.jsonl"), "live": live,
            "bot": _json(d / "bot.json"),          # written by local-run when the run ends (cost, calls...)
            "saves": saves(d), "control": (_json(d / "control.json") or {}).get("cmd"),
            "resumable": (d / "launch.json").exists(),
        }


def _handler(runs: Runs):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):            # quiet: the run's own output matters more
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass                                  # the viewer hung up (OBS refreshing its page): nothing to say

        def do_GET(self):  # noqa: N802
            path = self.path.split("?")[0]
            try:
                if path in ("/", "/index.html"):
                    return self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
                if path in ("/overlay", "/overlay.html"):
                    return self._send(200, OVERLAY.read_bytes(), "text/html; charset=utf-8")
                if path in ("/screen", "/screens.html"):
                    return self._send(200, SCREENS.read_bytes(), "text/html; charset=utf-8")
                if path.startswith("/api/overlay/"):
                    rid = path.rsplit("/", 1)[-1]
                    d = runs.latest() if rid == "latest" else runs.find(rid)
                    if d is None:
                        return self._send(404, b'{"error":"no such run"}', "application/json")
                    same_map = "pb=map" in (self.path.split("?", 1)[1:] or [""])[0].split("&")
                    return self._send(200, json.dumps(runs.overlay(d, same_map), default=str).encode(), "application/json")
                if path.startswith("/api/production/"):            # the overlay's science graph
                    rid = path.rsplit("/", 1)[-1]
                    d = runs.latest() if rid == "latest" else runs.find(rid)
                    if d is None:
                        return self._send(404, b'{"error":"no such run"}', "application/json")
                    return self._send(200, json.dumps(runs.production(d)).encode(), "application/json")
                if path.startswith("/api/zones-plan/"):            # the brain's floorplan picture (viz.py)
                    rid = path.rsplit("/", 1)[-1]
                    d = runs.latest() if rid == "latest" else runs.find(rid)
                    f = d / "zones_plan.json" if d is not None else None
                    if f is None or not f.exists():
                        return self._send(404, b'{"error":"no plan"}', "application/json")
                    return self._send(200, f.read_bytes(), "application/json")
                if path.startswith("/api/atlas-plan/"):            # the Atlas plan: large, fetched once per change
                    rid = path.rsplit("/", 1)[-1]
                    d = runs.latest() if rid == "latest" else runs.find(rid)
                    f = d / "atlas_plan.json" if d is not None else None
                    if f is None or not f.exists():
                        return self._send(404, b'{"error":"no plan"}', "application/json")
                    return self._send(200, f.read_bytes(), "application/json")
                if path == "/api/stream":
                    out = {**runs.stream_counters(), "notes": upgrade_notes(runs.root / "watch")}
                    return self._send(200, json.dumps(out).encode(), "application/json")
                if path == "/api/runs":
                    return self._send(200, json.dumps(runs.listing()).encode(), "application/json")
                if path.startswith("/api/runs/"):
                    d = runs.find(path.rsplit("/", 1)[-1])
                    if d is None:
                        return self._send(404, b'{"error":"no such run"}', "application/json")
                    return self._send(200, json.dumps(runs.detail(d), default=str).encode(), "application/json")
            except Exception as exc:  # noqa: BLE001 - a bad file never takes the page down
                return self._send(500, json.dumps({"error": str(exc)[:200]}).encode(), "application/json")
            self._send(404, b"not found", "text/plain")

        def do_POST(self):  # noqa: N802
            # only this page may ask: a custom header (other sites cannot send it without a CORS preflight we
            # never answer) and a localhost Host (no DNS rebinding)
            host = (self.headers.get("Host") or "").split(":")[0]
            if self.headers.get("X-Arena-Monitor") != "1" or host not in ("127.0.0.1", "localhost"):
                return self._send(403, b'{"error":"forbidden"}', "application/json")
            m = re.match(r"^/api/runs/([^/]+)/(control|resume)$", self.path.split("?")[0])
            d = runs.find(m.group(1)) if m else None
            if d is None:
                return self._send(404, b'{"error":"no such run"}', "application/json")
            try:
                n = min(int(self.headers.get("Content-Length") or 0), 4096)
                body = json.loads(self.rfile.read(n) or b"{}")
                out = request_control(d, body.get("cmd")) if m.group(2) == "control" \
                    else request_resume(d, body.get("save"))
            except Exception as exc:  # noqa: BLE001
                out = {"ok": False, "error": str(exc)[:200]}
            self._send(200 if out.get("ok") else 409, json.dumps(out).encode(), "application/json")
    return H


def serve_monitor(runs_dir: Path, port: int = 8730) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), _handler(Runs(runs_dir)))
    print(f"monitor: http://127.0.0.1:{port}  (runs in {runs_dir}; Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def start_monitor(runs_dir: Path, port: int = 8730) -> str | None:
    """In a background thread, for local-run. Returns the URL, or None if the port is taken."""
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), _handler(Runs(runs_dir)))
    except OSError:
        print(f"monitor: port {port} is busy (is `arena monitor` already running? it shows this run too)",
              flush=True)
        return None
    threading.Thread(target=srv.serve_forever, name="monitor", daemon=True).start()
    return f"http://127.0.0.1:{port}/"
