"""Blue-science stall fixes: no feeder or automation factory for a recipe still locked (its build blocked on
research), saves at safe points inside long goals (the goal in hand goes back first on a resume), a hard cap
on any goal's game minutes, and a factory that failed to fit three times built per stage."""

import json
from types import SimpleNamespace

import pytest

from arena import catalog
from brain import persist, upkeep
from brain.crew import Crew, GOAL_HARD_CAP_MIN
from brain.modules import MODULES, Site
from brain.world import BuildError
from test_self_upgrade_5 import GREEN, FeedCrew
from test_upkeep_outposts import _crew

needs_catalog = pytest.mark.skipif(catalog.get().empty, reason="needs config/catalog.json (arena catalog)")


def _kn():
    from brain.knowledge import Knowledge
    kn = Knowledge(json.loads(json.dumps(catalog.get().data)))
    kn.unlocked = set(kn.unlocked) | {"underground-belt"}
    return kn


class W:
    speed, research, stats, inventory, pos = 1.0, {}, {}, {}, (0.0, 0.0)

    def __init__(self, kn):
        self.kn = kn

    def now_tick(self):
        return 0


# ------------------------------------------------------------------ S5. nothing locked on the way
@needs_catalog
def test_a_locked_chain_is_named_and_craft_triggers_do_not_count():
    kn, fac = _kn(), MODULES["factory"]
    assert fac.locked(kn, "engine-unit") == ["engine-unit"]
    assert fac.locked(kn, "electronic-circuit") == []           # electronics: a craft trigger, seconds of crafting
    for t in kn.tech_path("engine"):
        kn.learn_research([t])
    assert fac.locked(kn, "engine-unit") == []
    assert fac.locked(SimpleNamespace(unlocked=set()), "engine-unit") == []   # a stub knowledge: never locked


@needs_catalog
def test_a_feeder_whose_recipe_is_locked_fails_the_build_at_once_instead_of_researching():
    crew = FeedCrew(_kn())
    blue = {"item": "chemical-science-pack", "per_minute": 10.0, "inputs": ["advanced-circuit", "engine-unit"]}
    with pytest.raises(BuildError, match="unlocked first") as exc:
        crew._intermediates_first("factory", blue)
    assert "research" in str(exc.value) and crew.built == []       # no feeder build (it would wait on research)
    assert getattr(crew, "_intermediate_depth", 0) == 0


@needs_catalog
def test_no_automation_goal_for_a_locked_pack_until_its_research_is_done():
    kn = _kn()
    kn.learn_research(["automation-science-pack", "automation", "electronics", "steam-power", "electric-mining-drill"])
    crew = Crew(W(kn), log=lambda *a: None)
    crew.base.add(Site("steam_power", {"engines": 2}, (0, 0), poles=[(0, 0)], powered=True))
    assert crew.automation_goal("logistic-science-pack") is None
    choice, goal, why = crew.hand_or_automate("logistic-science-pack", 100)
    assert goal is None and "not unlocked" in why
    kn.learn_research(["logistic-science-pack"])
    assert crew.automation_goal("logistic-science-pack")["module"] == "factory"


@needs_catalog
def test_packs_a_research_path_unlocks_itself_are_neither_automated_nor_hand_budgeted():
    kn = _kn()
    for t in kn.tech_path("logistic-science-pack") + ["automation", "electric-mining-drill"]:
        kn.learn_research([t])
    crew = Crew(W(kn), log=lambda *a: None)
    asked = []
    crew.hand_or_automate = lambda pack, n: asked.append(pack) or ("auto", None, "made")
    notes: list = []
    path = kn.tech_path("advanced-material-processing-2")
    assert "chemical-science-pack" in path
    crew.ensure_packs(path, notes)
    assert "chemical-science-pack" not in asked and "logistic-science-pack" in asked
    assert any("chemical-science-pack waits for its own research" in n for n in notes)
    assert "chemical-science-pack" not in crew.hand_allow


@needs_catalog
def test_the_engine_prerequisite_waits_for_the_engine_unit_recipe():
    kn = _kn()
    crew = SimpleNamespace(base=SimpleNamespace(sites=[], powered_poles=lambda: []), kn=kn, cells=lambda: [])
    kn.researched.add("engine")                                 # researched, but its recipe not unlocked (yet)
    assert upkeep.prerequisite_goals(crew) == []
    kn.unlocked.add("engine-unit")
    assert upkeep.prerequisite_goals(crew) == [{"do": "build", "module": "factory", "item": "engine-unit",
                                               "per_minute": 2}]


