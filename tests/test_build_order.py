"""The floorplan's build order and its guarantees (bots/brain/build_order.py, zones.assign_slots, zones.OIL_STUB).

Run 20261130-224114:
- The floorplan put blocks up in whatever order its checks named them: circuits before red science, a second
  circuit block, rail, an engine block with no steel made.
- The oil corridor never fit, so blue was never automated.
- The first red-science block laid 972 bus pieces up the whole spine before it stood.

Each test here pins one of the fixes."""

import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_zones import FIXTURE, _maps_dir, brain_world, bus_crew, fresh_zones, planned

pytestmark = pytest.mark.skipif(not FIXTURE.exists(), reason="needs the Atlas submodule")

AM1 = ("assembling-machine-1", "stone-furnace", "inserter", "long-handed-inserter")


@pytest.fixture(autouse=True)
def zones_on():
    from brain import zones
    old = zones.ENABLED, zones.BUS_PARTIAL
    zones.ENABLED, zones.BUS_PARTIAL = True, True
    yield
    zones.ENABLED, zones.BUS_PARTIAL = old


def _kit():
    from atlas.plan.graph import Kit
    return Kit(*AM1)


# ------------------------------------------------------------------ the order itself
def test_era_one_goes_gears_red_labs_circuits_green():
    from brain import build_order
    keys = [s["key"] for s in build_order.plan_steps(_kit()) if s["era"] == 1]
    assert keys == ["make-iron-gear-wheel#0", "make-automation-science-pack#0", "labs#0",
                    "make-electronic-circuit#0", "make-logistic-science-pack#0"]


def test_an_open_era_past_the_final_one_joins_the_order():
    """Stream 1204: yellow opened at minute 618 and by 746 nothing had asked for its blocks (the order stopped at
    FINAL_ERA, and the labs have no yellow lane for science_check)."""
    from brain import build_order, zones
    plain = build_order.plan_steps(_kit())
    more = build_order.plan_steps(_kit(), zones.FINAL_ERA + 1)
    assert more[:len(plain)] == plain and all(s["era"] <= zones.FINAL_ERA for s in plain)
    keys = [s["key"] for s in more[len(plain):]]
    assert keys.index("make-utility-science-pack#0") > max(keys.index("make-low-density-structure#0"),
                                                           keys.index("make-flying-robot-frame#0"))


def test_a_step_past_the_final_era_waits_while_a_lower_science_starves(monkeypatch):
    """Eval yellow-3 (late-f315): green and blue fell to 0-1.6 a minute from minute 610 while the crew built yellow's
    blocks and workshops; base-late fed its furnaces and recovered. Yellow's steps wait while a pack the research
    takes starves, and go up once it runs again; a pack the research does not take (backed up) never holds them."""
    from brain import build_order, zones
    from brain.modules import Base, Site
    stats = {"logistic-science-pack": {"made_per_min": 1.2}, "automation-science-pack": {"made_per_min": 9.5}}
    w = SimpleNamespace(research={"current": "mining-productivity-2"}, stats={"items": stats})
    kn = SimpleNamespace(research_cost=lambda t: {"automation-science-pack": 1, "logistic-science-pack": 1})
    crew = SimpleNamespace(base=Base(), urgent=[], w=w, kn=kn)
    for item in ("automation-science-pack", "logistic-science-pack", "chemical-science-pack"):
        crew.base.add(Site("factory", {"item": item, "segment_block": f"make-{item}#0"}, (0, 0)))
    z = type("Z", (), {"opened": {5: {}}})()
    step = {"key": "make-low-density-structure#0", "kind": "block", "item": "low-density-structure",
            "era": zones.FINAL_ERA + 1, "n": 19, "state": "next", "recipes": []}
    monkeypatch.setattr(build_order, "has_order", lambda z: True)
    monkeypatch.setattr(build_order, "front", lambda z, crew: step)
    asked = []
    monkeypatch.setattr(z.__class__, "block_by_key", lambda self, k: asked.append(k), raising=False)
    assert "waits: logistic-science-pack starves" in zones.order_check(crew, z, 100.0) and not asked
    stats["logistic-science-pack"]["made_per_min"] = 14.0      # blue (0 made) is not what this research takes
    zones.order_check(crew, z, 100.0)
    assert asked == ["make-low-density-structure#0"]


