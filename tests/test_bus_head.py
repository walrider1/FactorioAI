"""The bus head gets its own supply (run 4f7178 review, step 1): every head port is weighed by what its belt
really brings against what the era takes, fed or not; a short one gets its own field (the smelting column beside
the head) when the spare sources cannot cover it, and a second trunk. Run 4f7178: the head's iron port counted as
fed by one 37.5/min mine for 350 game minutes while the bus took 130/min."""

import pickle

from brain import zones
from brain.modules import Base, Site
from test_zones import bus_crew, fresh_zones


def _head(crew, z, seg):
    gear = next(b for b in seg.blocks if b.product == "iron-gear-wheel")
    z.mark_built(gear, (0, 0))
    crew.base.add(Site("factory", {"item": "iron-gear-wheel", "segment_block": gear.key,
                                   "ports": [dict(p) for p in zones.slot_build(gear).ports]}, (0, 0)))
    zones.run_bus_goal(crew, {"do": "bus", "segment": 1})
    site = zones.bus_site(crew, 1)
    return site, next(pt for pt in site.params["ports"] if pt["item"] == "iron-plate")


def _fed_by(crew, pt, supply):
    pt["fed"] = ["link"]
    crew.links = [{"port": pt, "item": "iron-plate", "source": (1.5, 1.5)}]
    crew._coal_root = lambda ln: tuple(ln["source"])
    crew._budget = lambda item=None: {(1.5, 1.5): [float(pt["per_minute"]), float(supply)]}


def test_a_fed_head_port_whose_belt_brings_too_little_gets_its_own_field_and_a_second_trunk():
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, pt = _head(crew, z, seg)
    crew.urgent.clear()
    z.head_asked = {}
    _fed_by(crew, pt, 0.4 * pt["per_minute"])
    assert zones.head_got(crew, pt) == round(0.4 * pt["per_minute"], 6) or \
        abs(zones.head_got(crew, pt) - 0.4 * pt["per_minute"]) < 1e-6
    note = zones.head_check(crew, z, 100.0)
    own = [g for g in crew.urgent if g.get("for_head") == "iron-plate"]
    assert own and own[0]["column_near"] == pt["approach"] and "own" in note
    assert [(g["site"], g["item"]) for g in crew.urgent if g.get("do") == "trunk"] == [(site.id, "iron-plate")]
    assert zones.head_check(crew, z, 105.0) == ""                  # looked at once every HEAD_CHECK_MIN


def test_a_head_port_that_gets_what_the_era_takes_asks_for_nothing():
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, pt = _head(crew, z, seg)
    crew.urgent.clear()
    z.head_asked = {}
    pt["planned_per_minute"] = pt["per_minute"]
    _fed_by(crew, pt, pt["per_minute"])
    assert zones.head_supply(crew, 1, 200.0) == ""
    assert not crew.urgent


def test_no_new_field_for_blocks_that_do_not_stand_yet():
    """Eval steady-bus-3, map 828074920: the plates backed up, and the bot built four more fields for blocks not
    built yet while green science waited behind them."""
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, pt = _head(crew, z, seg)
    crew.urgent.clear()
    z.head_asked = {}
    pt["planned_per_minute"] = 3 * pt["per_minute"]
    _fed_by(crew, pt, pt["per_minute"])
    assert zones.head_supply(crew, 1, 200.0) == "" and not crew.urgent


def test_plates_that_stand_unused_on_the_heads_belt_bring_no_new_field():
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, pt = _head(crew, z, seg)
    crew.urgent.clear()
    z.head_asked = {}
    got = 0.7 * pt["per_minute"]
    _fed_by(crew, pt, got)
    crew.w.stats = {"items": {"iron-plate": {"made_per_min": 0.2 * got}}}
    assert zones.head_supply(crew, 1, 200.0) == "" and not crew.urgent
    assert "unused" in zones.field_not_needed(crew, "iron-plate")            # one queued earlier is dropped too
    crew.w.stats = {"items": {"iron-plate": {"made_per_min": got}}}          # all of it is used: more helps
    assert zones.field_not_needed(crew, "iron-plate") is None
    assert zones.head_supply(crew, 1, 200.0) and crew.urgent