# ------------------------------------------------------------------ S6. saves inside long goals
def _safe_crew():
    crew = Crew.__new__(Crew)
    crew.w = SimpleNamespace(steps=[], recorder=None)
    crew.current = {"goal": {"do": "build", "module": "factory", "item": "advanced-circuit"}, "tick": 0}
    crew.log = lambda *a: None
    saved = []
    crew.safe_point_hook = lambda why: saved.append(why) or "m00100-auto-1"
    return crew, saved


def test_a_safe_point_saves_only_when_nothing_is_half_done():
    crew, saved = _safe_crew()
    assert crew.safe_point("feeder stands") == "m00100-auto-1" and saved == ["feeder stands"]
    for setup, undo in ((lambda: crew.w.steps.append("build"), lambda: crew.w.steps.clear()),
                        (lambda: setattr(crew.w, "recorder", []), lambda: setattr(crew.w, "recorder", None)),
                        (lambda: setattr(crew, "_intermediate_depth", 1), lambda: setattr(crew, "_intermediate_depth", 0)),
                        (lambda: setattr(crew, "_in_plates_first", True), lambda: setattr(crew, "_in_plates_first", False)),
                        (lambda: crew.current.update(builds=2), lambda: crew.current.update(builds=1)),
                        (lambda: crew.current.update(placed=True), lambda: crew.current.pop("placed"))):
        setup()
        assert crew.safe_point("no") is None
        undo()
    assert crew.safe_point("again") and saved[-1] == "again"
    crew.current = None
    assert crew.safe_point("between goals") is None              # the main loop saves there itself


@needs_catalog
def test_each_feeder_that_stands_is_a_safe_point():
    crew = FeedCrew(_kn())
    seen = []
    crew.safe_point_hook = lambda why: seen.append(why)
    crew._intermediates_first("factory", dict(GREEN))
    assert len(seen) == 2 and all("feeder" in s for s in seen)


def test_a_save_inside_a_goal_puts_that_goal_back_first_on_resume():
    goal = {"do": "build", "module": "factory", "item": "advanced-circuit", "per_minute": 18}
    queued = {"do": "research", "tech": "plastics"}
    for urgent in (False, True):
        crew = Crew.__new__(Crew)
        crew.urgent, crew.log = [{"do": "link"}], print
        crew.current = {"goal": goal, "tick": 7200 * 50, "urgent": urgent}
        loop = persist.with_goal_in_hand({"goals": [queued]}, crew)
        data, _ = persist.capture(crew, SimpleNamespace(tick=1), loop=loop)
        fresh = Crew.__new__(Crew)
        fresh.log = print
        back_loop = persist.restore(data, fresh, SimpleNamespace(tick=0))
        goals = back_loop["goals"]
        back = persist.put_back(back_loop, goals, fresh)
        if urgent:
            assert back is None and fresh.urgent[0] == goal and goals == [queued]
        else:
            assert back == goal and goals == [goal, queued] and fresh.urgent == [{"do": "link"}]
        assert not hasattr(fresh, "current") or fresh.__dict__.get("current") is None   # never carried over
    crew.current = None                                            # between goals: nothing rides along
    assert persist.with_goal_in_hand({"goals": []}, crew) == {"goals": []}


def test_the_autosave_interval_counts_game_minutes_since_the_last_save():
    from brain.bot import autosave_due
    assert not autosave_due(None, 20, 99 * 3600, 0)              # no saver: never
    assert not autosave_due(object(), 0, 99 * 3600, 0)           # autosave off
    assert not autosave_due(object(), 20, 19 * 3600, 0)
    assert autosave_due(object(), 20, 20 * 3600, 0)


def _asking_crew(tmp_path, due=False, save_ok=True):
    """A crew in a goal whose safe-point hook is the bot's: the monitor page's request, else the autosave."""
    from brain.bot import take_save
    crew, _ = _safe_crew()
    kinds, notes = [], []

    def save_point(kind):
        kinds.append(kind)
        return f"m00100-{kind}-1" if save_ok else None
    crew.safe_point_hook = lambda why: take_save(persist.take_request(tmp_path), due, save_point, notes.append)
    return crew, kinds, notes