def test_every_block_comes_after_what_it_draws_on():
    """Oil before advanced circuits, steel before engines, and every pack after its parts, through FINAL_ERA."""
    from brain import build_order
    steps = build_order.plan_steps(_kit())
    pos = {s["key"]: i for i, s in enumerate(steps)}
    makes = {}
    for s in steps:
        if s["kind"] == "oil":
            makes.setdefault("plastic-bar", s["key"])
            makes.setdefault("sulfur", s["key"])
        else:
            makes.setdefault(s["item"], s["key"])
    for s in steps:
        for need in s["needs"]:
            if need in makes and s["kind"] != "labs":
                assert pos[makes[need]] < pos[s["key"]], f"{s['key']} before the maker of {need}"
    assert pos["oil"] < pos["make-advanced-circuit#0"] < pos["make-chemical-science-pack#0"]
    assert pos["input:steel-plate"] < pos["make-engine-unit#0"]


# ------------------------------------------------------------------ every block fits, checked before land is taken
def test_every_block_through_purple_has_its_own_checked_slot_and_the_first_ones_sit_by_the_head():
    from brain import build_order, zones
    scan, w, base, z, seg = planned(FIXTURE)
    smap = z.slot_map
    want = {s["key"] for k in zones.verify_kits() for s in build_order.plan_steps(k) if s["kind"] in ("block", "labs")}
    assert want <= set(smap), want - set(smap)
    assert len(set(smap.values())) == len(smap)                          # one slot each
    order = {s.id: s.order for s in z.slots}
    make = sorted(order[v] for k, v in smap.items() if k != "labs#0")
    assert order[smap["make-iron-gear-wheel#0"]] == make[0]               # the first step nearest the head
    assert order[smap["make-automation-science-pack#0"]] <= make[2]
    fp = z.floorplan(w)
    again, probs = zones.assign_slots(fp, zones.FINAL_ERA)
    assert probs == [] and again == smap                                 # every peak design fits, same slots
    assert len([s for s in z.slots if s.zone == "oil"]) == zones.oil_slot_count(_kit())


def test_segment_blocks_go_into_their_mapped_slots():
    scan, w, base, z, seg = planned(FIXTURE)
    for b in seg.blocks:
        if b.ok and not b.growth and b.key in z.slot_map:
            assert b.slot.id == z.slot_map[b.key], b.key


# ------------------------------------------------------------------ only the front step, from the zones' own rules
class _KN:
    researched = {"automation", "logistics", "electronics", "logistic-science-pack"}
    unlocked = {"underground-belt", "long-handed-inserter", "transport-belt", "assembling-machine-1",
                "logistic-science-pack", "iron-gear-wheel", "automation-science-pack", "electronic-circuit",
                "copper-cable", "inserter", "lab"}

    def unlocking_tech(self, recipe):
        return {"advanced-circuit": "advanced-electronics", "oil-refinery": "oil-processing"}.get(recipe)


def _crew(z, base, made=()):
    crew = bus_crew(z, base)
    crew.kn = _KN()
    crew.makes = lambda item: item in made
    return crew


def test_only_the_front_step_may_go_up_by_the_zones_own_rules():
    from brain import build_order
    from brain.modules import Base
    scan, w, z, seg = fresh_zones()
    crew = _crew(z, Base())
    f = build_order.front(z, crew)
    assert f["key"] == "make-iron-gear-wheel#0" and f["state"] == "next"
    assert build_order.allows(z, crew, item="iron-gear-wheel")
    assert not build_order.allows(z, crew, item="electronic-circuit")       # circuits wait for gears, red, labs
    assert not build_order.allows(z, crew, key="make-logistic-science-pack#0")
    assert build_order.allows(z, crew, item="transport-belt")             # not in the order: an extra block
    for b in seg.blocks:
        if b.key in ("make-iron-gear-wheel#0", "make-automation-science-pack#0"):
            z.mark_built(b, (0, 0))
    assert build_order.front(z, crew)["key"] == "labs#0"
    assert build_order.allows(z, crew, key="make-iron-gear-wheel#0")      # a rebuild of what stood: always
    assert z.unbuilt_long(100.0, 0.0) == []                               # the order's job now, not this one's