def test_spare_sources_that_cover_the_gap_get_a_trunk_but_no_new_field():
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, pt = _head(crew, z, seg)
    crew.urgent.clear()
    z.head_asked = {}
    _fed_by(crew, pt, 0.5 * pt["per_minute"])
    crew.spare_rate = lambda item: 10 * pt["per_minute"]
    zones.head_supply(crew, 1, 300.0)
    assert not [g for g in crew.urgent if g.get("for_head")]
    assert [g["item"] for g in crew.urgent if g.get("do") == "trunk"] == ["iron-plate"]


def test_the_head_fields_column_goes_beside_the_bus_head():
    from brain.outposts import Outpost
    out = Outpost()
    out._build = lambda w, base, p: Site("outpost", {"resource": "iron-ore", "count": 4}, (0, 0))
    site = out.build(None, None, {"resource": "iron-ore", "count": 4, "column_near": [10, 20],
                                  "for_head": "iron-plate"})
    assert site.params["column_near"] == [10, 20] and site.params["for_head"] == "iron-plate"


def test_a_port_fed_through_one_inserter_gets_at_most_an_inserters_worth():
    """Run 4f7178, minute 341: the head's iron (130/min) came through one inserter off red science's belt."""
    from brain.crew import Crew
    c = Crew.__new__(Crew)
    pt = {"item": "iron-plate", "end": [97, -65], "per_minute": 130.5, "fed": ["link"]}
    belt = {"item": "iron-plate", "source": (46.5, -35.5), "to_site": 16, "port": {"end": [0, 0]}}
    tap = {"item": "iron-plate", "source": (46, -35), "to_site": 36, "port": pt, "tap_of": belt,
           "ins": ((47, -35), "west", "inserter")}
    c.links = [belt, tap]
    c._budget = lambda item=None: {(46.5, -35.5): [147.0, 147.0]}
    assert c.port_gets(pt) == 45.0                       # the books said 130.5
    side = {"item": "iron-plate", "source": (80.5, -10.5), "boost_into": tap, "port": {"end": [1, 1]}}
    c.links.append(side)
    c._source_rate = lambda root, item: 37.5
    assert c.port_gets(pt) == 82.5                       # a belt fed in from the side adds to it
    no_ins = dict(tap, ins=None)
    c.links = [belt, no_ins]
    assert c.port_gets(pt) == 130.5                      # a splitter or a line's tail: the source's share


def test_an_outpost_fed_columns_line_carries_no_more_than_its_drills_mine():
    """Run 4f7178: column 33's seven stone furnaces were booked at 131 iron a minute; its outpost had four
    drills, two of them mined out."""
    from brain.crew import Crew
    c = Crew.__new__(Crew)
    c.base = Base()
    col = c.base.add(Site("smelter_column", {"resource": "iron-ore", "count": 7, "into": "line",
                                             "ports": [{"item": "iron-ore", "fed": True, "trunk": True,
                                                        "end": [0, 0]}]}, (0, 0)))
    col.entities = [("stone-furnace", 0, k, "north") for k in range(7)]
    ln = {"item": "iron-plate", "source": (0, 0), "tiles": [], "rate": 131.25}
    out = c.base.add(Site("outpost", {"resource": "iron-ore", "count": 4, "trunk_to": col.id}, (50, 50)))
    out.entities = [("electric-mining-drill", k, 50, "north") for k in range(4)]
    assert c.line_rate(ln, col) == 120.0
    out.health = {"working": 2, "no_minable_resources": 2}
    assert c.line_rate(ln, col) == 60.0


def test_a_short_steel_head_port_gets_a_column_sized_to_the_gap_every_time_it_runs_short():
    """Runs 1127-1610 and 1130-1033: the head's steel, plastic and sulfur were queued once when the era opened;
    when that failed nothing asked again. Now a short head port of an item no field makes gets a producer sized
    to the gap whenever it is short (once a HEAD_ASK_MIN)."""
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, pt = _head(crew, z, seg)
    crew.urgent.clear()
    z.head_asked = {}
    site.params["ports"].append({"item": "steel-plate", "per_minute": 30.0, "planned_per_minute": 30.0,
                                 "end": list(pt["end"]), "approach": list(pt["approach"]), "fed": None})
    crew.spare_rate = lambda item, **kw: 0.0 if item == "steel-plate" else 1e9
    note = zones.head_supply(crew, 1, 400.0)
    cols = [g for g in crew.urgent if g.get("module") == "smelter_column"]
    assert cols and cols[0]["resource"] == "iron-plate" and cols[0]["count"] == 8, crew.urgent   # 30/min / 3.75
    assert "more steel-plate" in note
    crew.urgent.clear()
    zones.head_supply(crew, 1, 401.0)
    assert not [g for g in crew.urgent if g.get("module") == "smelter_column"]       # once a HEAD_ASK_MIN
    goal = zones.input_goal("sulfur", 12, "why")
    assert goal["module"] == "workshop" and goal["per_minute"] == 12.0