def _goal_with_upkeep(crew):
    try:                                          # upkeep inside a goal swallows failures: never a stop
        return crew.safe_point("the kit is made")
    except Exception:  # noqa: BLE001
        return "swallowed"


def test_a_stop_asked_at_a_safe_point_saves_once_and_unwinds_the_goal(tmp_path):
    from brain.world import StopAtSafePoint
    crew, kinds, _ = _asking_crew(tmp_path)
    (tmp_path / "control.json").write_text(json.dumps({"cmd": "stop"}), encoding="utf-8")
    with pytest.raises(StopAtSafePoint) as stop:
        _goal_with_upkeep(crew)
    assert str(stop.value) == "m00100-stop-1" and kinds == ["stop"]
    assert not (tmp_path / "control.json").exists()
    assert crew.safe_point("next one") is None and kinds == ["stop"]       # taken once


def test_a_stop_whose_save_failed_plays_on(tmp_path):
    crew, kinds, notes = _asking_crew(tmp_path, save_ok=False)
    (tmp_path / "control.json").write_text(json.dumps({"cmd": "stop"}), encoding="utf-8")
    assert _goal_with_upkeep(crew) is None and kinds == ["stop"] and "save failed" in notes[0]


def test_a_save_asked_at_a_safe_point_saves_and_carries_on(tmp_path):
    crew, kinds, _ = _asking_crew(tmp_path)
    (tmp_path / "control.json").write_text(json.dumps({"cmd": "save"}), encoding="utf-8")
    assert _goal_with_upkeep(crew) == "m00100-manual-1" and kinds == ["manual"]
    assert _goal_with_upkeep(crew) is None and kinds == ["manual"]


def test_no_request_at_a_safe_point_is_the_autosave_as_before(tmp_path):
    crew, kinds, _ = _asking_crew(tmp_path)
    assert _goal_with_upkeep(crew) is None and kinds == []
    crew, kinds, _ = _asking_crew(tmp_path, due=True)
    assert _goal_with_upkeep(crew) == "m00100-auto-1" and kinds == ["auto"]
    crew.current["placed"] = True                 # a refused safe point leaves a request for the next one
    (tmp_path / "control.json").write_text(json.dumps({"cmd": "stop"}), encoding="utf-8")
    assert crew.safe_point("half-built") is None and (tmp_path / "control.json").exists()


def test_an_outpost_goal_stops_after_its_kit_and_before_any_placement(monkeypatch, tmp_path):
    from contextlib import contextmanager
    from brain import zones
    from brain.world import StopAtSafePoint
    crew, kinds, _ = _asking_crew(tmp_path)
    crew.current["goal"] = goal = {"do": "build", "module": "outpost", "resource": "copper-ore", "count": 16}
    crew.current["builds"] = 1                    # the goal's own build (Crew.build counts it)
    done = []

    @contextmanager
    def step(name):
        crew.w.steps.append(name)
        yield
        crew.w.steps.pop()
    crew.w.step, crew.w.doing, crew.w.blocking = step, lambda *a: None, False
    crew.kn, crew.base = SimpleNamespace(resource_name=lambda r: r), None
    crew.foreman = SimpleNamespace(busy=None)
    for name in ("_check_forbidden", "_pick_furnace", "unlock_items", "unlock_recipes"):
        setattr(crew, name, lambda *a: None)
    for name in ("_coal_first", "_power_first", "_electric_power_check", "_fuel_first", "_intermediates_first",
                 "_plates_first", "_head_join"):
        setattr(crew, name, lambda *a: "")
    crew.blocker, crew._outpost_extra = lambda: None, lambda p: {"transport-belt": 40}
    crew.make = lambda kit: done.append(("make", dict(kit)))
    monkeypatch.setattr(zones, "bus_first", lambda *a: "")
    monkeypatch.setattr(zones, "head_route", lambda *a: "")
    out = MODULES["outpost"]
    monkeypatch.setattr(out, "kit", lambda w, base, p: {"electric-mining-drill": 16})
    monkeypatch.setattr(out, "recipes", lambda w, base, p: set())
    monkeypatch.setattr(out, "build", lambda *a: done.append("placed"))
    (tmp_path / "control.json").write_text(json.dumps({"cmd": "stop"}), encoding="utf-8")
    with pytest.raises(StopAtSafePoint):
        Crew._build(crew, goal)
    assert done == [("make", {"electric-mining-drill": 16, "transport-belt": 40})] and kinds == ["stop"]
    assert not crew.current.get("placed") and crew.w.recorder is None and crew.w.blocking is False