def test_the_order_check_queues_the_front_block_into_its_own_slot_once():
    from brain import zones
    from brain.modules import Base
    scan, w, z, seg = fresh_zones()
    crew = _crew(z, Base())
    note = zones.order_check(crew, z, 50.0)
    goals = [g for g in crew.urgent if g.get("do") == "build"]
    assert "step 1" in note and len(goals) == 1
    assert goals[0]["item"] == "iron-gear-wheel" and z.slot_map["make-iron-gear-wheel#0"] in goals[0]["reflex"]
    zones.order_check(crew, z, 55.0)                                       # not again within ORDER_ASK_MIN
    assert len([g for g in crew.urgent if g.get("do") == "build"]) == 1
    assert zones.feeder_check(crew, z, 500.0) == ""                       # no feeders out of turn


def test_a_front_step_stuck_in_the_close_out_goes_next():
    """Map 828074920: the engine factory, blue science's next step, sat in the close-out queue while far ore fields
    and repairs went first."""
    from brain import zones
    from brain.modules import Base
    scan, w, z, seg = fresh_zones()
    crew = _crew(z, Base())
    crew.closeout_queue = [{"do": "build", "module": "factory", "item": "iron-gear-wheel", "per_minute": 2,
                            "reflex": "close-out: tier 5"}]
    crew.urgent[:] = [{"do": "link"}]
    assert "moved up" in zones.order_check(crew, z, 50.0)
    assert crew.closeout_queue == [] and crew.urgent[0]["item"] == "iron-gear-wheel"
    assert crew.urgent[0]["per_minute"] > 2


def test_the_first_trunk_into_an_empty_head_port_goes_before_the_next_block():
    """Eval final-oil: the oil block stood 40 minutes without coal, each new block queued ahead of its trunk."""
    from brain import zones
    from brain.modules import Base, Site
    scan, w, z, seg = fresh_zones()
    base = Base()
    bus = base.add(Site("bus", {"segment": next(iter(z.live())), "ports": [{"item": "coal", "end": [0, 0]}, {
        "item": "iron-plate", "end": [1, 0], "fed": [5, 5]}]}, (0.0, 0.0)))
    crew = _crew(z, base)
    crew.urgent[:] = [{"do": "link"}, {"do": "trunk", "site": bus.id, "item": "iron-plate"},
                      {"do": "trunk", "site": bus.id, "item": "coal"}]
    assert "queued" in zones.order_check(crew, z, 50.0)
    assert [g["do"] for g in crew.urgent[:2]] == ["trunk", "build"] and crew.urgent[0]["item"] == "coal"


def test_a_front_step_waiting_on_research_asks_for_that_research():
    from brain import build_order, zones
    from brain.modules import Base
    scan, w, z, seg = fresh_zones()
    crew = _crew(z, Base(), made={"plastic-bar", "sulfur"})
    for st in build_order.plan_steps(build_order._kit(z)):
        if st["era"] == 1 and st["kind"] in ("block", "labs"):
            b = z.block_by_key(st["key"])
            z.mark_built(b, (0, 0))
    f = build_order.front(z, crew)                        # oil is made already: advanced circuits, locked
    assert f["key"] == "make-advanced-circuit#0" and f["state"] == "waiting"
    zones.order_check(crew, z, 60.0)
    assert [g["tech"] for g in crew.urgent if g.get("do") == "research"] == ["advanced-electronics"]


# ------------------------------------------------------------------ the bus only as far as the standing blocks
def test_the_bus_is_laid_only_as_far_as_the_standing_blocks_reach():
    from brain import zones
    from brain.modules import Base, Site
    scan, w, z, seg = fresh_zones()
    base = Base()
    crew = _crew(z, base)
    jobs = seg.jobs()
    full = len(jobs["bus:poles"]) + len(jobs["bus:iron-plate"])
    gear = next(b for b in seg.blocks if b.key == "make-iron-gear-wheel#0")
    z.mark_built(gear, (0, 0))
    base.add(Site("factory", {"item": "iron-gear-wheel", "segment_block": gear.key,
                              "ports": [dict(p) for p in zones.slot_build(gear).ports]}, (0, 0)))
    zones.lay_bus(crew, 1, seg.inputs_of(z.active_blocks(1)))
    first = len(crew.w.run.placed)
    reach = zones.bus_reach(z, seg, [gear])
    assert 0 < first < full and reach is not None
    placed = {(s[0], s[1], s[2]) if isinstance(s, tuple) else s for s in crew.w.run.placed}
    assert placed                                                         # (pieces past the gear block wait)
    site = zones.bus_site(crew, 1)
    assert "poles" in site.params["partial"]                              # laid in part: finished later
    # every piece the gear block's taps need stands: its input port is fed
    gsite = next(s for s in base.sites if s.params.get("segment_block") == gear.key)
    if "iron-plate" in site.params["laid"]:
        assert all(pt.get("fed") for pt in gsite.params["ports"] if pt["item"] == "iron-plate")
    # the next block further out: the lay picks up where it stopped, nothing twice
    red = next(b for b in seg.blocks if b.key == "make-automation-science-pack#0")
    z.mark_built(red, (0, 0))
    zones.lay_bus(crew, 1, seg.inputs_of(z.active_blocks(1)))
    keys = [zones.step_key(s) for nm in jobs for s in jobs[nm]]
    done = [tuple(k) for k in site.params["placed"]]
    assert len(done) == len(set(done)) and len(done) > first and set(done) <= set(keys)


