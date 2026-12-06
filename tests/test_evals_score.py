"""The eval scorer reads machine-made rates, pass conditions and dead science from a run's logs."""
import json
from pathlib import Path

from evals import score as sc

RED, GREEN = sc.RED, sc.GREEN


def _run(tmp: Path, points: list[tuple[float, dict, dict]], events: list[dict] | None = None) -> Path:
    """points: (minute, {item: (made, hand_made)}, milestones {id: minute})"""
    with open(tmp / "actions.jsonl", "w", encoding="utf-8") as fh:
        for m, items, miles in points:
            data = {"tick": int(m * 3600), "items": {k: {"made": a, "hand_made": h} for k, (a, h) in items.items()},
                    "milestones": {k: int(v * 3600) for k, v in miles.items()}}
            fh.write(json.dumps({"action": {"type": "stats"}, "data": data}, separators=(",", ":")) + "\n")
    with open(tmp / "bot_events.jsonl", "w", encoding="utf-8") as fh:
        for e in events or []:
            fh.write(json.dumps(e) + "\n")
    return tmp


def test_rates_count_machines_only_and_pass_holds(tmp_path):
    # red: 10/min by machine from minute 100 on, plus 5/min hand-crafted that must not count
    pts = [(100 + i, {RED: (15 * i, 5 * i)}, {}) for i in range(0, 61)]
    run = _run(tmp_path, pts)
    scen = {"budget_min": 60, "pass": [{"rate": {RED: 8}, "over": 20}], "guards": {"max_dead_min": 15}}
    r = sc.score(run, scen, start=100.0)
    assert r["met"] and r["pass"]
    assert r["t_target"] == 20.0
    assert r["end_rates"]["red"] == 10.0


def test_science_that_stops_is_dead_and_fails_the_guard(tmp_path):
    # green runs at 12/min until minute 20, then makes nothing for the rest of the hour
    pts = [(i, {GREEN: (12 * min(i, 20), 0)}, {}) for i in range(0, 61)]
    run = _run(tmp_path, pts)
    scen = {"budget_min": 60, "pass": [{"rate": {GREEN: 10}, "over": 10}], "guards": {"max_dead_min": 15}}
    r = sc.score(run, scen, start=0.0)
    assert r["met"]                       # it did reach 10/min for a while
    assert r["dead_min"]["green"] == 40.0
    assert not r["pass"] and r["health"]


def test_budget_cuts_what_counts_and_milestones(tmp_path):
    pts = [(i, {RED: (6 * i, 0)}, {"plastics": 50} if i >= 50 else {}) for i in range(0, 91)]
    run = _run(tmp_path, pts)
    scen = {"budget_min": 40, "pass": [{"milestone": "plastics"}]}
    r = sc.score(run, scen, start=0.0)
    assert r["played_min"] == 40.0 and not r["pass"]
    assert sc.score(run, {**scen, "budget_min": 60}, start=0.0)["pass"]


def test_stage_at_reads_the_running_stage():
    series = [(m, {RED: 8 * m, GREEN: 12 * m}) for m in range(0, 100)]
    stage, r = sc.stage_at(series, {}, 90)
    assert stage == "green" and r["red"] == 8.0 and r["green"] == 12.0


def test_a_better_building_in_the_old_ones_place_is_no_teardown():
    def end(goal, result):
        return {"kind": "goal_end", "ok": True, "goal": goal, "result": result, "minute": 5}
    swap = "replace {'site': 3, 'force': True, 'with': {'do': 'build', 'module': 'electric_mine', 'resource': 'iron-ore'}}"
    assert sc.upgrade(end(swap, "built electric_mine as site 9; removed site 3 (burner_mine): 8 buildings back"))
    assert sc.upgrade(end(swap, "built electric_mine as site 9; removed site 3 (electric_mine): 8 buildings back"))
    assert sc.upgrade(end("remove {'site': 7, 'force': True}", "removed site 7 (burner_mine): 8 buildings back"))
    dry = "remove {'site': 10, 'force': True, 'reflex': 'rules: site 10 (electric_mine coal): 2 drill(s) on mined-out ground'}"
    assert sc.upgrade(end(dry, "removed site 10 (electric_mine): 8 buildings back"))
    assert not sc.upgrade(end("remove {'site': 10, 'force': True}", "removed site 10 (electric_mine): 8 buildings back"))
    rework = "replace {'site': 31, 'clear_first': True, 'override': True, 'with': {'do': 'build', 'module': 'factory'}}"
    assert not sc.upgrade(end(rework, "removed site 31 (factory): 73 buildings back"))