# ------------------------------------------------------------------ S7. a hard cap and per-stage builds
def _capped_crew(minutes, goal):
    crew = Crew.__new__(Crew)
    crew.w = SimpleNamespace(now_tick=lambda: minutes * 3600, steps=["build"], activity="placing belts",
                             last_place_tick=minutes * 3600)
    crew.current = {"goal": goal, "tick": 0, "extra_min": 200.0}
    crew.log = lambda *a: None
    return crew


def test_no_goal_runs_past_the_hard_cap_without_an_overseer_override():
    goal = {"do": "build", "module": "factory", "item": "advanced-circuit", "per_minute": 18}
    assert _capped_crew(GOAL_HARD_CAP_MIN - 1, goal)._over_budget() is None      # feeders' extra time, placing
    why = _capped_crew(GOAL_HARD_CAP_MIN + 1, goal)._over_budget()
    assert why.startswith("over budget") and "hard cap" in why
    ordered = {**goal, "override": "the overseer wants it finished"}
    assert _capped_crew(GOAL_HARD_CAP_MIN + 1, ordered)._over_budget() is None
    unlimited = {"do": "dance"}                                   # no budget of its own: the cap still holds
    assert "hard cap" in _capped_crew(GOAL_HARD_CAP_MIN + 1, unlimited)._over_budget()


def test_an_aged_goals_protection_lapses_after_twenty_minutes():
    cur = {"goal": {"do": "build", "module": "electric_mine"}, "urgent": False, "aged": True, "tick": 0}
    crew = SimpleNamespace(current=cur, _minute=lambda: 10.0)
    assert not upkeep.may_interrupt(crew, ["fuel-site-12"])
    crew._minute = lambda: upkeep.AGED_PROTECT_MAX_MIN + 1
    assert upkeep.may_interrupt(crew, ["fuel-site-12"])


def test_a_factory_that_failed_to_fit_three_times_is_built_per_stage(monkeypatch):
    crew, w, _ = _crew()
    crew.log = lambda m: None
    fac = MODULES["factory"]
    monkeypatch.setattr(fac, "case_dir", None)
    crew._big_chain = lambda goal: False
    crew._split_candidate = lambda goal: None
    crew._stage_items = lambda goal: ["copper-cable", "electronic-circuit"]
    calls = []

    def build(goal):
        calls.append(dict(goal))
        if not goal.get("stages"):
            raise BuildError("no advanced-circuit factory fits. plate-fed: no belt route")
        return "built factory"
    crew._build = build
    goal = {"do": "build", "module": "factory", "item": "advanced-circuit", "per_minute": 18}
    for _ in range(2):                                            # two goals fail as one block, as before
        with pytest.raises(BuildError):
            crew.build(dict(goal))
    assert crew._fit_fails["advanced-circuit"] == 2
    assert crew.build(dict(goal)) == "built factory"              # the third failure: per stage, same goal
    last = calls[-1]
    assert last["stages"] == ["copper-cable", "electronic-circuit"]
    assert {"copper-cable", "electronic-circuit"} <= set(last["inputs"])
    from brain.agenda import agenda_of
    assert any(h["action"] == "split" and "per stage" in h["why"] for h in agenda_of(crew).history)
    assert "advanced-circuit" not in crew._fit_fails               # built: the count starts over
    crew._fit_fails["advanced-circuit"] = 3                        # failed three times before: per stage at once
    calls.clear()
    assert crew.build(dict(goal)) == "built factory" and len(calls) == 1 and calls[0]["stages"]


@needs_catalog
def test_each_stage_takes_the_stages_below_it_by_belt():
    class Recording(FeedCrew):
        def build(self, goal):
            self.goals = getattr(self, "goals", []) + [goal]
            return super().build(goal)
    kn = _kn()
    crew = Recording(kn)
    ac = {"item": "advanced-circuit", "per_minute": 10.0, "inputs": ["copper-cable", "electronic-circuit"],
          "stages": ["copper-cable", "electronic-circuit"]}
    crew._intermediates_first("factory", ac)
    by_item = {g["item"]: g for g in crew.goals}
    assert set(by_item) == {"copper-cable", "electronic-circuit"}
    assert by_item["electronic-circuit"]["inputs"] == ["copper-cable"]     # its cable from a cable factory
    assert "inputs" not in by_item["copper-cable"]