# ------------------------------------------------------------------ the block memory
def test_a_built_blocks_design_is_kept_and_a_replan_holds_exactly_it():
    from atlas.design.memory import to_json
    scan, w, z, seg = fresh_zones()
    gear = next(b for b in seg.blocks if b.key == "make-iron-gear-wheel#0")
    z.mark_built(gear, (0, 0))
    z2 = pickle.loads(pickle.dumps(z))                                    # a restart: the plan worked out again
    z2._world = w
    again = next(b for b in z2.segment(1).blocks if b.key == gear.key)
    assert again.slot.id == gear.slot.id
    assert to_json(again.wd.design) == to_json(gear.wd.design)
    assert z2.saved_design(gear.key)[0].id == gear.slot.id
    z2.unmark_built(gear.key)                                             # taken up: designed afresh next time
    assert z2.saved_design(gear.key) is None


def test_the_block_memory_is_written_and_read_back(tmp_path):
    from brain import zones
    old = zones.MEMORY_PATH
    try:
        zones.MEMORY_PATH = tmp_path / "designs" / "slot_blocks.json"
        zones._MEM.clear()
        scan, w, base, z, seg = planned(FIXTURE)
        zones.assign_slots(z.floorplan(w), 1)
        assert zones.MEMORY_PATH.exists()
        zones._MEM.clear()                                                # a later run: designs from the file
        zones.assign_slots(z.floorplan(w), 1)
        m = zones._memory()
        assert m.hits > 0 and m.misses == 0
    finally:
        zones.MEMORY_PATH = old
        zones._MEM.clear()


# ------------------------------------------------------------------ the oil block reaches crude on a real map
CRUDE_MAP = "factorio-1746408445.json"


@pytest.mark.skipif(_maps_dir() is None or not (_maps_dir() / CRUDE_MAP).exists(), reason="needs runs/atlas/maps")
def test_on_a_map_with_crude_the_line_joins_the_stub_and_the_oil_block_designs_clean():
    from atlas.world.scan import MapScan
    from brain import oil_zone, zones
    scan = MapScan.load(_maps_dir() / CRUDE_MAP)
    w, base = brain_world(scan)
    z = zones.Zones()
    zones.attach(SimpleNamespace(w=w), z)
    z.reserve(w, base)
    assert z.__dict__.get("oil_stub") and not z.oil_linked()
    assert z.reserve_oil(w, None) > 0 and z.oil_linked()
    zone = oil_zone.design_oil(z, zones.kit_for(w), world=w, base=base, fresh=True)
    assert zone is not None, z.__dict__.get("oil_why")
    assert not zone.check() and zone.field.wells


def test_the_oil_step_waits_for_crude_and_never_blocks_blue_when_the_oil_block_cannot_be_designed():
    from brain import build_order, zones
    from brain.modules import Base
    scan, w, z, seg = fresh_zones()
    crew = _crew(z, Base())
    crew.kn.unlocked = set(crew.kn.unlocked) | set(build_order.OIL_RECIPES)
    for st in build_order.plan_steps(build_order._kit(z)):
        if st["era"] == 1 and st["kind"] in ("block", "labs"):
            z.mark_built(z.block_by_key(st["key"]), (0, 0))
    f = build_order.front(z, crew)
    assert f["key"] == "oil" and f["state"] == "next"
    assert zones.order_check(crew, z, 70.0) == "" and not crew.urgent     # no crude known: it waits (the scout looks)
    z.oil_snapshot = lambda world, base: {"crude": True}                  # crude known, no clean oil design yet
    note = zones.order_check(crew, z, 71.0)
    made = sorted(g["item"] for g in crew.urgent if g.get("module") == "workshop")
    assert "step 6" in note and made == ["plastic-bar", "sulfur"]


