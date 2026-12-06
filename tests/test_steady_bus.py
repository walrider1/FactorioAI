"""The steady bus (steady_bus.py): nothing that is laid ever moves. A new world's bus is planned once for every era its
floorplan holds; the blocks then go up one at a time, and after each one the part of the bus laid so far feeds every
block that stands, and the next part only adds to it.

Before: each era change took up 30 to 45% of the laid bus on every fixture map, and the factories starved meanwhile
(evals/LOG.md, 2026-12-03)."""

import pytest

from brain import build_order, steady_bus, zones
from test_zones import FIXTURE, _map_paths
from test_zones_era2 import _crew_for, _segment1_built
from test_zones_walk import _build_all, _open_era, _recipes


def _pieces(bus) -> set:
    return {steady_bus._ekey(e) for e in bus.entities}


def _works(z, blocks, kit, seg) -> list[str]:
    """The blocks that stand and the part of the bus they need, as one world. A port counts once something that
    stands makes its item (or the head or the oil block brings it)."""
    bus = seg.bus
    made = {b.product for b in blocks}
    terms = [t for ln in bus.lines.values() for t in ln.terms if t.io == "src" and t.owner.split(":")[0] in
             ("head", "corridor")]
    owners = {f"{b.key}@{b.slot.id}" for b in blocks} | {t.owner for t in terms}
    tiles = steady_bus.needed(bus, owners)
    part = type("Part", (), {})()
    part.entities = [e for e in bus.entities if e.kind != "pole" and not tiles.isdisjoint(e.tiles)]
    seeds = {t.tile: {"left": t.item, "right": t.item} for t in terms}
    # a line counts only when one of the blocks that feed it stands
    fed = made | {t.item for t in terms}
    return zones._world_errors(blocks, part, fed, seeds, kit), tiles


@pytest.mark.parametrize("path", _map_paths(), ids=lambda p: p.stem)
def test_the_bus_is_planned_once_and_every_step_of_building_works_and_only_adds(path):
    w, z, base = _segment1_built(path)
    crew = _crew_for(z, base, unlocked=set())
    first = _pieces(z.segment(1).bus)
    plan = []                                            # every block in the order it is planned
    for era in range(1, zones.FINAL_ERA + 1):
        if era > 1:
            n = z.current + 1
            crew.kn.unlocked = _recipes(era)
            seg, why = _open_era(z, w, crew, n, era, [])
            assert seg is not None, (era, why)
            _build_all(z, crew, n)
        seg = z.segment(z.current)
        assert _pieces(seg.bus) == first, era            # not one piece moved, turned or added to the plan
        plan += [b for b in sorted(seg.blocks, key=lambda b: b.spec.depth) if b.ok and not b.growth
                 and b.key not in {p.key for p in plan}]
    laid: set = set()
    for k in range(1, len(plan) + 1):
        errs, tiles = _works(z, plan[:k], seg.kit, seg)
        assert not errs, (plan[k - 1].key, errs[:3])
        assert laid <= tiles, (plan[k - 1].key, len(laid - tiles))
        laid = tiles


def test_the_head_ports_stay_put_when_the_plan_is_read_again():
    """Eval steady-bus-3: after a reload both plates' head ports were one tile far down the spine, and the bus never
    got a plate."""
    w, z, base = _segment1_built(FIXTURE)
    spine = z.corridors["spine"]
    before = {p["item"]: p["end"] for p in z.segment(1).head_ports(spine)}
    assert len({tuple(e) for e in before.values()}) == len(before) >= 2
    z._seg = {}
    assert {p["item"]: p["end"] for p in z.segment(1).head_ports(spine)} == before

def test_yellow_sciences_blocks_join_a_standing_bus():
    """Eval purple-6: the era-4 plan failed on every look (labs fed five packs had no design; ports in front of the
    transfers that stood on the bus), so the game had nowhere to go after purple."""
    w, z, base = _segment1_built(FIXTURE)
    crew = _crew_for(z, base, unlocked=set())
    for era in range(2, 5):
        n = z.current + 1
        crew.kn.unlocked = _recipes(era)
        seg, why = _open_era(z, w, crew, n, era, [])
        assert seg is not None and not seg.problems, (era, why)
        _build_all(z, crew, n)
    assert "make-utility-science-pack#0" in {b.key for b in seg.blocks if b.ok}
    assert "labs-e4#0" not in {b.key for b in seg.blocks}



def test_built_blocks_keep_their_slots_when_yellow_opens_with_a_new_kit():
    """Eval base-late, late-f315: the yellow plan, drawn with faster machines, had one advanced-circuit block where
    purple had two; the built make-advanced-circuit#1 left the plan, utility science was planned into its slot onto
    its copper tap, and the era stayed shut on a mixed lane."""
    from types import SimpleNamespace
    w, z, base = _segment1_built(FIXTURE)
    crew = _crew_for(z, base, unlocked=set())
    built = {}
    for era in range(2, 5):
        n = z.current + 1
        crew.kn.unlocked = _recipes(era)
        if era == 4:
            w.kn = SimpleNamespace(researched={"automation", "automation-2", "logistics",
                                               "advanced-material-processing", "advanced-material-processing-2"})
            z.__dict__.setdefault("no_growth", set()).add(n)          # planned without copies
        seg, why = _open_era(z, w, crew, n, era, [])
        assert seg is not None and not seg.problems, (era, why)
        if era < 4:
            for b in seg.blocks:                                      # every block built, its copies too
                if b.ok and not z.is_built(b) and z.block_open(b, crew):
                    z.mark_built(b, (0, 0))
            built = {b.key: b.slot.id for b in seg.blocks if b.ok}
    now = {b.key: b.slot.id for b in seg.blocks if b.ok}
    assert {k: now.get(k) for k in built} == built                    # nothing built leaves its slot
    assert len(now) == len(set(now.values()))
    assert "make-utility-science-pack#0" in now