def _plastic_crew(made):
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, pt = _head(crew, z, seg)
    crew.urgent.clear()
    z.head_asked = {}
    site.params["ports"].append({"item": "plastic-bar", "per_minute": 10.0, "bus_head": True, "fed": ["link"],
                                 "end": list(pt["end"]), "approach": list(pt["approach"])})
    crew.cell_rate = lambda item: made
    return crew


def test_a_build_waiting_on_plastic_queues_a_workshop_sized_to_the_gap_once_a_while():
    """Stream run 1204, minutes 1300-1360: two circuit-factory upgrades waited hours on "still 385 plastic-bar
    short: our cells make 13.2/min", and nothing asked for more plastic."""
    crew = _plastic_crew(13.2)
    note = zones.kit_short(crew, "plastic-bar", 385)
    shops = [g for g in crew.urgent if g.get("item") == "plastic-bar"]
    # the head's 10/min plus 385 over 30 minutes, less the 13.2 made
    assert len(shops) == 1 and shops[0]["per_minute"] == round(10 + 385 / 30 - 13.2, 1), crew.urgent
    assert "more plastic-bar queued" in note
    crew.urgent.clear()                                        # built (or dropped): still not asked again so soon
    assert zones.kit_short(crew, "plastic-bar", 385) == "" and not crew.urgent


def test_cells_that_make_enough_plastic_by_rate_queue_nothing():
    crew = _plastic_crew(60.0)
    assert zones.kit_short(crew, "plastic-bar", 385) == "" and not crew.urgent
    assert zones.kit_short(crew, "copper-cable", 385) == ""   # not a head input


def test_the_heads_spots_for_later_eras_are_kept_free_from_the_start():
    """Map 315719412: a copper trunk lay over the coal port's tile half an hour before the oil block needed it."""
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, _pt = _head(crew, z, seg)
    mouths = zones.head_mouths(z.corridors["spine"])
    assert all(z.blocks_belt(t) for t in mouths)
    z = pickle.loads(pickle.dumps(z))                                # after a restart too
    assert len(mouths) >= 4 * len(site.params["ports"]) and all(z.blocks_belt(t) for t in mouths)
    assert all({tuple(pt["end"]), tuple(pt["approach"])} <= mouths for pt in site.params["ports"])


def test_a_bus_goal_of_an_older_plan_lays_the_live_bus():
    """Run 463620: "bus segment 3", queued before segment 5 took over, made a second bus site with ports of its own."""
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, _pt = _head(crew, z, seg)
    z.opened[0] = {"built": {}}
    zones.run_bus_goal(crew, {"do": "bus", "segment": 0})
    assert [s.id for s in crew.base.of("bus")] == [site.id]


def test_the_land_between_the_wells_and_the_oil_block_is_looked_at():
    """Map 757466790: the wells lay past a strip of unseen land, so no crude line was planned."""
    from types import SimpleNamespace as NS
    looks = []
    world = NS(resources={"crude-oil": [(52, 260)]}, pos=(40, 77), observe_range=256, seen=set(),
               observe=lambda r, x, y, include: looks.append((x, y)))
    z = NS(corridors={"oil": NS(kind="oil", tiles={(94, 105), (183, 105)})})
    zones.crude_survey(world, z)
    for x, y in ((52, 260), (95, 180), (138, 105)):           # the wells, the way, the oil block: within one look (32)
        assert any(abs(a - x) <= 28 and abs(b - y) <= 28 for a, b in looks), (x, y, sorted(looks))