# ------------------------------------------------------------------ the segment's copies its blocks draw on
def test_a_copy_the_open_segment_feeds_a_block_from_goes_up_right_after_its_first_copy():
    """Run 20261201-132334: segment 1 planned a gear copy (make-iron-gear-wheel#1) in a spare slot, and the bus fed
    the green-science block's gears from the copy's line. The copy was not in the order, so it was never built.
    Green science made nothing for 70 minutes while the first gear block stood backed up on its own line."""
    from dataclasses import replace
    from brain import build_order
    from brain.modules import Base
    scan, w, z, seg = fresh_zones()
    gear = next(b for b in seg.blocks if b.key == "make-iron-gear-wheel#0")
    copy = replace(gear, key="make-iron-gear-wheel#1", growth=True)     # the live run's copy, in a spare slot
    seg.blocks.append(copy)
    seg.bus.__dict__.pop("tags", None)              # a bus planned the old way (a steady bus relies on no copy)
    z.segment = lambda n, *a, **k: seg
    crew = _crew(z, Base())
    keys = [s["key"] for s in build_order.steps_of(z)]
    # in the order, before green (the second block that draws gears); red, the first, runs on #0 alone (eval boot
    # 315719412: the copy right after #0 held red back 19 game minutes, and red never ran)
    assert keys.index("make-automation-science-pack#0") < keys.index("make-iron-gear-wheel#1")         < keys.index("make-logistic-science-pack#0")
    # the era's planned blocks all built, the copy not: the copy is the next step and its factory takes its slot
    for b in seg.blocks:
        if b is not copy:
            z.mark_built(b, (0, 0))
    f = build_order.front(z, crew)
    assert f["key"] == "make-iron-gear-wheel#1" and f["state"] == "next"
    assert build_order.allows(z, crew, item="iron-gear-wheel")
    assert z.slot_block("iron-gear-wheel").key == "make-iron-gear-wheel#1"


def test_the_front_step_waiting_in_the_plan_queue_moves_up_to_the_urgent_queue():
    """Run 20261201-132334: the labs sat in the plan queue (the strategist's research_station goal) from minute 126
    to 223 behind urgent fixes; the zones' own proposal merged into it and stayed there."""
    from brain import zones
    from brain.modules import Base
    scan, w, z, seg = fresh_zones()
    crew = _crew(z, Base())
    goal = {"do": "build", "module": "factory", "item": "iron-gear-wheel", "per_minute": 45.0}
    crew.plan_queue = [{"do": "research", "tech": "logistics"}, dict(goal, reflex="strategist")]
    note = zones.order_check(crew, z, 50.0)
    assert "moved up" in note
    assert [g.get("item") for g in crew.urgent] == ["iron-gear-wheel"]
    assert crew.plan_queue == [{"do": "research", "tech": "logistics"}]


def test_each_bus_line_runs_only_as_far_as_the_standing_blocks_that_use_it():
    """Run 20261201-132334: with the labs standing at the spine's far end, one reach for every line laid all the
    plate, gear and circuit lines the whole way (3171 belts) for blocks that did not stand."""
    from brain import zones
    from brain.modules import Base, Site
    scan, w, z, seg = fresh_zones()
    base = Base()
    crew = _crew(z, base)
    gear = next(b for b in seg.blocks if b.key == "make-iron-gear-wheel#0")
    labs = next(b for b in seg.blocks if b.key == "labs#0")
    for b in (gear, labs):
        z.mark_built(b, (0, 0))
        base.add(Site("factory", {"item": b.product, "segment_block": b.key,
                                  "ports": [dict(p) for p in zones.slot_build(b).ports]}, (0, 0)))
    reach = zones.bus_reach_items(z, seg, [gear, labs])
    assert reach["iron-plate"] < reach["automation-science-pack"]
    zones.lay_bus(crew, 1, ["iron-plate"])
    placed = {zones.step_key(s) for s in seg.jobs()["bus:iron-plate"]} & \
        {tuple(k) for k in zones.bus_site(crew, 1).params["placed"]}
    far = max(zones._step_along(seg, s) for s in seg.jobs()["bus:iron-plate"] if zones.step_key(s) in placed)
    assert far <= reach["iron-plate"]
    assert "iron-plate" in zones.bus_site(crew, 1).params["partial"]
