"""Measure one run folder against a scenario, from the run's own logs (no game, no bot code).

Sources:
- actions.jsonl: the game's `stats` answers, with per-item `made` and `hand_made` totals since the game began, and
  milestone ticks. "Machine-made" = made - hand_made, so hand-crafted packs never count.
- bot_events.jsonl: goals (failed, long), overseer forbids, teardowns.
- bot_live.json: the deciders' spend.

Every minute here is a game minute counted from the eval's start: the checkpoint's minute, or 0 for a fresh world.
Only what happened within the scenario's budget counts. A run that overruns while it stops is cut at the budget.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

TICKS_PER_MIN = 3600.0
RED, GREEN, BLUE = "automation-science-pack", "logistic-science-pack", "chemical-science-pack"
PURPLE, YELLOW = "production-science-pack", "utility-science-pack"
SCIENCE = [RED, GREEN, BLUE, PURPLE, YELLOW]
WATCH = SCIENCE + ["plastic-bar", "advanced-circuit", "electronic-circuit", "steel-plate", "sulfur", "engine-unit",
                   "iron-plate", "copper-plate", "iron-gear-wheel"]
SHORT = {RED: "red", GREEN: "green", BLUE: "blue", PURPLE: "purple", YELLOW: "yellow"}
DEAD_GAP_MIN = 10.0          # a science that was running and then makes nothing for this long is "dead"
RUNNING_RATE = 3.0           # /min over 10 minutes: this science counts as running


def samples(run: Path) -> tuple[list[tuple[float, dict]], dict[str, float]]:
    """[(minute, {item: machine-made total})] for every stats answer, plus {milestone: minute}."""
    out: list[tuple[float, dict]] = []
    miles: dict[str, float] = {}
    path = run / "actions.jsonl"
    if not path.exists():
        return out, miles
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"type":"stats"' not in line[:300]:
                continue
            try:
                d = json.loads(line).get("data") or {}
            except ValueError:
                continue
            tick = d.get("tick")
            items = d.get("items") or {}
            if tick is None or not items:
                continue
            made = {k: max(0, (v.get("made") or 0) - (v.get("hand_made") or 0))
                    for k, v in items.items() if isinstance(v, dict)}
            out.append((tick / TICKS_PER_MIN, made))
            for mid, t in (d.get("milestones") or {}).items():
                if isinstance(t, (int, float)) and t > 0:
                    miles.setdefault(mid, t / TICKS_PER_MIN)
    out.sort(key=lambda s: s[0])
    return out, miles


def total_at(series: list[tuple[float, dict]], item: str, minute: float) -> float:
    """Machine-made total of item at the last sample at or before minute (0 before the first)."""
    if not series:
        return 0.0
    if minute < series[0][0]:          # before the first sample: flat at its value (a checkpoint's own totals)
        return float(series[0][1].get(item, 0))
    best = 0.0
    for m, made in series:
        if m > minute + 1e-9:
            break
        if item in made:              # a sample lists only items with activity: keep the last known total
            best = float(made[item])
    return best


def rate(series, item: str, a: float, b: float) -> float:
    """Machine-made per minute between minutes a and b."""
    if b <= a:
        return 0.0
    return max(0.0, total_at(series, item, b) - total_at(series, item, a)) / (b - a)


def first_sustained(series, item: str, per_min: float, over: float, start: float, end: float) -> float | None:
    """Earliest minute t in [start+over, end] with rate(item, t-over, t) >= per_min, on the sample grid."""
    for m, _ in series:
        if m < start + over - 1e-9:
            continue
        if m > end + 1e-9:
            break
        if rate(series, item, m - over, m) >= per_min:
            return m
    return None


def dead_minutes(series, item: str, start: float, end: float) -> float:
    """Minutes in [start, end] this science spent dead: it was running (RUNNING_RATE over 10 min) and then its total
    did not move for more than DEAD_GAP_MIN. Gaps before it first ran don't count."""
    pts = [(m, made.get(item, 0)) for m, made in series if start - 10 <= m <= end]
    if not pts:
        return 0.0
    dead, was_running, last_change = 0.0, False, None
    prev_total = None
    for m, tot in pts:
        if not was_running and m >= start and rate(series, item, m - 10, m) >= RUNNING_RATE:
            was_running, last_change = True, m
        if prev_total is not None and tot > prev_total:
            if was_running and last_change is not None and m - last_change > DEAD_GAP_MIN and m > start:
                dead += m - max(last_change, start)
            last_change = m
        prev_total = tot
    if was_running and last_change is not None and end - last_change > DEAD_GAP_MIN:
        dead += end - max(last_change, start)
    return round(dead, 1)