def test_steel_for_the_bus_comes_off_one_belt():
    """Eval steady-bus-20: the head's steel belt started at one furnace's chest: 3.75 a minute of the 72 it wanted."""
    from brain import outposts
    from brain.crew import Crew
    goal = zones.input_goal("steel-plate", 45, "why")
    assert outposts.SmelterColumn().layout(None, goal) == "line"
    col = Site("smelter_column", {"resource": "iron-plate", "ports": [{"item": "iron-plate", "fed": (0, 0)}]}, (0, 0),
               entities=[("stone-furnace", 0, 0, "north")] * 12)
    crew = Crew.__new__(Crew)
    crew.base = Base()
    assert crew.line_rate({"rate": 45.0}, col) == 45.0


def test_a_head_port_takes_what_a_near_mine_has_left_when_none_covers_it():
    """Eval final-oil: 56 coal a minute wanted, 47 left at the nearest mine: no belt at all, so no plastic."""
    from types import SimpleNamespace as NS
    from brain.crew import Crew
    import contextlib
    from brain.world import BuildError
    crew = object.__new__(Crew)
    crew.w, crew.log, crew._link_fails = NS(step=lambda k: contextlib.nullcontext()), lambda *a: None, {}
    crew._free_outputs = crew._belt_taps = lambda item, site, need: []
    tried = []

    def link(port, site, srcs, taps, ok):
        tried.append(port["per_minute"])
        if port["per_minute"] > ok:
            raise BuildError("no route")
        return {"from": "a tap", "belts": 9}, ""
    port = {"item": "coal", "end": [0, 0], "per_minute": 56.2, "bus_head": True}
    crew._budget = lambda item: {(60, 0): [43.0, 90.0], (50, 0): [99.0, 120.0], (900, 0): [0.0, 120.0]}
    crew._link_port = lambda p, s, a, b: link(p, s, a, b, 30)
    assert "20 of 56" in crew._part_feed(NS(id=17), port) and tried == [46.0, 20.0]
    crew._link_port = lambda p, s, a, b: link(p, s, a, b, 0)
    port["per_minute"] = 56.2
    assert crew._part_feed(NS(id=17), port) is None and port["per_minute"] == 56.2


def test_a_plate_is_short_only_while_the_blocks_that_take_it_wait_for_it():
    """Eval purple-1: copper "made 190, its ports want 523" while every block was fed or full, and the crew spent 45
    minutes on a field 320 tiles out; the upgrade blue science waited on stood last in the queue."""
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    _head(crew, z, seg)
    b = next(b for b in seg.blocks if b.ok and not b.growth and "iron-plate" in (b.spec.bus_in or {}))
    site = crew.base.add(Site("factory", {"item": b.product, "segment_block": b.key}, (0, 0)))
    assert zones.users_wait(crew, "iron-plate") is None                      # not looked at yet
    site.census = {"assembling-machine-1": {"working": 3, "full_output": 6}}
    assert zones.users_wait(crew, "iron-plate") is False and zones.backs_up(crew, "iron-plate", 1.0)
    site.census = {"assembling-machine-1": {"working": 3, "item_ingredient_shortage": 2}}
    assert zones.users_wait(crew, "iron-plate") is True
    crew.urgent[:] = [{"do": "build", "module": "outpost"}, {"do": "upgrade", "site": site.id}]
    zones._first_feeds(crew)
    assert crew.urgent[0] == {"do": "upgrade", "site": site.id}


def test_the_field_of_a_starving_head_goes_before_the_next_block():
    """Stream run 1204: the iron head got 19 of 130 a minute while circuits and green science went up first."""
    scan, w, z, seg = fresh_zones()
    crew = bus_crew(z, Base())
    site, pt = _head(crew, z, seg)
    item = pt["item"]
    field = {"do": "build", "module": "outpost", "for_head": item}
    block = {"do": "build", "module": "factory", "item": "logistic-science-pack"}
    _fed_by(crew, pt, 0.2 * pt["per_minute"])
    crew.urgent[:] = [block, field]
    zones._first_feeds(crew)
    assert crew.urgent == [field, block]
    _fed_by(crew, pt, pt["per_minute"])                                      # it gets what it takes: the block first
    crew.urgent[:] = [block, field]
    zones._first_feeds(crew)
    assert crew.urgent == [block, field]


def test_the_tile_a_bus_line_ends_towards_is_kept_free():
    scan, w, z, seg = fresh_zones()
    ends = zones.line_ends(seg.bus)
    assert ends and ends <= z.bus_tiles and not ends & {t for e in seg.bus.entities for t in e.tiles}