def events(run: Path) -> list[dict]:
    path = run / "bot_events.jsonl"
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


MINES = ("burner_mine", "electric_mine")


def upgrade(end: dict) -> bool:
    """Is this forced goal no teardown? A teardown takes down a working block. These are not one:
    - a better building in the old one's place (a burner mine made electric);
    - a mine retired: burner mines are stopgaps, and an electric mine goes when its ore runs out, its fuel stops or
      it was fed by hand, or it is built again as a mine (user's OK 2026-12-06: before, these failed whole games).
    The same kind of factory built again is one, and so is any other removal."""
    goal, res = str(end.get("goal", "")), str(end.get("result", ""))
    new = re.search(r"'module': '(\w+)'", goal)
    old = re.search(r"removed site \d+ \((\w+)\)", res)
    if goal.startswith("replace ") and new and old and new[1] != old[1] and not new[1].startswith("burner"):
        return True
    kind = old[1] if old else None
    if kind == "burner_mine":
        return True
    if goal.startswith("replace ") and new and new[1] in MINES and kind in (None, *MINES):
        return True
    return kind == "electric_mine" and bool(re.search(r"mined-out|ore left|out of fuel|fed by hand", goal))


def spend(run: Path) -> float:
    try:
        live = json.loads((run / "bot_live.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0.0
    total = 0.0
    for k in ("overseer", "assessor", "strategist", "fixer", "designer", "designs"):
        v = live.get(k)
        if isinstance(v, dict) and isinstance(v.get("cost_usd"), (int, float)):
            total += float(v["cost_usd"])
    return round(total, 2)


def check(cond: dict, series, miles: dict, start: float, end: float) -> float | None:
    """The minute a pass condition first holds within [start, end], or None.
    {"milestone": id} | {"rate": {item: per_min}, "over": minutes} (every item at once) | {"made": {item: n}}"""
    if "milestone" in cond:
        m = miles.get(cond["milestone"])
        return max(m, start) if m is not None and m <= end else None
    if "made" in cond:
        for m, _ in series:
            if start <= m <= end and all(total_at(series, it, m) - total_at(series, it, start) >= n
                                         for it, n in cond["made"].items()):
                return m
        return None
    if "rate" in cond:
        over = float(cond.get("over", 20))
        for m, _ in series:
            if m < start + over - 1e-9:
                continue
            if m > end + 1e-9:
                break
            if all(rate(series, it, m - over, m) >= r for it, r in cond["rate"].items()):
                return m
        return None
    raise ValueError(f"unknown condition {cond}")


def totals_at(series, minute: float) -> dict:
    """Every item's last known machine-made total at or before minute: a checkpoint's starting point."""
    out: dict = {}
    for m, made in series:
        if m > minute + 1e-9:
            break
        out.update(made)
    return out


def base_of(run: Path) -> dict | None:
    """The totals a resumed eval game started from (eval_base.json, written when it was forked from a checkpoint)."""
    try:
        return json.loads((run / "eval_base.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def score(run: Path, scenario: dict, start: float | None = None) -> dict:
    """The metrics of one run against one scenario. start: the eval's first game minute (default: the first stats
    sample, which is the checkpoint's minute on a resumed save, about 0 on a fresh world). A game resumed from a
    checkpoint counts from the checkpoint's own totals (eval_base.json), so what was made before it never counts."""
    series, miles = samples(run)
    if not series:
        return {"scored": False, "pass": False}
    base = base_of(run)
    if base:
        start = float(base["minute"]) if start is None else start
        series = [(start, dict(base["totals"]))] + [s for s in series if s[0] > start]
    if start is None:
        start = 0.0 if series[0][0] < 5 else series[0][0]
    budget = float(scenario["budget_min"])
    end = min(start + budget, series[-1][0])
    played = round(end - start, 1)
    conds = scenario.get("pass") or []
    hits = [check(c, series, miles, start, end) for c in conds]
    passed = bool(conds) and all(h is not None for h in hits)
    t_target = round(max(hits) - start, 1) if passed else None
    end_rates = {SHORT.get(it, it): round(rate(series, it, max(start, end - 30), end), 1)
                 for it in WATCH if total_at(series, it, end) > 0}
    start_rates = {k: v for k, v in ((base or {}).get("rates") or {}).items() if k in SHORT.values() and v}
    dead = {SHORT[it]: dead_minutes(series, it, start, end) for it in SCIENCE}
    dead = {k: v for k, v in dead.items() if v}
    ev = [e for e in events(run) if start <= float(e.get("minute") or 0) <= end]
    ends = [e for e in ev if e.get("kind") == "goal_end"]
    failed = [e for e in ends if not e.get("ok")]
    forbids = sum(1 for e in ev if e.get("kind") == "oversee" for c in e.get("changes") or []
                  if str(c).startswith("forbid "))
    teardowns = sum(1 for e in ends if e.get("ok") and not upgrade(e) and any(
        w in str(e.get("goal", ""))[:60] for w in ("'force': True", "rework")))
    reached = sorted((k for k, m in miles.items() if start <= m <= end), key=lambda k: miles[k])
    guards = scenario.get("guards") or {}
    health = []
    if guards.get("max_dead_min") is not None:
        worst = max(dead.values(), default=0)
        if worst > guards["max_dead_min"]:
            health.append(f"science dead {worst:g} min (max {guards['max_dead_min']})")
    if guards.get("max_teardowns") is not None and teardowns > guards["max_teardowns"]:
        health.append(f"{teardowns} teardowns (max {guards['max_teardowns']})")
    points = 0
    for mid, pts in (scenario.get("points") or {}).items():
        if mid in reached:
            points += pts
    return {
        "scored": True, "pass": passed and not health, "met": passed, "t_target": t_target,
        "conds": [None if h is None else round(h - start, 1) for h in hits],
        "start_min": round(start, 1), "played_min": played, "budget_min": budget,
        "start_rates": start_rates, "end_rates": end_rates, "dead_min": dead, "health": health,
        "reached": reached, "points": points,
        "goals": len(ends), "failed_goals": len(failed),
        "failed_goal_min": round(sum(float(e.get("game_minutes") or 0) for e in failed), 1),
        "long_goals": sum(1 for e in ends if float(e.get("game_minutes") or 0) >= 20),
        "forbids": forbids, "teardowns": teardowns, "cost_usd": spend(run),
    }


def stage_at(series, miles: dict, minute: float) -> tuple[str, dict]:
    """What a save at this minute is good for as a checkpoint: the furthest stage whose science really runs there
    (machine-made over the 20 minutes before), and those rates."""
    r = {SHORT[it]: round(rate(series, it, minute - 20, minute), 1) for it in SCIENCE}
    plast = rate(series, "plastic-bar", minute - 20, minute)
    reached = {k for k, m in miles.items() if m <= minute}
    if r["blue"] >= 5:
        st = "blue"
    elif "plastics" in reached and r["red"] >= 5 and r["green"] >= 10:
        st = "plastics" if plast < 5 else "plastic-auto"
    elif r["green"] >= 10 and r["red"] >= 5:
        st = "green"
    elif r["red"] >= 5:
        st = "red"
    else:
        st = "boot"
    return st, {**r, "plastic": round(plast, 1), "techs": len(reached)}
