"""Zones: the hybrid floorplan (docs/hybrid-plan.md, section 1). The brain keeps building organically in its START
YARD; from the first electric build an Atlas floorplan only RESERVES land outside it (the spine out of the yard, the
corridor to the oil, the silo spot, the next era's slots); from segment 1 on, the spine's blocks are placed into
their slots, designed with Atlas's strip designer, and the bus between them is laid for that era only.

    z = Zones()                                   # crew.zones; world.zones is the same object
    z.reserve(world, base)                        # start yard + floorplan + reserved tiles (world.free refuses them)
    z.blocks(tiles), z.blocks_belt(tile)          # what FreeWorld.free / free_belt ask
    seg = z.open_segment(1, world)                # slots, strip designs and the bus for red+green 30/min
    z.slot_block(item)                            # the segment's next unbuilt block for this item (or None)
    slot_build(z, block, world)                   # an Atlas block design as what Factory.build places

Atlas (bots/atlas) is used as a LIBRARY: its ledger, floorplan, bus, block designer and production graph. Atlas
itself is not run and nothing inside bots/atlas is changed.

Rules:
- the start yard is never reserved: it is a box around the base centre sized to the opening's buildings;
- nothing is reserved on or next to a building of ours (SITE_MARGIN), nor on any ore tile (the brain mines
  organically wherever it likes), nor on water, cliffs or unseen land;
- buildings may not stand on reserved tiles; belts may cross the corridors (spine, oil) but not the slots;
- a segment is sized to its era's targets (the production graph adds SUPPLY_MARGIN = 1.2 to every intermediate),
  never to the rocket's.

`ENABLED = False` turns all of it off: nothing is reserved, world.free behaves as before, factories go free-form.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

# Off until the segment bus and its taps are placed (README "Zones (hybrid)"): without the bus, a segment's
# factories are era-sized blocks fed by point-to-point links across the spine, on 18-23k reserved tiles taken
# from organic builds, a cost with none of the benefit yet. Tests switch it on (tests/test_zones.py).
# BRAIN_ZONES=1 forces it on, BRAIN_ZONES=0 off; unset: DEFAULT_ON. Either way zones only ever start in a fresh
# world: a world whose first zones build comes after START_BY_MIN (a resumed old base) never gets them.
DEFAULT_ON = True                 # on for new worlds since the overnight tests (test 5: green science automated at 199)
ENABLED = {"1": True, "0": False}.get(__import__("os").environ.get("BRAIN_ZONES", ""), DEFAULT_ON)
START_BY_MIN = 90.0

Tile = tuple[int, int]
YARD_MIN_HALF = 36        # the start yard reaches at least this far from the base centre each way
YARD_MAX_HALF = 90        # ... and at most this far
YARD_MARGIN = 10          # beyond the outermost opening building in it
YARD_REACH = 90           # buildings further than this from the centre are not the opening's (outposts, far mines)
SITE_MARGIN = 2           # reserved land keeps this far from any building of ours, its lanes and keepouts
HEAD = 32                 # spine tiles from its start kept for the head terminals (plates come in there by trunk)
HEAD_ROOM = 6             # ... the last of them free, so plates cross to the other half before the first block
HEAD_APRON = 6            # tiles beside the head, on both edges, where only belts go: the trunks' way to its ports
LABS_AFTER = 2            # make slots nearer the head than the labs (gears and red science)
HEAD_GAP = 4              # head terminals are this far apart (two bus taps side by side need four)
SPARE_SLOTS = 2           # make slots reserved beyond the era's blocks: a second copy, or a slot a design fits better
# General slots: more reserve slots along the spine for factories no era plans (belts, inserters, pipes, the next
# tiers' chains...). A free-form factory goal is designed into a free one (Factory._general_slot_design) before
# any open ground elsewhere: the base keeps growing along the spine instead of round the start yard.
GENERAL_SLOTS = 4
# Growth: a segment's bus is laid out from the start as if a copy of its science blocks stood in the spare slots
# (re-routing a laid bus for a copy added later moved 337 of 658 bus pieces in the fixture's segment 1). Nothing of
# a copy is built until its block runs flat out: then the copy and its few bus taps go up, nothing re-routed.
GROWTH = True
# No copies of the science blocks: the slot's labs take each pack from one bus line (design_bus keeps one line
# per spine half), the originals feed those lines, and bus-fed labs are not hand-fed, so a science copy's packs
# would only fill its chest. The intermediates every science block draws on (gears, circuits) get the copies.
GROWTH_SKIP = ("automation-science-pack", "logistic-science-pack", "chemical-science-pack",
               "military-science-pack", "production-science-pack", "utility-science-pack")
GROWTH_PRUNE = True       # drop a copy that would not feed the bus beside its original (design_segment)
GROW_FLAT_MIN = 10.0      # a block flat out (machines working, output never backed up) this long gets its copy
GROW_WORKING = 0.8        # share of its assemblers seen working
GROW_FULL = 0.1           # at most this share seen with output backed up
GROW_REPEAT_MIN = 30.0    # the same growth is asked again at most this often (an upgrade that did not happen)
# Growth in place (slot_grow.py): a flat-out block first gets more machines inside its own slot, its strips made
# longer, the same bus taps and the same out belt; only once its slot is full a copy (not for science) or faster
# machines. Run 20261130-103306: green science stood at 3 assemblers in a slot whose strips used 15 of its 34
# rows, and could grow only by faster machines (not researched) since science blocks get no copies.
GROW_IN_PLACE = True
ANCHOR_SHIFTS = (0, -24, 24, -48, 48)    # where along a yard side the spine may start
ANCHOR_GAPS = (1, 24, 48, 72)            # how far out from the yard
KEEP = 2                  # quick layouts finished with the oil corridor (the best by score)
RETRY_MIN = 20.0          # nothing fitted (too little land seen yet): try again after this many game minutes
POWER_SLOTS = 4           # steam station slots reserved on the shore nearest the spine (plan_power)
OIL_LAZY = True           # the oil corridor is reserved only once crude is known (Zones.reserve_oil), not up front
# era segments: the targets each is sized for (items a second; each later segment keeps the earlier ones). Segment 1
# is what the brain's road asks of red and green (roadmap.SCIENCE_RATE: 15/min each), not the whole era's 30
from .roadmap import SCIENCE_RATE as _ROAD  # noqa: E402

SEGMENTS = {1: {"automation-science-pack": _ROAD["automation-science-pack"] / 60,
                "logistic-science-pack": _ROAD["logistic-science-pack"] / 60}}
# Segment 2, the blue era, is cumulative: the whole floorplan planned again for red, green and blue together. Blocks
# that keep their design keep their slot (and stay built); blocks that change (gears and circuits grow for engines
# and advanced circuits, the labs take blue too) are reworked in their slots; the new ones (advanced circuits,
# engines, blue science) take the free make slots; the bus is patched (atlas relay: pieces no longer planned come
# up, missing ones go down). Oil products and steel come into the spine head by trunk, like the plates.
SEGMENTS[2] = {**SEGMENTS[1], "chemical-science-pack": _ROAD["chemical-science-pack"] / 60}
# The later eras, cumulative the same way: purple (rail, electric furnaces, productivity modules), yellow (low
# density structures, robot frames) and the rocket (more of them for the silo). Their fluid-made parts (batteries,
# processing units, electric engines, rocket fuel) are the brain's workshops, brought into the spine head like the
# plates; everything an assembler makes from bus items goes into a slot. An era that needs more slots than the
# floorplan holds grows the spine (Zones.extend): new slots past its end, the bus patched onto them.
SEGMENTS[3] = {**SEGMENTS[2], "production-science-pack": _ROAD["production-science-pack"] / 60}
SEGMENTS[4] = {**SEGMENTS[3], "utility-science-pack": _ROAD["utility-science-pack"] / 60}
ROCKET_PARTS_PER_MIN = 1.0
SEGMENTS[5] = {**SEGMENTS[4], "rocket-part": ROCKET_PARTS_PER_MIN / 60}
# items a segment takes in at its head that the brain makes outside the slots (queued when it opens, if nothing does)
SEGMENT_INPUTS = {2: ("plastic-bar", "sulfur", "steel-plate"),
                  3: ("plastic-bar", "sulfur", "steel-plate", "stone-brick", "stone"),
                  4: ("plastic-bar", "sulfur", "steel-plate", "stone-brick", "stone", "battery", "processing-unit",
                      "electric-engine-unit"),
                  5: ("plastic-bar", "sulfur", "steel-plate", "stone-brick", "stone", "battery", "processing-unit",
                      "electric-engine-unit", "rocket-fuel")}
PLAN_UPTO = 2             # (old worlds) the floorplan reserved land for the eras up to this one
# Linear progress (docs/blue-science-stall-analysis.md): the first floorplan reserves land for every era up to
# FINAL_ERA (purple), falling down PLAN_LADDER when the map has no room; later eras grow the spine. Nothing built
# is ever torn down at an era change: a built block keeps its design and slot and grows toward the new era's rate
# (in place, then its copy, then faster machines: grow_check), and the labs are designed with every pack lane up to
# FINAL_ERA from the first segment, so blue and purple only add bus lines to them. Every era past the last one
# planned at FINAL_ERA grows the same way. Run 20261130-103306 reworked the circuits and the 8 labs at minute 325;
# neither came back (circuits 0/min for 200 minutes).
FINAL_ERA = 3
STARVED_PER_MIN = 2.0     # a science the research takes, made slower than this, holds back eras past FINAL_ERA
PLAN_LADDER = (3, 2, 1)
SCIENCE_PACKS = frozenset(("automation-science-pack", "logistic-science-pack", "chemical-science-pack",
                           "military-science-pack", "production-science-pack", "utility-science-pack",
                           "space-science-pack"))
GROW_TARGET_REPEAT_MIN = 6.0   # a block short of its era's rate asks to grow again this often (each step 1.5x)
MALL_PLAN = ("transport-belt", "inserter")    # mall blocks with their bus taps planned from the start
MALL_PER_MIN = 10.0
STEADY_SWAPS = 60         # standing belts a new block's taps may turn into undergrounds (each swapped in place)
STEADY = True              # new plans keep every laid bus line on its lane and only add to it (steady_bus.py)
SEGMENT_ZONES = ("make", "science")       # smelting stays with the brain's fields; the spine head gets their lines
# a segment opens only once these are unlocked (and see ready()). The strip designer needs assemblers and
# long-handed inserters (automation): the zones test, seed 737373, researched logistics first, and segment 1
# failed "no layout candidate" until automation was in
# Segment 1 no longer waits for green science. It did (run 20261127-145615: its first red factory went 150 tiles out
# along the spine before any bus), but logistics needs red science, so the opening's red factory always stands
# before segment 1 can open, and a slot factory lays its bus first now (bus_first). Run 4f7178: green was in at
# minute ~111 and built round the start yard, logistics only by ~240 (the planner dropped it at minute 23), and
# segment 1 opened at 251, after the whole opening stood. The floorplan now asks for the research it waits on
# (gate_research) and opens once logistics and electric mining are in; green goes straight into its slot.
OPEN_RECIPES = {1: {"underground-belt", "assembling-machine-1", "long-handed-inserter"},
                2: {"chemical-science-pack", "advanced-circuit", "engine-unit"},
                3: {"production-science-pack", "rail", "electric-furnace", "productivity-module"},
                4: {"utility-science-pack", "low-density-structure", "flying-robot-frame", "processing-unit"},
                5: {"rocket-silo", "rocket-part"}}
# A factory for an item a later era plans waits for that era's slot once the era's recipes are in (instead of
# going up round the start yard), at most this many game minutes; past that (the era cannot open) it goes free-form
ERA_WAIT_MAX = 45.0
KEEP_COVER = 0.95         # a built block making at least this share of the next era's rate keeps its design
EXTEND_CELLS = 8          # spine cells one extension adds at most
EXTEND_TURNS = 3          # turns an extension may take where the land ahead is taken
# Crude wells known after the floorplan was drawn keep their ground (Zones.keep_wells_clear): a pumpjack is 3x3 on
# its well, its pole and pipe take about two tiles more, so no spine cell or slot comes nearer than this to a well.
# Run 20261130-150303: crude was found after the plan, and all three wells lay inside the spine 205 tiles out,
# where its bus and the later eras' slots would have gone on top of the pumpjacks (or the pumpjacks in their way).
WELL_KEEP = 3
WELL_FLOOR = 60000        # a crude well yields at least 20% (of 300000, the "100%" amount): 2 crude a second


# ==================================================================== the brain's world as an Atlas map scan
def scan_from_world(world, centre=None, name: str = "brain"):
    """An Atlas MapScan of what the brain has seen: terrain, ore tiles and the game's patch records. A snapshot
    (copies), so a background thread may plan on it."""
    from atlas.world.scan import MapScan, Patch
    ore: dict[Tile, str] = {}
    for res, tiles in (getattr(world, "resources", None) or {}).items():
        for t in tiles:
            ore[(int(t[0]), int(t[1]))] = res
    patches = []
    for p in getattr(world, "patches", None) or []:
        try:
            patches.append(Patch.from_json({"name": p["name"], "tiles": p.get("tiles", 0), "amount": p.get("amount", 0),
                                            "box": p["box"], "centre": p.get("centre") or p.get("nearest")}))
        except (KeyError, TypeError, ValueError):
            continue
    trees = set(getattr(world, "trees", {}) or {})
    # each known well's own amount as a one-tile patch (atlas design.oilfield.well_amounts reads the first patch
    # whose box holds the well): pumpjacks are counted on real yields, not on the field's average or 100%
    wells = []
    for t, a in dict(getattr(world, "well_amount", None) or {}).items():
        try:
            x, y, a = int(t[0]), int(t[1]), int(a)
        except (TypeError, ValueError, IndexError):
            continue
        if a > 0:
            a = max(a, WELL_FLOOR)               # the game's yield floor: a well never pumps under 20%
            wells.append(Patch("crude-oil", 1, a, (x, y, x, y), (x + 0.5, y + 0.5)))
    sc = MapScan(name, set(world.seen), set(world.water), set(world.cliffs), trees, ore, patches + wells,
                 tuple(centre) if centre else tuple(getattr(world, "pos", (0.0, 0.0))))
    sc.complete_patches()
    if wells:                                    # the wells' own patches before any field-wide record
        sc.patches.sort(key=lambda p: (p.name, not (p.name == "crude-oil" and p.tiles == 1), p.box))
    return sc


def _dilate(tiles, r: int) -> set[Tile]:
    if r <= 0:
        return set(tiles)
    out: set[Tile] = set()
    offs = [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)]
    for x, y in tiles:
        for dx, dy in offs:
            out.add((x + dx, y + dy))
    return out


def rect_tiles(box) -> set[Tile]:
    x0, y0, x1, y1 = box
    return {(x, y) for x in range(x0, x1) for y in range(y0, y1)}


def site_tiles(world, base) -> set[Tile]:
    """Every tile a building of ours stands on (what the world saw and what the sites recorded), plus the tiles
    kept free around them (lanes, keepout)."""
    out = {tuple(t) for t in getattr(world, "used", ()) or ()}
    fp = getattr(world, "footprint", None)
    for s in getattr(base, "sites", []) if base is not None else []:
        for e in getattr(s, "entities", None) or []:
            try:
                name, x, y, d = e[:4]
                out |= set(fp(name, x, y, d)) if fp is not None else {(math.floor(x), math.floor(y))}
            except Exception:  # noqa: BLE001 - a record we cannot read: its tiles are in world.used anyway
                continue
    out |= {tuple(t) for t in getattr(world, "lanes", ()) or ()}
    out |= {tuple(t) for t in getattr(world, "keepout", ()) or ()}
    return out


def start_yard(world, base, centre) -> tuple[int, int, int, int]:
    """The start yard: a box (x0, y0, x1, y1; x1, y1 exclusive) around the base centre that holds every
    building of the opening (those within YARD_REACH of the centre) plus YARD_MARGIN, at least YARD_MIN_HALF and
    at most YARD_MAX_HALF tiles from the centre each way."""
    cx, cy = int(round(centre[0])), int(round(centre[1]))
    near = [t for t in site_tiles(world, base) if abs(t[0] - cx) <= YARD_REACH and abs(t[1] - cy) <= YARD_REACH]
    x0, y0, x1, y1 = cx - YARD_MIN_HALF, cy - YARD_MIN_HALF, cx + YARD_MIN_HALF, cy + YARD_MIN_HALF
    if near:
        x0 = min(x0, min(t[0] for t in near) - YARD_MARGIN)
        y0 = min(y0, min(t[1] for t in near) - YARD_MARGIN)
        x1 = max(x1, max(t[0] for t in near) + YARD_MARGIN + 1)
        y1 = max(y1, max(t[1] for t in near) + YARD_MARGIN + 1)
    return (max(x0, cx - YARD_MAX_HALF), max(y0, cy - YARD_MAX_HALF),
            min(x1, cx + YARD_MAX_HALF), min(y1, cy + YARD_MAX_HALF))


def known_wells(world) -> set[Tile]:
    """The crude wells the brain knows: their tiles, or (a scan with only the game's patch records) the patches'
    centres, as atlas crude_fields reads them."""
    out = {(int(t[0]), int(t[1])) for t in ((getattr(world, "resources", None) or {}).get("crude-oil") or ())}
    if out:
        return out
    for p in getattr(world, "patches", None) or []:
        try:
            if p.get("name") == "crude-oil":
                c = p.get("centre") or p.get("nearest")
                c = (c["x"], c["y"]) if isinstance(c, dict) else c
                out.add((int(math.floor(c[0])), int(math.floor(c[1]))))
        except (KeyError, TypeError, ValueError, IndexError):
            continue
    return out


def well_ground(wells) -> set[Tile]:
    """The land the floorplan leaves to the wells' pumpjacks: WELL_KEEP round each well."""
    return _dilate({(int(w[0]), int(w[1])) for w in wells}, WELL_KEEP)


def planning_scan(scan, blocked: set[Tile]):
    """The scan with `blocked` tiles taken out of `seen`: the floorplan treats them like unsurveyed land, so no
    corridor or slot is ever laid on them."""
    from atlas.world.scan import MapScan
    return MapScan(scan.name, scan.seen - blocked, scan.water, scan.cliffs, scan.trees, scan.ore, scan.patches,
                   scan.spawn)


# ==================================================================== segment blocks (the era's production)
_ERA: dict = {}


def kit_for(world):
    """The Atlas kit the brain's research allows."""
    from atlas.plan.graph import Kit
    kn = getattr(world, "kn", None)
    done = set(getattr(kn, "researched", ()) or ())
    try:
        return cheap_belts(Kit.for_research(done))
    except Exception:  # noqa: BLE001 - names Atlas does not know: the plain red-science kit
        return Kit("assembling-machine-1", "stone-furnace", "inserter", "long-handed-inserter")


_PEAK: dict = {}


def peak_belt_flow() -> float:
    """Items a minute the busiest belt of the floorplan carries at FINAL_ERA's rates, eras 1..FINAL_ERA: a bus line
    (every block's take of one item summed) or a belt inside one block (a stage's output or input)."""
    if "v" not in _PEAK:
        from atlas.plan.graph import Kit
        k = Kit("assembling-machine-2", "steel-furnace", "inserter", "long-handed-inserter")
        peak = 0.0
        try:
            for era in range(1, FINAL_ERA + 1):
                bus: dict[str, float] = {}
                for s in segment_specs(era, k):
                    for i, v in s.bus_in.items():
                        bus[i] = bus.get(i, 0.0) + float(v)
                    for st in s.stages:
                        peak = max([peak, float(st.per_s)] + [float(v) for v in st.inputs.values()])
                peak = max([peak] + list(bus.values()))
            _PEAK["v"] = peak * 60.0
        except Exception:  # noqa: BLE001 - no plan to measure: the research's own (fastest) belts stay
            _PEAK["v"] = float("inf")
    return _PEAK["v"]


def cheap_belts(kit):
    """The kit with the cheapest belt tier that carries the floorplan's busiest belt (belts.tier), not the fastest
    researched one. Run 20261130-224114: once logistics-2 was in, every slot block and bus line was designed in
    fast belts (a circuit block's kit: 1709 fast belts, each five hand-crafted gears plus a yellow belt) for lines
    that carry at most 328 a minute through purple science, where a yellow belt carries 900."""
    import dataclasses
    from .belts import TIERS, TIER_ROOM
    names = [t["belt"] for t in TIERS]
    if kit.belt not in names:
        return kit
    need = peak_belt_flow()
    for t in TIERS[:names.index(kit.belt)]:
        if need <= TIER_ROOM * t["per_minute"]:
            return dataclasses.replace(kit, belt=t["belt"], underground=t["ug"])
    return kit


def era_blocks(n: int, kit):
    """(flows, specs) for segment n's targets with this kit: every block with its verified copies."""
    key = (n, kit)
    if key not in _ERA:
        from atlas.plan.blocks import decompose, verified
        from atlas.plan.graph import expand
        flows = expand(SEGMENTS[n], kit)
        _ERA[key] = (flows, verified(decompose(flows, kit), kit))
    return _ERA[key]


def segment_specs(n: int, kit, z=None) -> list:
    """The blocks of plan n that go into spine slots (make and labs), one entry per copy, feeders first: its era's
    blocks, then the extra blocks it took on (Zones.add_extra). Without `z` plan n is era n."""
    era = z.era_of(n) if z is not None else n
    _, specs = era_blocks(era, kit)
    if z is not None and era < FINAL_ERA and final_labs(z, n):
        # the labs as FINAL_ERA's: every pack lane from the start (blue and purple only add bus lines later)
        try:
            labs = [s for s in era_blocks(FINAL_ERA, kit)[1] if s.kind == "labs" and s.designable]
        except Exception:  # noqa: BLE001 - a kit the final era cannot plan: the era's own labs
            labs = []
        if labs:
            specs = [s for s in specs if s.kind != "labs"] + labs
    out = [s.at(max(1, s.copies)) for s in specs if s.zone in SEGMENT_ZONES and s.designable
           for _ in range(max(1, s.copies))]
    out.sort(key=lambda s: (s.depth, s.id))
    for item, per_min in sorted((z.extras_of(n) if z is not None else {}).items()):
        ex = extra_spec(item, per_min, kit)
        if ex is not None:
            out += [ex.at(max(1, ex.copies)) for _ in range(max(1, ex.copies))]
    return out


def final_labs(z, n: int) -> bool:
    """Are plan n's labs FINAL_ERA's (every pack lane)? Yes for a plan not opened yet in a world whose floorplan
    is linear, and for one opened so; an old world keeps the labs it opened with."""
    st = (z.opened or {}).get(n)
    if st is not None:
        return bool(st.get("final_labs"))
    return bool(z.__dict__.get("linear"))


def keep_all(z, n: int) -> bool:
    """Does plan n keep every built block of the last plan as it stands (linear growth)? An opened plan keeps the
    rule it opened with; one not opened yet follows the world (a linear floorplan)."""
    st = (z.opened or {}).get(n)
    if st is not None:
        return bool(st.get("keep_all"))
    return bool(z.__dict__.get("linear"))


_EXTRA: dict = {}


def extra_spec(item: str, per_min: float, kit):
    """A block for an item no era plans (a belt, an inserter, a pipe...): its recipe, inlining every ingredient
    that is not a bus item, so it takes only bus items in (base the factory on the bus). None when the strip
    designer lays it out in no slot."""
    key = (item, round(float(per_min), 2), kit)
    if key not in _EXTRA:
        try:
            from atlas.plan.blocks import BlockSpec, _stages, first_guess_copies, verified
            from atlas.plan.graph import expand, game
            gd = game()
            flows = expand({item: float(per_min) / 60}, kit)
            spec = BlockSpec(f"extra-{item}", "make", "make", item, float(per_min) / 60)
            _stages(spec, item, spec.per_s, flows, kit, gd)
            spec.depth = 9                      # after the era's own blocks (they keep their slots first)
            spec.copies = first_guess_copies(spec, gd)
            verified([spec], kit)
            _EXTRA[key] = spec if spec.copies else None
        except Exception:  # noqa: BLE001 - an item Atlas cannot plan: it stays free-form
            _EXTRA[key] = None
    return _EXTRA[key]


def growth_specs(specs, k: int) -> list:
    """Up to k planned copies for the spare slots: the busiest intermediate make blocks (never a science block:
    GROWTH_SKIP)."""
    make = [s for s in specs if s.zone == "make" and s.kind == "make" and s.product not in GROWTH_SKIP]
    out, seen = [], set()
    for s in sorted(make, key=lambda s: -float(getattr(s, "per_s", 0) or 0)):
        if s.id not in seen:
            out.append(s)
            seen.add(s.id)
    return out[:k]


def oil_slot_count(kit) -> int:
    """Oil slots the floorplan keeps: one per fluid block FINAL_ERA's oil plan has (refinery, plastic, sulfur), so
    the oil zone (oil_zone.py) is sized once for the last era planned, like the spine's labs. 1 when the kit cannot
    plan that era."""
    try:
        return max(1, sum(1 for s in era_blocks(FINAL_ERA, kit)[1] if s.kind == "oil"))
    except Exception:  # noqa: BLE001 - names Atlas does not know: the one slot as before
        return 1


def slot_demand(n: int, kit) -> dict[str, int]:
    """Spine slots segment n needs, by zone (the silo spot is kept from segment 1 on), and from the blue era on the
    oil slots (OIL_STUB: reserved with the floorplan, off the spine)."""
    specs = segment_specs(n, kit)
    out = {"make": sum(1 for s in specs if s.zone == "make"), "reserve": SPARE_SLOTS + GENERAL_SLOTS,
           "science": sum(1 for s in specs if s.zone == "science"), "silo": 1}
    if OIL_STUB and n >= 2:
        out["oil"] = oil_slot_count(kit)
    return out


# ==================================================================== the oil slots, reserved with the floorplan
# Run 20261130-224114: the oil slots were planned only once crude was known (OIL_LAZY), as a 10-tile corridor all the
# way from the crude field (220 tiles out) to the spine, across a base that had grown for 260 minutes: "no oil
# corridor fits yet" five times, plastic and sulfur fell back to workshops (one 230 tiles from water), and blue was
# never automated. Now the oil slots are reserved with everything else, before any crude is seen: a short OIL_W stub
# straight out from the spine with the refinery's and the chemical plants' slots along it. Once crude is known only a
# narrow crude line (OIL_LINE_W: a pipe, its poles, a spare row) has to find its way from the field to the stub.
OIL_STUB = True
OIL_STUB_MAX = 150        # tiles an oil stub runs out from the spine at most
OIL_LINE_W = 3            # the crude line corridor from the field to the stub
LINE_ROUTE_LIMIT = 2_000_000   # A* steps a crude line search may take (maps 2705966968, 4107246079: 400k fell short)
OIL_STUB_TRIES = 48       # stub starts tried along the spine (head first)
OIL_LANES = ["pipe:crude", "pipe:product", "belt", "belt", "poles", "walk"]


def _undo_oil(fp, before_slots: list, before_corr: set) -> None:
    """Take back a stub try: its corridors (and spurs) and its slots."""
    led = fp.ledger
    for s in [s for s in fp.slots if s not in before_slots]:
        led.release(s.id)
    fp.slots = list(before_slots)
    for cid in [c for c in fp.corridors if c not in before_corr]:
        led.release(cid)
        del fp.corridors[cid]


def place_oil_stub(fp, want: int, after: int = 0) -> list:
    """The oil slots off the spine, before any crude is known:
    - an OIL_W corridor straight out from a spine side edge (spine_joins: clear of corners and ends, room for its
      terminals), starting past `after` (the head's terminals);
    - `want` oil slots along it, beyond the spine's own slot band (spurs where the stub is short).
    The stub joins the spine (its bus terminals for plastic, sulfur and coal) and serves no field yet: the crude line
    (Zones.plan_oil) joins it once crude is known. Returns the oil slots ([] and nothing claimed when none fits)."""
    from atlas.layout.bus import locate, runs_of
    from atlas.layout.floorplan import DIRS, OIL_W, SLOT_D, SLOT_W, _lay, _oil_spurs, place_slots, spine_joins
    from atlas.layout.ledger import rect
    if want <= 0 or "spine" not in fp.corridors or "oil" in fp.corridors:
        return []
    sp = fp.corridors["spine"]
    led = fp.ledger
    runs = runs_of(sp)
    starts: dict = {}
    for t in spine_joins(fp, width=OIL_W):
        loc = locate(runs, t, sp.width)
        if loc is None or (loc[0] == 0 and loc[1] <= after):
            continue
        out = next((d for d in DIRS if (t[0] + d[0], t[1] + d[1]) not in sp.tiles), None)
        if out is None:
            continue
        key = (loc[0], loc[1] // (OIL_W + 2), loc[2])          # one start per stretch of edge
        if key not in starts or loc[1] < starts[key][0][1]:
            starts[key] = (loc, t, out)
    half = OIL_W // 2
    for loc, t, o in sorted(starts.values(), key=lambda v: (v[0][0], v[0][1], v[0][2]))[:OIL_STUB_TRIES]:
        path, tiles = [], set()
        for j in range(OIL_STUB_MAX):
            if o == (0, -1):
                q = (t[0] - half, t[1] - j - OIL_W)
            elif o == (0, 1):
                q = (t[0] - half, t[1] + 1 + j)
            elif o == (-1, 0):
                q = (t[0] - j - OIL_W, t[1] - half)
            else:
                q = (t[0] + 1 + j, t[1] - half)
            sq = rect(q[0], q[1], OIL_W, OIL_W) - tiles
            if not led.fits(sq, allow_ore=False):
                break
            path.append((q, o))
            tiles |= sq
        if len(path) < SLOT_D + 2 + SLOT_W:
            continue
        before_slots, before_corr = list(fp.slots), set(fp.corridors)
        c = _lay(fp, "oil", "oil", OIL_W, path, list(OIL_LANES), "spine", None)
        got = place_slots(fp, c, {"oil": want}, first=SLOT_D + 2)
        if len(got) < want:
            got += _oil_spurs(fp, c, want - len(got))
        if len(got) >= want:
            spurs = [cid for cid in fp.corridors if cid not in before_corr and cid != "oil"]
            if not spurs:                      # the stub ends a few tiles past its last slot: no land taken for nothing
                need = max(s.order for s in got) + SLOT_W + 2
                if need < len(path):
                    from atlas.layout.ledger import Claim
                    path = path[:need]
                    keep: set = set()
                    for q, _ in path:
                        keep |= rect(q[0], q[1], OIL_W, OIL_W)
                    led.release("oil")
                    led.claim(keep, Claim("corridor", "oil", "oil"))
                    c.path, c.tiles = path, keep
            fp.__dict__["oil_stub"] = {"join": list(t), "out": list(o), "length": len(path)}
            return got
        _undo_oil(fp, before_slots, before_corr)
    fp.warnings.append(f"no oil stub with {want} oil slots fits off the spine")
    return []


def stub_open(fp) -> bool:
    """Can a crude line leave the oil stub: is there open ground from its side to past everything the floorplan takes
    (or to land not seen yet)? Map 757466790: the spine turned twice round the stub, the pocket between held 2000
    tiles, and no crude line from any field ever fitted."""
    from atlas.layout.ledger import rect
    stub = set().union(*(c.tiles for c in fp.corridors.values() if c.kind == "oil")) if fp.corridors else set()
    if not stub:
        return True
    taken = stub.union(*(c.tiles for c in fp.corridors.values()), *(s.tiles for s in fp.slots))
    x0, x1 = min(t[0] for t in taken) - 4, max(t[0] for t in taken) + 4
    y0, y1 = min(t[1] for t in taken) - 4, max(t[1] for t in taken) + 4
    w, led, seen = OIL_LINE_W, fp.ledger, fp.scan.seen
    todo = [(x + dx, y + dy) for x, y in stub for dx, dy in ((-w, 0), (1, 0), (0, -w), (0, 1))]
    done = set(todo)
    while todo:
        t = todo.pop()
        if not led.fits(rect(t[0], t[1], w, w)):
            if t not in seen and t not in taken:
                return True
            continue
        if not (x0 < t[0] < x1 and y0 < t[1] < y1):
            return True
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            q = (t[0] + dx, t[1] + dy)
            if q not in done:
                done.add(q)
                todo.append(q)
    return False


# ==================================================================== the floorplan, out of the start yard
def _base_ledger(scan_p):
    """A ledger with every basic ore tile (and FIELD_MARGIN round it) claimed: the spine and slots keep off all
    ore, so the brain can still mine wherever it likes."""
    from atlas.layout.floorplan import FIELD_MARGIN
    from atlas.layout.ledger import Claim, Ledger
    from atlas.world.scan import CRUDE
    led = Ledger(scan_p)
    by: dict[str, set[Tile]] = {}
    for t, name in scan_p.ore.items():
        if name != CRUDE:
            by.setdefault(name, set()).add(t)
    for name, tiles in sorted(by.items()):
        keep = {t for t in _dilate(tiles, FIELD_MARGIN) if led.free(t)}
        if keep:
            led.claim(keep, Claim("field", f"ore-{name}", name))
    return led


def _copy_ledger(led):
    from atlas.layout.ledger import Ledger
    out = Ledger(led.scan)
    out._owner = dict(led._owner)
    out._tiles = {k: set(v) for k, v in led._tiles.items()}
    out._claims = dict(led._claims)
    return out


def _anchors(yard) -> list[tuple[Tile, tuple[int, int]]]:
    """Spine starts just outside each side of the yard, heading away from it."""
    from atlas.layout.floorplan import SPINE_W
    x0, y0, x1, y1 = yard
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    W = SPINE_W
    out = []
    for gap in ANCHOR_GAPS:
        for s in ANCHOR_SHIFTS:
            out.append(((x1 + gap, cy - W // 2 + s), (1, 0)))
            out.append(((x0 - gap - W, cy - W // 2 + s), (-1, 0)))
            out.append(((cx - W // 2 + s, y1 + gap), (0, 1)))
            out.append(((cx - W // 2 + s, y0 - gap - W), (0, -1)))
    return out


def _layout(scan_p, base_led, anchor, heading, want: dict[str, int], oil: bool):
    """One floorplan: the spine from `anchor`, the oil corridor (optional), then the slots past the head."""
    from atlas.layout.bus import runs_of
    from atlas.layout.floorplan import MAX_SPINE, SLOTS_PER_CELL, Floorplan, grow_spine, place_oil, place_slots
    fp = Floorplan(scan_p, _copy_ledger(base_led), anchor, heading, demand=dict(want))
    fp.demand.setdefault("oil", 0)
    cells = min(MAX_SPINE, math.ceil(sum(want.values()) / SLOTS_PER_CELL) + 3)
    sp = grow_spine(fp, anchor, heading, None, 1, cells)
    if sp is None:
        return None
    if oil:
        place_oil(fp)
    lo = runs_of(sp)[0].span()[0]
    if OIL_STUB and want.get("oil") and "oil" not in fp.corridors:
        place_oil_stub(fp, int(want["oil"]), after=lo + HEAD + 4)
    # the labs stand third along the spine, as they are built (build_order): past every make slot, their pack lines
    # took more of the bus than all the blocks before them
    rest = {z: n for z, n in want.items() if z != "oil"}
    for zone, n in (("make", min(LABS_AFTER, rest.get("make", 0))), ("science", rest.get("science", 0))):
        if n:
            place_slots(fp, sp, {zone: n}, after=(0, lo + HEAD))
            rest[zone] -= n
    place_slots(fp, sp, rest, after=(0, lo + HEAD))
    return fp


def _score(fp, want: dict[str, int], centre) -> float:
    got = sum(min(len(fp.zone(z)), n) for z, n in want.items())
    sp = fp.corridors.get("spine")
    head = sp.cells[0] if sp and sp.cells else fp.anchor
    s = 10.0 * got + (8.0 if "oil" in fp.corridors else 0.0)
    s -= 0.02 * math.dist((head[0] + 20, head[1] + 20), centre)
    s -= 0.01 * sum(c.length for c in fp.corridors.values() if c.kind == "oil")
    return s


def plan_floor(scan, yard, blocked: set[Tile], want: dict[str, int], centre, log=None, ranked: bool = False):
    """The best floorplan whose spine starts at the start yard's edge: quick layouts (spine, oil stub and slots) from
    every anchor; unless OIL_LAZY, the best KEEP are then finished with the oil corridor. None when no spine fits.
    ranked: every quick layout, best first (Zones.plan checks them in turn: assign_slots)."""
    scan_p = planning_scan(scan, blocked | rect_tiles(yard))
    base_led = _base_ledger(scan_p)
    quick = []
    for anchor, heading in _anchors(yard):
        fp = _layout(scan_p, base_led, anchor, heading, want, oil=False)
        if fp is not None:
            quick.append((_score(fp, want, centre), anchor, heading, fp))
    quick.sort(key=lambda q: -q[0])
    if ranked:
        return [q[3] for q in quick]
    best = None
    if OIL_LAZY:                  # the oil corridor comes later, once crude is known (Zones.reserve_oil)
        best = quick[0][3] if quick else None
        if log and best is not None:
            log(f"[zones] spine from {best.anchor} heading {best.heading}: {best.metrics['slots']}")
        return best
    for _, anchor, heading, _fp in quick[:KEEP]:
        fp = _layout(scan_p, base_led, anchor, heading, want, oil=True)
        if fp is not None and (best is None or _score(fp, want, centre) > _score(best, want, centre)):
            best = fp
    if log and best is not None:
        log(f"[zones] spine from {best.anchor} heading {best.heading}: {best.metrics['slots']}")
    return best


# ==================================================================== every block's slot, checked before land is taken
# The kits a block may be designed with through FINAL_ERA: the first slot factories' (assembling machine 1, plain
# inserters, small poles) and the later ones' (assembling machine 2, steel furnaces, fast inserters, medium poles).
# Belts stay yellow (cheap_belts). A slot is a block's only if its peak design (FINAL_ERA's rate, the most machines)
# fits there with each of them.
VERIFY_KITS = (("assembling-machine-1", "stone-furnace", "inserter", "long-handed-inserter", "transport-belt",
                "underground-belt", "small-electric-pole"),
               ("assembling-machine-2", "steel-furnace", "fast-inserter", "long-handed-inserter", "transport-belt",
                "underground-belt", "medium-electric-pole"))
VERIFY_TRIES = 6          # quick layouts (best first) checked block by block before a plan is taken short


def verify_kits() -> list:
    from atlas.plan.graph import Kit
    return [Kit(*k) for k in VERIFY_KITS]


def assign_slots(fp, upto: int = FINAL_ERA) -> tuple[dict, list[str]]:
    """Each block of the eras up to `upto` gets its slot, in build order (build_order.plan_steps): the free make slot
    nearest the spine's head whose design fits with every kit of VERIFY_KITS (the labs: a science slot). Then the
    reserve slots are tried, only once every make slot is taken. The oil blocks are checked in the oil slots (atlas
    design_fluid, as oil_zone builds them). Returns ({block key: slot id}, problems); no problems means every
    factory the floorplan will ever build through `upto` has a slot it fits in."""
    from atlas.sim.blocks import place
    from . import build_order
    kits = verify_kits()
    mem = _memory()
    by_kit = []
    for k in kits:
        try:
            by_kit.append((k, dict(build_order._keyed(segment_specs(upto, k)))))
        except Exception:  # noqa: BLE001 - a kit atlas cannot plan this era with: not checked
            continue
    if not by_kit:
        return {}, [f"no kit plans era {upto}"]
    order: list[str] = []
    for k, _specs in by_kit:
        for st in build_order.plan_steps(k):
            if st["kind"] in ("block", "labs") and st["era"] <= upto and st["key"] not in order:
                order.append(st["key"])
    spine = [s for s in fp.slots if s.corridor == "spine"]
    pools = {"make": sorted((s for s in spine if s.zone == "make"), key=lambda s: (s.order, s.id)) +
             sorted((s for s in spine if s.zone == "reserve"), key=lambda s: (s.order, s.id)),
             "science": sorted((s for s in spine if s.zone == "science"), key=lambda s: (s.order, s.id))}
    used: set[str] = set()
    smap: dict[str, str] = {}
    probs: list[str] = []
    for key in order:
        pairs = [(specs[key], k) for k, specs in by_kit if key in specs]
        zone = "science" if pairs[0][0].zone == "science" else "make"
        why = ""
        for slot in pools[zone]:
            if slot.id in used:
                continue
            bad = []
            for spec, k in pairs:
                wd, errs = place(fp, spec, slot, _Designer(mem), k)
                if wd is None or errs:
                    bad = errs or [f"{key}: no design in {slot.id}"]
                    break
            if not bad:
                smap[key] = slot.id
                used.add(slot.id)
                break
            why = why or bad[0]
        else:
            probs.append(f"{key}: no free {zone} slot holds its design" + (f" ({why[:120]})" if why else ""))
    probs += _check_oil_slots(fp, [k for k, _ in by_kit])
    _save_memory()
    return smap, probs


def _check_oil_slots(fp, kits) -> list[str]:
    """Do FINAL_ERA's oil blocks (refinery, plastic, sulfur) fit in the floorplan's oil slots? [] when they do, or
    when the floorplan plans no oil slots (an older world: the oil corridor comes lazily)."""
    slots = sorted(fp.zone("oil"), key=lambda s: s.order)
    if not slots or not OIL_STUB:
        return []
    from atlas.design.fluid import design_fluid
    from atlas.sim.blocks import ports_ok
    probs = []
    for k in kits:
        try:
            specs = sorted((s for s in era_blocks(FINAL_ERA, k)[1] if s.kind == "oil"),
                           key=lambda s: (s.product != "petroleum-gas", s.id))
        except Exception:  # noqa: BLE001
            continue
        if len(slots) < len(specs):
            probs.append(f"the oil stub holds {len(slots)} slots for {len(specs)} oil blocks")
            continue
        for spec, slot in zip(specs, slots):
            x0, y0, rw, rh = slot.rect
            w, d = (rw, rh) if slot.side[1] != 0 else (rh, rw)
            try:
                des = design_fluid(spec, k, w, d, ports_ok(fp, slot, w, d))
            except Exception as exc:  # noqa: BLE001
                des, why = None, f"{type(exc).__name__}"
            if des is None:
                probs.append(f"{spec.id}: no fluid design in {slot.id} ({k.assembler})")
    return probs


# The block memory: every block design the strip designer makes is kept (atlas design.memory, keyed by the whole
# problem: block, rate, slot size, tappable edge, kit) in runs/local/designs/slot_blocks.json, so a block is designed
# once in all runs and the plans, restarts and later eras find the same layout. Each built block's own design is
# also kept with its plan (Zones.mark_built), so what stands is what every later plan of that slot holds.
MEMORY_PATH = None        # set by bot.run (the run's designs folder); None: this process only
_MEM: dict = {}


def _memory():
    from atlas.design.memory import Memory
    path = MEMORY_PATH
    m = _MEM.get(path)
    if m is None:
        try:
            m = Memory(path)
        except Exception:  # noqa: BLE001 - a broken store: start a fresh one for this process
            m = Memory()
            m.path = __import__("pathlib").Path(path) if path else None
        _MEM.clear()
        _MEM[path] = m
        m.__dict__["saved_misses"] = m.misses
    return m


def _save_memory() -> None:
    m = _MEM.get(MEMORY_PATH)
    if m is None or m.misses == m.__dict__.get("saved_misses"):
        return
    try:
        m.save()
        m.__dict__["saved_misses"] = m.misses
    except Exception:  # noqa: BLE001 - memory is an aid: never fails a plan
        pass


# ==================================================================== what a segment returns
@dataclass
class SegBlock:
    key: str                         # "<block id>#<copy>": stable across re-plans
    spec: object                     # atlas BlockSpec (this copy's rate)
    slot: object                     # atlas Slot
    wd: object | None = None         # atlas WorldDesign, None when nothing fits
    ports: list[dict] = field(default_factory=list)   # {"io", "item", "tile" (spine edge), "x", "rate"}
    taps: list[dict] = field(default_factory=list)    # per input port: {"item", "line", "lat", "tile", "splitter"}
    problems: list[str] = field(default_factory=list)
    n: int = 1                       # the segment it belongs to
    growth: bool = False             # a planned copy for when the block falls short (built only then)

    @property
    def product(self) -> str:
        return self.spec.product

    @property
    def rect(self) -> tuple[int, int, int, int]:
        return self.slot.rect

    @property
    def ok(self) -> bool:
        return self.wd is not None and not self.problems


@dataclass
class Segment:
    n: int
    targets: dict
    kit: object
    blocks: list[SegBlock] = field(default_factory=list)
    head: list = field(default_factory=list)          # atlas Terminals: plates in at the spine head (by trunk)
    bus: object | None = None
    problems: list[str] = field(default_factory=list)

    def items(self) -> set[str]:
        return {b.product for b in self.blocks if b.spec.kind == "make"}

    def consumed(self) -> set[str]:
        """Items a make block takes off the bus (the blocks the brain builds; labs are not one of them). A block
        whose product is one of these puts it on the bus; any other product goes into its output chest."""
        return {p["item"] for b in self.blocks if b.ok and b.spec.kind == "make" for p in b.ports if p["io"] == "in"}

    def feeds_line(self, block) -> bool:
        """Does a planned bus line start at this block's output (a source terminal of a kept line)? Atlas keeps
        one line per spine half and drops one with nobody to feed, so a block's output may have none."""
        if self.bus is None:
            return False
        owner = f"{block.key}@{block.slot.id}"
        return any(t.io == "src" and t.owner == owner for ln in self.bus.lines.values() for t in ln.terms)

    def inputs_of(self, blocks) -> set[str]:
        """The bus lines these blocks draw on (their input ports' items; a labs lane for a pack no block makes
        yet has no line)."""
        made = self.items()
        return {p["item"] for b in blocks if b.ok for p in b.ports
                if p["io"] == "in" and (p["item"] not in SCIENCE_PACKS or p["item"] in made)}

    def jobs(self) -> dict[str, list]:
        """The planned bus as placement steps, one list per belt network ("bus:<item>": the item's lines, their
        transfers, taps and injections; "bus:poles": the poles along the spine and across it)."""
        if self.bus is None:
            return {}
        cache = self.__dict__.get("_jobs")
        if cache is None:
            from atlas.build.compile import bus_jobs
            cache = self.__dict__["_jobs"] = {j.name: j.steps for j in bus_jobs(self.bus)}
        return cache

    def demand(self, blocks) -> dict[str, float]:
        """What these blocks take a second of each item no block of the segment makes (the head's plates)."""
        made = {b.product for b in self.blocks if b.ok}
        out: dict[str, float] = {}
        for b in blocks:
            for item, rate in b.spec.bus_in.items():
                if item not in made and item not in SCIENCE_PACKS:    # a later era's pack lane: no head port
                    out[item] = out.get(item, 0.0) + rate
        return out

    def head_ports(self, spine) -> list[dict]:
        """The head terminals as brain feed ports: a trunk's last belt stands just outside the spine's edge and
        faces into it (the bus's injection belt starts on the edge tile)."""
        from atlas.layout.bus import runs_of
        runs = runs_of(spine)
        W = spine.width
        out = []
        for t in self.head:
            r = runs[t.run]
            lat_out = -1 if t.side < 0 else W
            end, appr = r.tile(t.pos, lat_out), r.tile(t.pos, lat_out - 1 if t.side < 0 else lat_out + 1)
            face = r.side_dir(t.side)
            from atlas.design.model import opposite
            out.append({"item": t.item, "end": list(end), "approach": list(appr), "chest": None, "inserter": None,
                        "face": opposite(face), "feed": True, "per_minute": round(t.rate * 60, 1), "fed": None,
                        "bus_head": True})
        return out


# ==================================================================== the zones themselves
class Zones:
    """The ledger side of the hybrid: the start yard, the reserved land, the era segments. Pickled with the crew
    (persist.py): only plain state and the Atlas corridor and slot records; the floorplan's ledger and every
    design are rebuilt from the world when needed."""

    def __init__(self):
        self.yard: tuple[int, int, int, int] | None = None
        self.centre: tuple[float, float] | None = None
        self.corridors: dict = {}            # atlas Corridor by id (the spine, the oil corridor and its spurs)
        self.slots: list = []                # atlas Slot (every zone: make, reserve, science, silo, oil)
        self.block: set[Tile] = set()        # no buildings here
        self.belt_ok: set[Tile] = set()      # ... but belts may cross these (the corridors)
        self.slot_only: set[Tile] = set()    # block - belt_ok: the slots, where not even a belt goes
        self.anchor: Tile | None = None
        self.heading: tuple[int, int] | None = None
        self.opened: dict[int, dict] = {}    # segment -> {"built": {block key: site centre}, "minute": ...}
        self.warnings: list[str] = []
        self.tried_minute: float | None = None
        self.bus_tiles: set[Tile] = set()    # every tile of an open segment's planned bus: no organic belt either
        self.tried_open: float | None = None  # the minute a segment was last worked out to open (once a minute)
        self.oil_tried: float | None = None  # when the lazy oil corridor was last tried (OIL_LAZY)
        self._fp = None                      # transient: the rebuilt Floorplan
        self._seg: dict = {}                 # transient: computed Segments

    # ------------------------------------------------------------ persistence
    def __getstate__(self):
        st = dict(self.__dict__)
        st["_fp"] = None
        st["_seg"] = {}
        st.pop("_world", None)
        st.pop("_grow_plans", None)          # transient: in-place growth plans (worked out again when asked)
        st.pop("_oil", None)                 # transient: the oil zone's design (oil_zone.design_oil)
        return st

    def __setstate__(self, st):
        self.__dict__.update(st)
        self.__dict__.setdefault("_fp", None)
        self.__dict__.setdefault("_seg", {})
        for k, v in (("bus_tiles", set()), ("oil_tried", None), ("tried_open", None)):
            self.__dict__.setdefault(k, v)
        try:
            self._refresh()                  # what an older save kept free may be less than now
        except Exception:  # noqa: BLE001 - a save without a floorplan yet
            pass

    # ------------------------------------------------------------ queries (the hot path of world.free)
    @property
    def reserved(self) -> bool:
        return bool(self.block)

    def blocks(self, tiles) -> bool:
        """Would a building on these tiles stand on reserved land?"""
        if not ENABLED or not self.block:
            return False
        return not self.block.isdisjoint(tiles)

    def refused(self) -> set[Tile]:
        """Every tile no building may use (empty while zones are off). Planners that work on their own snapshot
        of the ground (fab's Grid, the workshop floor) add it to their keepout."""
        return self.block if ENABLED else set()

    def refused_slots(self) -> set[Tile]:
        """Reserved slot tiles: not even a belt or a pole may use them (corridors they may cross)."""
        return (self.__dict__.get("slot_only", set()) | self.__dict__.get("mouths", set())) if ENABLED else set()

    def blocks_belt(self, t) -> bool:
        """Would a belt on this tile stand on a reserved slot (corridors are fine)?"""
        if not ENABLED or not self.block:
            return False
        return (t[0], t[1]) in self.__dict__.get("slot_only", ()) or (t[0], t[1]) in self.__dict__.get("mouths", ())

    def in_yard(self, t) -> bool:
        if self.yard is None:
            return False
        x0, y0, x1, y1 = self.yard
        return x0 <= t[0] < x1 and y0 <= t[1] < y1

    def zone_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in self.slots:
            out[s.zone] = out.get(s.zone, 0) + 1
        return out

    def slot_of(self, sid: str):
        return next((s for s in self.slots if s.id == sid), None)

    # ------------------------------------------------------------ reservations
    def snapshot(self, world, base) -> dict:
        """What planning needs, copied from the live world (on the crew's thread: the foreman keeps observing
        while a worker plans, so the worker must never read the world's own sets)."""
        centre = (base.centre if base is not None else None) or getattr(world, "pos", (0.0, 0.0))
        kit = kit_for(world)
        wants = [slot_demand(e, kit) for e in PLAN_LADDER]
        return {"centre": tuple(centre), "yard": start_yard(world, base, centre),
                "scan": scan_from_world(world, centre), "blocked": _dilate(site_tiles(world, base), SITE_MARGIN),
                "want": wants[0], "want_min": wants[-1], "wants": wants, "wells": known_wells(world)}

    def _no_go(self, snap: dict) -> set[Tile]:
        """What a new spine or slot keeps off: our buildings (snap["blocked"]: a standing pumpjack is one) and the
        known wells' ground (WELL_KEEP), so a floorplan drawn or grown after crude is seen goes round the wells.
        Not for plan_oil: place_oil claims the wells' ground for its field, so it must stay open land there."""
        wells = set(snap.get("wells") or ()) | {tuple(w) for w in (self.__dict__.get("wells_kept") or ())}
        return set(snap["blocked"]) | well_ground(wells)

    def plan(self, world=None, base=None, log=None, snap: dict | None = None):
        """The start yard and the floorplan from a snapshot (no game actions): (centre, yard, floorplan or None).
        With `snap` it touches nothing live, so it may run on a worker thread; apply() puts it into effect."""
        snap = snap or self.snapshot(world, base)
        blocked = self._no_go(snap)
        wants = list(snap.get("wants") or [w for w in (snap["want"], snap.get("want_min")) if w])
        if OIL_STUB and len(wants) == len(PLAN_LADDER):
            fp = self._plan_checked(snap, blocked, wants, log)
            if fp is not None:
                return snap["centre"], snap["yard"], fp
            if log:
                log("[zones] no floorplan holds every block, the oil slots included: the best one there is is taken "
                    "(its warnings say what is short)")
        fp = None
        for k, want in enumerate(wants):
            # every era up to FINAL_ERA if the land holds it; else the next rung down (later eras grow the spine).
            # A plan short of make, science or silo slots is no plan for that rung: place_slots gives way silently
            for w2 in (want, {**want, "reserve": SPARE_SLOTS}):
                got = plan_floor(snap["scan"], snap["yard"], blocked, w2, snap["centre"], log=log)
                if got is not None and not set(got.metrics.get("short") or {}) - {"reserve", "oil"}:
                    fp = got
                    break
                if got is not None and k == len(wants) - 1 and fp is None:
                    fp = got                     # the last rung: the best there is (ready() checks the room)
            if fp is not None:
                upto = PLAN_LADDER[k] if k < len(PLAN_LADDER) and len(wants) == len(PLAN_LADDER) else None
                fp.__dict__["planned_upto"] = upto
                if upto is not None and upto < FINAL_ERA and log:
                    log(f"[zones] the floorplan holds the eras up to {upto} only; later ones grow the spine")
                break
        if fp is not None and OIL_STUB and "spine" in fp.corridors and "slot_map" not in fp.__dict__:
            try:
                smap, probs = assign_slots(fp, fp.__dict__.get("planned_upto") or 1)
            except Exception as exc:  # noqa: BLE001 - no map: the blocks take slots as design_segment finds them
                smap, probs = {}, [f"slots not assigned: {type(exc).__name__}: {str(exc)[:100]}"]
            fp.__dict__["slot_map"] = smap
            fp.warnings += probs[:5]
        return snap["centre"], snap["yard"], fp

    def _plan_checked(self, snap: dict, blocked: set, wants: list, log=None):
        """The floorplan that holds every block of every era up to the highest rung of PLAN_LADDER it can: every
        slot zone it wants (the oil slots included, only the reserve may come short), and every block's peak design
        checked in its own slot (assign_slots: build order, nearest the head first). The best VERIFY_TRIES quick
        layouts of each rung are checked in turn. None when no layout of any rung checks out."""
        for k, want in enumerate(wants):
            era = PLAN_LADDER[k]
            for w2 in (want, {**want, "reserve": SPARE_SLOTS}):
                cands = plan_floor(snap["scan"], snap["yard"], blocked, w2, snap["centre"], ranked=True)
                cands = [c for c in cands if stub_open(c)] or cands      # a crude line has to reach the oil slots
                for got in cands[:VERIFY_TRIES]:
                    short = set(got.metrics.get("short") or {}) - {"reserve"}
                    if short:
                        continue
                    smap, probs = assign_slots(got, era)
                    if probs:
                        if log:
                            log(f"[zones] a floorplan from {got.anchor} does not hold every block: {probs[0][:140]}")
                        continue
                    got.__dict__.update(slot_map=smap, planned_upto=era)
                    if log:
                        log(f"[zones] spine from {got.anchor} heading {got.heading}: {got.metrics['slots']}; every "
                            f"block up to era {era} checked in its slot ({len(smap)} blocks)"
                            + (f", oil stub {got.__dict__['oil_stub']['length']} tiles" if got.__dict__.get('oil_stub')
                               else ""))
                        if era < FINAL_ERA:
                            log(f"[zones] the floorplan holds the eras up to {era} only; later ones grow the spine")
                    return got
        return None

    def apply(self, centre, yard, fp, log=None) -> int:
        """Keep the floorplan's corridors and slots and reserve their tiles. Returns how many tiles."""
        self.centre, self.yard = tuple(centre), tuple(yard)
        if fp is None or "spine" not in fp.corridors:
            self.warnings.append("no spine fits out of the start yard: nothing reserved")
            return 0
        if not [q for q in fp.slots if q.zone != "power"]:
            # a spine stub with no slot is land taken for nothing, and as "reserved" it was never planned again
            # (the zones test, seed 626262: 1600 tiles, a 1-cell spine, 0 slots, at the first electric build with
            # little land seen): nothing is reserved, so the next try (RETRY_MIN) plans on more land
            self.warnings.append("no slot fits yet (too little land seen): nothing reserved, tried again later")
            if log:
                log(f"[zones] no slot fits yet ({len(fp.corridors['spine'].cells)}-cell spine): nothing reserved, "
                    f"tried again in {RETRY_MIN:.0f} min")
            return 0
        keep = {cid: c for cid, c in fp.corridors.items() if c.kind in ("spine", "oil")}
        self.corridors = keep
        self.linear = True                       # planned by this code: linear growth, labs with every lane
        self.planned_upto = fp.__dict__.get("planned_upto")
        if fp.__dict__.get("slot_map") is not None:
            # every block's own slot (assign_slots) and the build order its blocks go up in (build_order.py)
            from .build_order import ORDER_VERSION
            self.slot_map = dict(fp.__dict__["slot_map"])
            self.order_v = ORDER_VERSION
            self.oil_stub = fp.__dict__.get("oil_stub")
        self.slots = [s for s in fp.slots if s.zone != "power"]
        self.anchor, self.heading = fp.anchor, fp.heading
        ytiles = rect_tiles(self.yard)
        corr = set().union(*(c.tiles for c in keep.values())) - ytiles
        slots = set().union(*(s.tiles for s in self.slots)) - ytiles if self.slots else set()
        corr |= head_apron(keep.get("spine")) - set(fp.scan.ore)      # (in the start yard too)
        self.block = corr | slots
        self.belt_ok = corr - slots
        self._refresh()
        self.warnings += list(fp.warnings)
        self._fp, self._seg = None, {}
        if log:
            log(f"[zones] reserved {len(self.block)} tiles: spine {len(keep['spine'].cells)} cells, "
                f"{len(self.slots)} slots ({', '.join(sorted({s.zone for s in self.slots}))}), "
                f"oil corridor {'yes' if 'oil' in keep else 'no'}; start yard {self.yard}")
        return len(self.block)

    def reserve(self, world, base, log=None) -> int:
        """plan() and apply() in one go (tests, and callers without a worker thread)."""
        if not ENABLED:
            return 0
        centre, yard, fp = self.plan(world, base, log=log)
        return self.apply(centre, yard, fp, log=log)

    # ------------------------------------------------------------ rooms kept for one builder's growth
    def reserve_room(self, key: str, tiles) -> int:
        """Keep tiles free for one builder only (a workshop floor's growth): no other building, belt or pole goes
        there (slot_only); the owner takes them back with release_room as it grows. Returns how many tiles."""
        tiles = set(tiles) - self.block
        if not tiles:
            return 0
        self.__dict__.setdefault("rooms", {}).setdefault(key, set()).update(tiles)
        self.block |= tiles
        self._refresh()
        return len(tiles)

    def _rooms(self) -> set:
        """Every tile kept as a room (planners on their own ground keep off them)."""
        return set().union(*(self.__dict__.get("rooms") or {}).values()) if self.__dict__.get("rooms") else set()

    def room_of(self, key: str) -> set:
        return set((self.__dict__.get("rooms") or {}).get(key, ()))

    def release_room(self, key: str, tiles=None) -> None:
        mine = (self.__dict__.get("rooms") or {}).get(key)
        if not mine:
            return
        give = set(mine) if tiles is None else set(tiles) & mine
        mine -= give
        self.release(give)

    def release(self, tiles) -> None:
        """Give tiles back (a slot the segment does not need after all)."""
        tiles = set(tiles)
        self.block -= tiles
        self.belt_ok -= tiles
        self._refresh()

    def _refresh(self) -> None:
        """slot_only: where not even a belt or pole may go (the slots, and an open segment's planned bus). mouths: the
        way into the bus head's spots, only for the belt each is for."""
        self.slot_only = (self.block - self.belt_ok) | (self.__dict__.get("bus_tiles") or set())
        spine = (self.__dict__.get("corridors") or {}).get("spine")
        self.mouths = head_mouths(spine) if self.block and getattr(spine, "path", None) else set()

    # ------------------------------------------------------------ the oil corridor, once crude is known
    def oil_snapshot(self, world, base) -> dict | None:
        """What reserve_oil plans on (copied on the crew's thread), or None when no crude is known yet."""
        crude = bool((getattr(world, "resources", None) or {}).get("crude-oil")) or any(p.get("name") == "crude-oil" for p in getattr(world, "patches", None) or [])
        if not crude or "spine" not in self.corridors:
            return None
        snap = self.snapshot(world, base)
        snap["yard"] = self.yard or snap["yard"]
        snap["oil_slots"] = oil_slot_count(kit_for(world))
        return snap

    def _ledger_now(self, snap: dict):
        """A ledger of today's ground with every corridor and slot of the floorplan claimed (plan_oil, plan_power)."""
        scan_p = planning_scan(snap["scan"], snap["blocked"] | rect_tiles(snap["yard"]) | self._head_keep() | self._rooms())
        led = _base_ledger(scan_p)
        for cid, c in self.corridors.items():
            claim = _claim("corridor", cid, c.kind)
            led._claims[cid], led._tiles[cid] = claim, set(c.tiles)
            for t in c.tiles:
                led._owner[t] = claim
        for s in self.slots:
            claim = _claim("slot", s.id, s.zone)
            led._claims[s.id], led._tiles[s.id] = claim, set(s.tiles)
            for t in s.tiles:
                led._owner[t] = claim
        return scan_p, led

    def plan_power(self, snap: dict, want: int = POWER_SLOTS):
        """Steam station slots on the shore nearest the spine, with a corridor to it (atlas floorplan.place_power)
        on today's ground: (corridors, slots) to add, both empty when no shore fits. Run 4f7178: stations went up
        at whatever water was nearest the base, two of them hand-fed all game, one whose coal belt failed 12
        times; the zones dropped Atlas's power slots."""
        from atlas.layout.floorplan import Floorplan, place_power
        scan_p, led = self._ledger_now(snap)
        fp = Floorplan(scan_p, led, self.anchor or (0, 0), self.heading or (1, 0), dict(self.corridors),
                       list(self.slots), demand={"power": int(want)})
        place_power(fp)
        corr = {cid: c for cid, c in fp.corridors.items() if c.kind == "power" and cid not in self.corridors}
        have = {s.id for s in self.slots}
        slots = [s for s in fp.slots if s.zone == "power" and s.id not in have]
        return corr, slots

    def apply_power(self, corr: dict, slots: list, log=None) -> int:
        if not slots:
            self.warnings.append("no power slot fits on a shore near the spine")
            return 0
        self.corridors.update(corr)
        self.slots += slots
        ctiles = set().union(*(c.tiles for c in corr.values())) if corr else set()
        stiles = set().union(*(s.tiles for s in slots))
        self.block |= ctiles | stiles
        self.belt_ok |= ctiles - stiles
        self._refresh()
        self._fp = None
        if log:
            log(f"[zones] {len(slots)} power slot(s) reserved on the shore ({', '.join(s.id for s in slots)})")
        return len(slots)

    def power_spot(self):
        """A free power slot for a steam station: (the slot, its centre), its land given back for the station
        (claimed), or None. The slot starts on the land tile next to the water (atlas _shore_rect)."""
        claimed = self.__dict__.get("claimed") or {}
        for s in self.slots:
            if s.zone != "power" or s.id in claimed:
                continue
            x0, y0, sw, sh = s.rect
            self.claim(s, "steam")
            return s, (x0 + sw / 2, y0 + sh / 2)
        return None

    def oil_linked(self) -> bool:
        """Does the oil block reach crude: an oil corridor run from a field (place_oil), or the oil stub with its
        crude line?"""
        c = self.corridors.get("oil")
        if c is None:
            return False
        return bool(c.serves) or "oil-line" in self.corridors

    def plan_line(self, snap: dict):
        """The crude line from the nearest crude field to the oil stub (OIL_STUB): an OIL_LINE_W corridor (a pipe,
        its poles, a spare row) on today's ground, around everything reserved and built (atlas floorplan.route, as
        the ore corridors are). ({"oil-line": corridor}, []) or ({}, []) when no field is reached yet."""
        from atlas.layout.floorplan import Corridor, crude_fields, route, _starts_around
        from atlas.layout.ledger import Claim, rect
        from atlas.world.scan import CRUDE
        scan_p, led = self._ledger_now(snap)
        stub = set().union(*(c.tiles for c in self.corridors.values() if c.kind == "oil"))
        if not stub:
            return {}, []
        sc = (sum(t[0] for t in stub) / len(stub), sum(t[1] for t in stub) / len(stub))
        fields = sorted(crude_fields(scan_p), key=lambda g: min(math.dist(w, sc) for w in g))
        for g in fields[:3]:
            tiles = set()
            for wx, wy in g:                       # a pumpjack is 3x3 round its well, plus a pipe ring
                tiles |= {t for t in rect(wx - 2, wy - 2, 5, 5) if led.free(t)}
            if not tiles or not led.try_claim(tiles, Claim("field", "field-crude-line", CRUDE)):
                continue
            for width in (OIL_LINE_W, OIL_LINE_W - 1):
                path = route(led, _starts_around(led, tiles, width), stub, width, limit=LINE_ROUTE_LIMIT)
                if path is None:
                    continue
                ctiles = set()
                for p, _ in path:
                    ctiles |= rect(p[0], p[1], width, width)
                c = Corridor("oil-line", "oil", width, path, ctiles, ["pipe:crude", "poles", "walk"], "oil",
                             "field-crude-line")
                self.oil_line_wells = [list(w) for w in g]
                return {"oil-line": c}, []
            led.release("field-crude-line")
        return {}, []

    def plan_oil(self, snap: dict):
        """The oil corridor from the nearest crude field to the spine (atlas floorplan.place_oil) on today's
        ground, around everything reserved and built: (corridors, slots) to add, both empty when none fits. With the
        oil stub reserved already (OIL_STUB), only its crude line (plan_line)."""
        if "oil" in self.corridors and not self.corridors["oil"].serves:
            return self.plan_line(snap)
        from atlas.layout.floorplan import Floorplan, place_oil
        scan_p = planning_scan(snap["scan"], snap["blocked"] | rect_tiles(snap["yard"]) | self._head_keep() | self._rooms())
        led = _base_ledger(scan_p)
        # wells' ground carved out of an open segment's spine (keep_wells_clear) is the field's, not the spine's
        carved = set(self.__dict__.get("well_carved") or ())
        for cid, c in self.corridors.items():
            claim = _claim("corridor", cid, c.kind)
            tiles = set(c.tiles) - carved
            led._claims[cid], led._tiles[cid] = claim, tiles
            for t in tiles:
                led._owner[t] = claim
        for s in self.slots:
            claim = _claim("slot", s.id, s.zone)
            tiles = set(s.tiles) - carved
            led._claims[s.id], led._tiles[s.id] = claim, tiles
            for t in tiles:
                led._owner[t] = claim
        fp = Floorplan(scan_p, led, self.anchor or (0, 0), self.heading or (1, 0), dict(self.corridors),
                       list(self.slots), demand={"oil": int(snap.get("oil_slots") or 1)})
        place_oil(fp)                    # fewer slots where fewer fit (atlas warns; oil_zone.design_oil says why)
        corr = {cid: c for cid, c in fp.corridors.items() if c.kind == "oil" and cid not in self.corridors}
        slots = [s for s in fp.slots if s.zone == "oil" and s not in self.slots]
        return corr, slots

    # ------------------------------------------------------------ more slots for a later era: the spine grows
    def room(self, era: int, kit) -> tuple[int, int]:
        """(spine make + reserve slots no factory claimed, what era `era` needs of them: its make blocks plus
        SPARE_SLOTS for copies)."""
        claimed = self.__dict__.get("claimed") or {}
        have = sum(1 for s in self.slots if s.zone in ("make", "reserve") and s.corridor == "spine"
                   and s.id not in claimed)
        need = slot_demand(era, kit)["make"] + SPARE_SLOTS
        return have, need

    def plan_more(self, snap: dict, make: int, reserve: int = SPARE_SLOTS):
        """The spine grown past its end (straight, turning where the land ahead is taken) and `make` + `reserve`
        new slots along the new part, around everything reserved and built: (the whole new spine, the new
        slots), or (None, []) when the spine cannot grow. The fewest cells that hold them all (corners and taken
        land hold fewer than SLOTS_PER_CELL), else the most slots EXTEND_CELLS hold."""
        from atlas.layout.floorplan import SLOTS_PER_CELL
        best = (None, [])
        k = math.ceil((make + reserve) / SLOTS_PER_CELL) + 1
        while True:
            got = self._grow_once(snap, make, reserve, min(k, EXTEND_CELLS))
            if got[0] is not None and len(got[1]) > len(best[1]):
                best = got
            if len(best[1]) >= make + reserve or k >= EXTEND_CELLS or got[0] is None:
                return best
            k += 2

    def _grow_once(self, snap: dict, make: int, reserve: int, want_cells: int):
        from atlas.layout.floorplan import MAX_SPINE, SELF_GAP, SPINE_W, Corridor, Floorplan, place_slots
        from atlas.layout.ledger import rect
        sp = self.corridors.get("spine")
        if sp is None or not sp.cells:
            return None, []
        # the wells' ground is taken out of the scan: atlas grows the spine with allow_ore=True and _base_ledger
        # claims no crude field, so without this a grown spine ran straight over known wells
        scan_p = planning_scan(snap["scan"], self._no_go(snap) | rect_tiles(snap["yard"]) | self._head_keep() | self._rooms())
        led = _base_ledger(scan_p)
        for cid, c in self.corridors.items():
            claim = _claim("corridor", cid, c.kind)
            led._claims[cid], led._tiles[cid] = claim, set(c.tiles)
            for t in c.tiles:
                led._owner[t] = claim
        for sl in self.slots:
            claim = _claim("slot", sl.id, sl.zone)
            led._claims[sl.id], led._tiles[sl.id] = claim, set(sl.tiles)
            for t in sl.tiles:
                led._owner[t] = claim
        cells, dirs = list(sp.cells), list(sp.cell_dirs)
        want_cells = min(want_cells, MAX_SPINE - len(cells))

        def cheb(a, b):
            return max(abs(a[0] - b[0]), abs(a[1] - b[1])) // SPINE_W

        def ok(c):
            return c not in cells and led.fits(rect(c[0], c[1], SPINE_W, SPINE_W), allow_ore=True) and \
                all(cheb(c, o) >= SELF_GAP for o in cells[:-(SELF_GAP + 1)])

        def ahead(c, d):
            return (c[0] + d[0] * SPINE_W, c[1] + d[1] * SPINE_W)

        def run(c, d, cap=6):
            n = 0
            while n < cap:
                c = ahead(c, d)
                if not ok(c):
                    break
                n += 1
            return n

        added, turns, d = 0, 0, dirs[-1]
        while added < want_cells:
            nxt = ahead(cells[-1], d)
            if ok(nxt):
                cells.append(nxt)
                dirs.append(d)
                added += 1
                continue
            if turns >= EXTEND_TURNS:
                break
            best = max(((run(cells[-1], nd), nd) for nd in ((d[1], -d[0]), (-d[1], d[0]))), key=lambda o: o[0])
            if best[0] == 0:
                break
            d, turns = best[1], turns + 1
            dirs[-1] = d                       # the corner cell faces the new way
        if not added:
            return None, []
        fp = Floorplan(scan_p, led, self.anchor or (0, 0), self.heading or (1, 0), dict(self.corridors),
                       list(self.slots), demand={"make": make, "reserve": reserve})
        # the built spine stays claimed as it is (its tiles are built on, so not open land); the new cells join
        # its claim, and the corridor record is laid out again over all the cells (as _claim_spine does)
        new_tiles: set = set()
        for c in cells[len(sp.cells):]:
            new_tiles |= rect(c[0], c[1], SPINE_W, SPINE_W)
        led.claim(new_tiles, led._claims["spine"])
        path = []
        for k, c in enumerate(cells):
            path.append((c, dirs[k]))
            if k + 1 < len(cells):
                nx = cells[k + 1]
                step = ((nx[0] - c[0]) // SPINE_W, (nx[1] - c[1]) // SPINE_W)
                path += [((c[0] + step[0] * i, c[1] + step[1] * i), step) for i in range(1, SPINE_W)]
        new = Corridor("spine", "spine", SPINE_W, path, set(sp.tiles) | new_tiles, lanes=list(sp.lanes),
                       cells=list(cells), cell_dirs=list(dirs))
        fp.corridors["spine"] = new
        slots = place_slots(fp, new, {"make": make, "reserve": reserve}, first=len(sp.path))
        return new, slots

    def apply_more(self, spine, slots: list, log=None) -> int:
        """Keep the grown spine and its new slots (tiles reserved like the first ones). Returns the new slots."""
        if spine is None or not slots:
            return 0
        old = set(self.corridors["spine"].tiles)
        self.corridors["spine"] = spine
        self.slots = list(self.slots) + list(slots)
        corr = set(spine.tiles) - old
        st = set().union(*(sl.tiles for sl in slots))
        self.block |= corr | st
        self.belt_ok |= corr - st
        self._refresh()
        self._fp = None
        self.__dict__.setdefault("extended", []).append({"cells": len(spine.cells), "slots": [sl.id for sl in slots]})
        if log:
            log(f"[zones] the spine grew to {len(spine.cells)} cells: {len(slots)} new slots "
                f"({', '.join(sl.id for sl in slots)})")
        return len(slots)

    def apply_oil(self, corr: dict, slots: list, log=None) -> int:
        if not corr:
            self.warnings.append("no crude line from a field to the oil stub fits yet" if "oil" in self.corridors
                                 else "no oil corridor fits yet")
            return 0
        self.corridors.update(corr)
        self.slots += slots
        ctiles = set().union(*(c.tiles for c in corr.values()))
        stiles = set().union(*(s.tiles for s in slots)) if slots else set()
        self.block |= ctiles | stiles
        self.belt_ok |= ctiles - stiles
        self._refresh()
        self._fp = None
        self.__dict__.pop("_oil", None)
        if log:
            if "oil-line" in corr:
                log(f"[zones] crude line reserved from the field at {self.__dict__.get('oil_line_wells', [[0, 0]])[0]} "
                    f"to the oil stub: {len(ctiles)} tiles")
            else:
                log(f"[zones] oil corridor reserved: {len(ctiles)} tiles, {len(slots)} oil slot(s)")
        return len(ctiles | stiles)

    def reserve_oil(self, world, base, log=None) -> int:
        snap = self.oil_snapshot(world, base)
        if snap is None:
            return 0
        return self.apply_oil(*self.plan_oil(snap), log=log)

    # ------------------------------------------------------------ crude wells found after the plan
    def _used_slots(self) -> tuple[set[str], set[Tile]]:
        """(slot ids an open segment's block uses, built or planned, copies included; the tiles of those segments'
        planned bus lines, poles left out: the poles run along every edge of the spine whatever it serves)."""
        slots: set[str] = set()
        lines: set[Tile] = set()
        for n in sorted(self.opened):
            seg = self.segment(n)
            slots |= {b.slot.id for b in seg.blocks if b.ok or self.is_built(b)}
            slots |= {r["slot"] for r in (self.opened[n].get("rework") or []) if not r.get("done")}
            if seg.bus is not None:
                lines |= {tuple(t) for e in seg.bus.entities if getattr(e, "kind", "") != "pole" for t in e.tiles}
        return slots, lines

    @staticmethod
    def _spine_upto(sp, k: int):
        """The spine's first k cells as a corridor of its own, laid out like atlas _claim_spine (each cell, then
        the tile-step squares to the next), the last cell facing the way the spine came in (no corner at an end).
        (the cut corridor, the tiles of the cells dropped)."""
        from atlas.layout.floorplan import Corridor
        W = sp.width
        cells, dirs = list(sp.cells[:k]), list(sp.cell_dirs[:k])
        if len(cells) >= 2:
            a, b = cells[-2], cells[-1]
            dirs[-1] = ((b[0] - a[0]) // W, (b[1] - a[1]) // W)
        path = []
        for i, c in enumerate(cells):
            path.append((c, dirs[i]))
            if i + 1 < len(cells):
                nx = cells[i + 1]
                step = ((nx[0] - c[0]) // W, (nx[1] - c[1]) // W)
                path += [((c[0] + step[0] * s, c[1] + step[1] * s), step) for s in range(1, W)]
        gone: set[Tile] = set()
        for c in sp.cells[k:]:
            gone |= rect_tiles((c[0], c[1], c[0] + W, c[1] + W))
        cut = Corridor(sp.id, sp.kind, W, path, set(sp.tiles) - gone, lanes=list(sp.lanes), joins=sp.joins,
                       serves=sp.serves, cells=cells, cell_dirs=dirs)
        return cut, gone

    def keep_wells_clear(self, wells, log=None) -> dict:
        """Give the known crude wells' ground (well_ground: a pumpjack and its pole) back from the floorplan.

        Run 20261130-150303: the floorplan was drawn before crude was seen, and all three wells, 205 tiles out,
        lay inside the spine; pumpjacks may stand on reserved land (they skip only covered wells), so the bus
        laid along the spine and the later eras' slots off it would have met them there.

        - A spine cell on a well's ground: the spine is cut short before the first such cell. That cell and every
          one after it go (tiles, path squares), and with them every spine slot the shorter spine no longer serves
          (fewer than MIN_PORT_COLS tappable edge tiles), their land released. Later growth (plan_more) goes round
          the wells (_no_go), and the oil corridor can now reach a field that is no longer inside the spine.
        - The dropped part is in use (a slot an open segment's block uses, built or planned, one of its bus lines,
          the oil corridor joining there) or the wells are in the head cell: nothing is cut, only the wells' ground
          is carved out of the reserved land (pumpjacks may go up there), and it is said in the warnings.
        - A slot (spine or power, not the oil corridor's own) on a well's ground that no open segment uses is
          dropped; one in use only has the wells' ground carved out of it.

        Returns the record kept in self.wells_clear (report_of, bus_state)."""
        from atlas.layout.floorplan import MIN_PORT_COLS, _port_cols
        wells = {(int(w[0]), int(w[1])) for w in wells}
        keep = well_ground(wells)
        # remembered for every later plan on this floorplan (_no_go), even one made on a snapshot without them
        self.wells_kept = set(self.__dict__.get("wells_kept") or set()) | wells
        rec = {"wells": sorted(wells), "how": "clear", "dropped_slots": [], "released_tiles": 0, "carved_tiles": 0}
        sp = self.corridors.get("spine")
        if not wells or sp is None or not sp.cells:
            self.wells_clear = rec
            return rec
        claimed = self.__dict__.get("claimed") or {}
        try:
            used, lines = self._used_slots()
        except Exception as exc:  # noqa: BLE001 - the open segment cannot be worked out here: cut nothing
            used, lines = None, set()
            why_used = f"the open segment could not be worked out ({type(exc).__name__})"
        W = sp.width
        hit = next((k for k, c in enumerate(sp.cells)
                    if any(c[0] <= x < c[0] + W and c[1] <= y < c[1] + W for x, y in keep)), None)
        drop: list = []
        carve = False
        why = ""
        released: set[Tile] = set()
        if hit is not None:
            new, gone = self._spine_upto(sp, hit)
            lost = [s for s in self.slots if s.corridor == "spine" and s.id not in claimed
                    and (not new.cells or _port_cols(new, s.rect, s.side) < MIN_PORT_COLS)]
            oil = [cid for cid, c in self.corridors.items() if c.kind == "oil" and c.joins == "spine"
                   and any((x + dx, y + dy) in gone for x, y in c.tiles for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
            if hit == 0:
                why = "the wells are in the spine's head cell"
            elif used is None:
                why = why_used
            elif {s.id for s in lost} & used:
                why = f"segment slots {', '.join(sorted({s.id for s in lost} & used))} are on the part past them"
            elif lines & gone:
                why = "an open segment's bus lines run past them"
            elif oil:
                why = f"the oil corridor joins the spine past them ({', '.join(oil)})"
            if why:
                carve = True
            else:
                before = len(sp.cells)
                self.corridors["spine"] = new
                drop += lost
                rec.update(how="cut", spine_cells=f"{before} -> {len(new.cells)}",
                           spine_tiles=f"{len(sp.tiles)} -> {len(new.tiles)}")
                self.bus_tiles = set(self.__dict__.get("bus_tiles") or set()) - gone     # its poles only
                released = set(gone)
        # slots still standing on a well's ground: unused ones go, used ones keep their slot (carved below)
        for s in self.slots:
            if s in drop or s.id in claimed or s.zone == "oil" or not (s.tiles & keep):
                continue
            if used is not None and s.id not in used:
                drop.append(s)
            else:
                carve = True
                why = why or f"slot {s.id} of an open segment is on them"
        for s in drop:
            released |= s.tiles
        gone_ids = {s.id for s in drop}
        if gone_ids:
            self.slots = [s for s in self.slots if s.id not in gone_ids]
        if released:
            # never give back land another corridor, slot or room still holds
            held = set().union(*(c.tiles for c in self.corridors.values())) | \
                set().union(*(s.tiles for s in self.slots)) | self._rooms()
            released -= held
            self.release(released)
        if carve:
            carved = keep & self.block
            self.release(carved)
            self.well_carved = set(self.__dict__.get("well_carved") or set()) | keep
            if rec["how"] != "cut":
                rec["how"] = "carved"
            rec["carved_tiles"] = len(carved)
            rec["why"] = why
            clash = len(lines & keep)                 # planned bus belts on a pumpjack's ground: said, not solved
            if clash:
                rec["bus_lines_on_wells"] = clash
            msg = (f"crude wells {', '.join(map(str, sorted(wells)))} lie in the floorplan ({why}): their ground "
                   f"({len(carved)} tiles) is carved out of the reserved land"
                   + (", the spine is not cut" if rec["how"] != "cut" else "")
                   + (f"; {clash} tiles of the planned bus lines are on it" if clash else ""))
            self.warnings.append(msg)
            if log:
                log(f"[zones] {msg}")
        rec["dropped_slots"] = sorted(gone_ids)
        rec["released_tiles"] = len(released)
        if rec["how"] == "cut" or gone_ids:           # the floorplan changed: segments are worked out on it again
            self._fp, self._seg = None, {}
            self.__dict__.pop("_grow_plans", None)
        if rec["how"] == "cut" and log:
            log(f"[zones] crude wells {', '.join(map(str, sorted(wells)))} in the spine: cut short "
                f"({rec['spine_cells']} cells), slots dropped: {', '.join(rec['dropped_slots']) or 'none'}; "
                f"{len(released)} tiles released")
        elif rec["how"] == "clear" and gone_ids and log:
            log(f"[zones] slots on crude wells' ground dropped: {', '.join(rec['dropped_slots'])}")
        prev = self.__dict__.get("wells_clear") or {}
        changed = rec["how"] != "clear" or bool(gone_ids)
        if not changed and prev.get("how") in ("cut", "carved"):
            rec = {**prev, "wells": sorted(wells)}    # nothing new to do: what was done for the earlier wells stands
        self.wells_clear = rec
        return {**rec, "changed": changed}

    def _head_keep(self) -> set[Tile]:
        """The head terminals' trunk ends and the land just outside them: the oil corridor keeps off."""
        out: set[Tile] = set()
        for seg in self._seg.values():          # (keys: n, kit, growth)
            if "spine" in self.corridors:
                for hp in seg.head_ports(self.corridors["spine"]):
                    out |= _dilate({tuple(hp["end"]), tuple(hp["approach"])}, 2)
        if not out and "spine" in self.corridors:       # no segment worked out yet: the head's first stretch
            from atlas.layout.bus import runs_of
            sp = self.corridors["spine"]
            r = runs_of(sp)[0]
            lo = r.span()[0]
            for pos in range(lo, lo + HEAD):
                for lat in (-3, -2, -1, sp.width, sp.width + 1, sp.width + 2):
                    out.add(r.tile(pos, lat))
        return out

    # ------------------------------------------------------------ the floorplan, rebuilt from the world
    def floorplan(self, world=None, scan=None):
        """An Atlas Floorplan holding the kept corridors and slots in a ledger (for the bus and the designs)."""
        if self._fp is not None:
            return self._fp
        from atlas.layout.floorplan import Floorplan
        from atlas.layout.ledger import Ledger
        if scan is None:
            scan = scan_from_world(world if world is not None else self.__dict__["_world"], self.centre)
        led = Ledger(scan)
        for cid, c in self.corridors.items():
            claim = _claim("corridor", cid, c.kind)
            led._claims[cid] = claim
            led._tiles[cid] = set(c.tiles)
            for t in c.tiles:
                led._owner[t] = claim
        for s in self.slots:
            claim = _claim("slot", s.id, s.zone)
            led._claims[s.id] = claim
            led._tiles[s.id] = set(s.tiles)
            for t in s.tiles:
                led._owner[t] = claim
        fp = Floorplan(scan, led, self.anchor or (0, 0), self.heading or (1, 0), dict(self.corridors), list(self.slots))
        self._fp = fp
        return fp

    # ------------------------------------------------------------ segments
    def is_open(self, n: int) -> bool:
        return ENABLED and n in self.opened

    def era_of(self, n: int) -> int:
        """The era plan n belongs to (a plan that only took on extra blocks keeps its era)."""
        return int(((self.__dict__.get("plans") or {}).get(n) or {}).get("era", n))

    def extras_of(self, n: int) -> dict:
        return dict(((self.__dict__.get("plans") or {}).get(n) or {}).get("extras") or {})

    @property
    def current(self) -> int | None:
        """The live segment: the latest opened (an earlier one is superseded, its blocks carried over or reworked)."""
        return max(self.opened) if self.opened else None

    def live(self) -> list[int]:
        return [self.current] if self.opened else []

    def ready(self, n: int, crew) -> tuple[bool, str]:
        """May segment n open? Segment 1: reservations made, underground belts unlocked, electric mining and a
        steam station built."""
        if not ENABLED:
            return False, "zones are off"
        if not self.reserved:
            return False, "nothing reserved yet"
        era = self.era_of(n)
        if era not in SEGMENTS:
            return False, f"segment {n} is not planned yet (hybrid-plan step 6)"
        if n > 1 and not self.is_open(n - 1):
            return False, f"segment {n - 1} first"
        if n > 1 and self.current != n - 1:
            return False, f"segment {self.current} is live"
        kn = getattr(crew, "kn", None)
        unlocked = set(getattr(kn, "unlocked", ()) or ())
        linear = n > 1 and keep_all(self, n)
        if linear:
            # linear: the era opens on its first own recipe (a block whose recipe is still locked just waits in
            # its slot: block_open); nothing built is torn down, so opening early costs nothing
            if not OPEN_RECIPES.get(era, set()) & unlocked:
                return False, f"needs one of {sorted(OPEN_RECIPES[era])} unlocked"
        elif not OPEN_RECIPES.get(era, set()) <= unlocked:
            return False, f"needs {sorted(OPEN_RECIPES[era] - unlocked)} unlocked"
        base = getattr(crew, "base", None)
        kinds = {s.kind for s in getattr(base, "sites", [])}
        if not kinds & {"electric_mine", "outpost"}:
            return False, "no electric mining yet"
        if "steam_power" not in kinds:
            return False, "no steam station yet"
        if n > 1:
            prev = self.segment(n - 1)
            left = [b.key for b in prev.blocks if b.ok and not b.growth and b.spec.kind == "make" and not self.is_built(b)]
            if left and not linear:      # linear: the last era's unbuilt blocks carry on into this plan, unbuilt
                return False, f"segment {n - 1}'s blocks first ({', '.join(left[:3])})"
            # its head inputs (plastic, sulfur, steel) need not be made yet: the era opens on its recipes, its
            # slots show and its blocks go in, and what nothing makes is queued (head_short, after_build). Run
            # 4f7178: blue was researched at minute 560, the sulfur workshop kept failing on a crowded oil floor,
            # and the era stayed shut without a word while blue parts went up round the start yard
            try:
                fp = self.floorplan()
                need = slot_demand(era, kit_for(self.__dict__.get("_world")))
                have = {z: sum(1 for s in fp.slots if s.zone == z and s.corridor == "spine") for z in ("make", "reserve")}
                if have["make"] + have["reserve"] < need["make"]:
                    return False, f"the floorplan has {have['make'] + have['reserve']} make slots, it needs {need['make']}"
            except Exception:  # noqa: BLE001 - no floorplan at hand: design_segment says why
                pass
        return True, ""

    def head_short(self, n: int, crew) -> list[str]:
        """The head inputs of plan n's era that nothing makes yet."""
        makes = getattr(crew, "makes", None)
        return [i for i in SEGMENT_INPUTS.get(self.era_of(n), ())
                if not ((makes(i) if makes is not None else False) or _spare(crew, i) > 0)]

    def segment(self, n: int, world=None, kit=None, scan=None) -> Segment:
        """Segment n laid out: every block copy in a slot (make blocks in make slots, labs in science slots, the
        reserve slots when a design does not fit its own), designed with the strip designer, ports on the spine;
        then the bus for these terminals only (head terminals for the plates the brain's lines bring in). Pure
        computation on a snapshot; cached until the next reserve()."""
        if kit is None:
            kit = (self.opened.get(n) or {}).get("kit") or kit_for(world or self.__dict__.get("_world"))
            # a kit stored before kit_for chose the cheapest belt tier (an older save) is cheapened too: eval
            # blue-3682a2 kept segment 2's fast-belt kit, and 58 builds failed placing fast undergrounds
            kit = cheap_belts(kit)
        growth = self.growth_on(n)
        key = (n, kit, growth)
        if key in self._seg:
            return self._seg[key]
        seg = design_segment(self, n, kit, self.floorplan(world, scan), growth=growth)
        seg = self._apply_grown(n, seg)
        seg.__dict__["grown_rev"] = self.__dict__.get("grown_rev", 0)
        self._seg[key] = seg
        return seg

    # ------------------------------------------------------------ blocks grown in place (slot_grow.py)
    def _apply_grown(self, n: int, seg: Segment) -> Segment:
        """Segment n with its blocks that grew in place as grown: their design with the added machines, their
        spec and port rates at the grown rate (so the bus head and the feeders see the larger demand). After the
        bus is laid out, so the bus is the one that stands: the ports did not move. A grown design that no longer
        extends its block's design (the block was designed again) is ignored. Copy on write: the segment and
        blocks passed in are left as they were (a caller may hold them), the grown ones are new objects."""
        grown = (self.opened.get(n) or {}).get("grown") or {}
        if not grown:
            return seg
        from . import slot_grow
        blocks, changed = [], False
        for b in seg.blocks:
            rec = grown.get(b.key)
            if rec is not None and b.ok and b.__dict__.get("grown_per_s") != rec.get("per_s"):
                try:
                    d = slot_grow.design_of(rec)
                except Exception:  # noqa: BLE001 - a record from older code: the block as planned
                    d = None
                if d is not None and slot_grow.extends(b.wd.design, d):
                    b, changed = _grown_block(b, d, float(rec["per_s"])), True
            blocks.append(b)
        if not changed:
            return seg
        import copy as _copy
        out = _copy.copy(seg)
        out.__dict__ = dict(seg.__dict__)
        out.blocks = blocks
        return out

    def record_growth(self, block: SegBlock, plan) -> None:
        """A block grew in place (its added machines stand): kept with the segment (pickled with the crew) and put
        into every computed plan of it at once."""
        from . import slot_grow
        st = self.opened.get(block.n)
        if st is None:
            return
        st.setdefault("grown", {})[block.key] = slot_grow.to_json(plan)
        self.grown_rev = self.__dict__.get("grown_rev", 0) + 1
        for key in list(self._seg):
            if key[0] == block.n:
                self._seg[key] = self._apply_grown(block.n, self._seg[key])
        self.__dict__.pop("_grow_plans", None)
        self.__dict__.get("grow_watch", {}).pop(block.key, None)      # flat out is judged again, new machines in

    def growth_on(self, n: int) -> bool:
        """Does segment n plan copies in its spare slots? An opened segment keeps what it opened with (a segment
        opened by older code has a laid bus without them: never re-planned); one not open yet follows GROWTH."""
        if n in self.opened:
            return bool(self.opened[n].get("growth", False))
        return GROWTH and n not in self.__dict__.get("no_growth", set())

    def open_segment(self, n: int, world=None, kit=None, minute: float = 0.0, log=None) -> Segment:
        seg = self.segment(n, world, kit)
        fresh = n not in self.opened
        if fresh and seg.__dict__.get("grown_rev") != self.__dict__.get("grown_rev", 0):
            # planned before a block grew: that block would count as changed and be rebuilt (map 757466790's circuits)
            for key in [k for k in self._seg if k[0] == n]:
                del self._seg[key]
            seg = self.segment(n, world, kit)
        lin = bool(self.__dict__.get("linear"))
        self.opened.setdefault(n, {"built": {}, "minute": minute, "kit": seg.kit,
                                   "growth": any(b.growth for b in seg.blocks), "keep_cover": True,
                                   "keep_all": lin, "final_labs": final_labs(self, n),
                                   "targets": dict(seg.__dict__.get("targets") or {})})
        if fresh and seg.bus is not None and "tags" in seg.bus.__dict__:
            # the bus as planned is kept: what is laid never depends on working the plan out again
            self.opened[n]["steady"] = True
            self.steady_bus = seg.bus
            self._fix_designs(seg.blocks + list(seg.__dict__.get("future") or []))
        if fresh:                                # plastic and sulfur from the oil corridor (oil_zone.py), for good
            oil = seg.__dict__.get("oil_terms") or seg.__dict__.get("future_oil") or []
            self.opened[n]["oil_terms"] = [(t.item, t.io, (int(t.tile[0]), int(t.tile[1]))) for t in oil]
            if oil:
                from .oil_zone import keep_terminals
                keep_terminals(self, oil)
        if fresh and n > 1 and (n - 1) in self.opened:
            self._carry_over(n - 1, n, seg, log)
        if seg.bus is not None:                  # the planned bus's land: no organic belt or pole crosses it now
            self.bus_tiles = set(self.__dict__.get("bus_tiles") or set()) | \
                {t for e in seg.bus.entities for t in e.tiles} | line_ends(seg.bus)
            self._refresh()
        if log:
            log(f"[zones] segment {n} open: {len(seg.blocks)} blocks "
                f"({', '.join(b.key for b in seg.blocks)}), {len(seg.problems)} problem(s)"
                + (f": {seg.problems[0]}" if seg.problems else ""))
        return seg

    def _carry_over(self, old: int, new: int, seg: Segment, log=None) -> None:
        """Segment `new` replaces `old`: a block whose design is the same in the same slot stays built; a built
        block whose design changed (or that the new plan drops) is listed for rework (rework_old: its site comes
        up, then the new block goes into the slot)."""
        prev = self.segment(old)
        st_old, st_new = self.opened[old], self.opened[new]
        built_old = st_old.get("built", {})
        by_key = {b.key: b for b in prev.blocks if b.ok}
        rework, kept = [], []
        for b in seg.blocks:
            p = by_key.get(b.key)
            if p is None or p.key not in built_old:
                continue
            if b.ok and _same_block(p, b):
                st_new.setdefault("built", {})[b.key] = built_old[p.key]
                kept.append(b.key)
            else:
                rework.append({"key": p.key, "slot": p.slot.id, "product": p.product, "labs": p.spec.kind == "labs"})
        planned = {b.key for b in seg.blocks if b.ok}
        for k in built_old:
            if k not in planned and k in by_key:
                rework.append({"key": k, "slot": by_key[k].slot.id, "product": by_key[k].product,
                               "labs": by_key[k].spec.kind == "labs", "dropped": True})
        st_new["from"] = old
        st_new["rework"] = rework
        st_old["superseded"] = True
        if log:
            log(f"[zones] segment {new} takes over from segment {old}: kept {', '.join(kept) or 'nothing'}; "
                f"reworked {', '.join(r['key'] for r in rework) or 'nothing'}")

    def slot_block(self, item: str, world=None, kit=None) -> SegBlock | None:
        """The live segment's first block of this item not built yet, with a good design (None: none, so the
        factory goes free-form). A block still to be reworked (its old site stands in the slot) waits."""
        if not ENABLED:
            return None
        for n in self.live():
            pending = {r["slot"] for r in (self.opened[n].get("rework") or []) if not r.get("done")}
            seg = self.segment(n, world, kit)
            built = self.opened[n].get("built", {})
            for b in seg.blocks:
                if b.product == item and b.key not in built and b.ok and b.slot.id not in pending:
                    return b
        return None

    def mark_built(self, block: SegBlock, where=None) -> None:
        st = self.opened.get(block.n)
        if st is not None:
            st.setdefault("built", {})[block.key] = tuple(where) if where else True
            if block.wd is not None:                 # the block memory: its design as it stands, with its plan
                try:
                    from atlas.design.memory import to_json
                    st.setdefault("designs", {})[block.key] = {"slot": block.slot.id, "per_s": float(block.spec.per_s),
                                                               "design": to_json(block.wd.design)}
                except Exception:  # noqa: BLE001 - a design that does not serialise: worked out again when asked
                    pass

    def saved_design(self, key: str):
        """(slot, atlas Design, rate it was built for) of a built block whose design was kept (mark_built), the
        latest plan's first; None when none is kept or its slot is gone."""
        for n in sorted(self.opened, reverse=True):
            st = self.opened[n]
            rec = (st.get("designs") or {}).get(key)
            if rec is None or key not in (st.get("built") or {}):
                continue
            slot = self.slot_of(rec.get("slot"))
            if slot is None:
                return None
            try:
                from atlas.design.memory import from_json
                return slot, from_json(rec["design"]), rec.get("per_s")
            except Exception:  # noqa: BLE001
                return None
        return None

    def fixed_design(self, key: str):
        """(slot, atlas Design, rate) of a planned block, built or not: its ports are on the bus, so it is built as it
        was planned (its rate then grows in place). None: not planned yet, or its slot is gone."""
        rec = (self.__dict__.get("fixed") or {}).get(key)
        slot = self.slot_of(rec["slot"]) if rec else None
        if slot is None:
            return None
        from atlas.design.memory import from_json
        return slot, from_json(rec["design"]), rec["per_s"]

    def _fix_designs(self, blocks) -> None:
        from atlas.design.memory import to_json
        fixed = self.__dict__.setdefault("fixed", {})
        for b in blocks:
            if b.ok and b.key not in fixed:
                fixed[b.key] = {"slot": b.slot.id, "per_s": float(b.spec.per_s), "design": to_json(b.wd.design),
                                "copy": b.growth or b.n > 1 and not b.spec.id.startswith("extra-")
                                and b.product not in GROWTH_SKIP and not b.key.endswith("#0")}

    def block_by_key(self, key: str) -> SegBlock | None:
        for n in self.live():
            for b in self.segment(n).blocks:
                if b.key == key:
                    return b
        return None

    def active_blocks(self, n: int, extra=()) -> list[SegBlock]:
        """The segment's blocks that are built, plus `extra` (the one being built now): the bus serves these."""
        built = (self.opened.get(n) or {}).get("built", {})
        keys = set(built) | {b.key for b in extra}
        return [b for b in self.segment(n).blocks if b.key in keys and b.ok]

    def made_by(self, n: int, item: str) -> SegBlock | None:
        """The segment block that makes this item (None: the head brings it in, or nothing does)."""
        return next((b for b in self.segment(n).blocks if b.ok and b.product == item), None)

    def unmark_built(self, key: str) -> bool:
        """A slot block's site was taken up: its slot is free for it again (slot_block offers it to the next build
        of its item). Run 20261130-150303: the overseer replaced broken gear block 23 "in its own make-1 slot", the
        block still counted as built, and the new gear factory went up free-form 100 tiles away."""
        hit = False
        for st in self.opened.values():
            if key in (st.get("built") or {}):
                st["built"].pop(key, None)
                hit = True
            (st.get("designs") or {}).pop(key, None)
        return hit

    def prune_built(self, w, base) -> list[str]:
        """Blocks counted as built whose site is gone and whose slot stands empty (nothing of ours on its tiles):
        freed for the next build of their item (a removal before unmark_built existed left them marked)."""
        have = {(s.params or {}).get("segment_block") for s in getattr(base, "sites", [])}
        freed = []
        for n in self.live():
            built = (self.opened.get(n) or {}).get("built") or {}
            for b in self.segment(n).blocks:
                if b.key not in built or b.key in have:
                    continue
                tiles = set(getattr(b.slot, "tiles", ()) or ())
                if tiles and any(s.kind != "poles" for s in slot_blockers(w, base, tiles)):
                    continue                     # something stands there: the deciders' call, not a rebuild
                # (a removed block's kept poles may stand on it: the slot build works round or takes them)
                built.pop(b.key, None)
                freed.append(b.key)
        return freed

    def unbuilt_long(self, now: float, least: float) -> list[str]:
        """The live segments' own make blocks (copies aside) that have stood unbuilt for `least` game minutes or more
        (a block being reworked waits): the floorplan wants them, so they are queued again (Crew._rebuild_slot_
        blocks). Each is named again only after another `least` minutes."""
        if self.__dict__.get("order_v"):
            return []                            # the build order puts every block up in turn (order_check)
        seen = self.__dict__.setdefault("unbuilt_since", {})
        out, live = [], set()
        for n in self.live():
            built = (self.opened.get(n) or {}).get("built") or {}
            pending = {r["slot"] for r in (self.opened[n].get("rework") or []) if not r.get("done")}
            for b in self.segment(n).blocks:
                if b.growth or not b.ok or b.spec.kind != "make" or b.key in built or b.slot.id in pending:
                    continue
                if not self.block_open(b):
                    continue                     # its recipe is still locked: it waits in its slot
                live.add(b.key)
                since = seen.setdefault(b.key, now)
                if now - since >= least:
                    out.append(b.key)
                    seen[b.key] = now
        for k in [k for k in seen if k not in live]:
            seen.pop(k, None)
        return out

    def block_open(self, block: SegBlock, crew=None) -> bool:
        """May this block be built now: every recipe of its stages unlocked? (A linear era opens on its first
        recipe; its other blocks wait in their slots.) True when nothing says what is unlocked."""
        kn = getattr(crew, "kn", None) if crew is not None else None
        if kn is None:
            kn = getattr(self.__dict__.get("_world"), "kn", None)
        unlocked = getattr(kn, "unlocked", None)
        if not unlocked:
            return True
        recipes = {getattr(st, "recipe", None) for st in (getattr(block.spec, "stages", None) or [])} - {None}
        return recipes <= set(unlocked)

    def is_built(self, block: SegBlock) -> bool:
        return block.key in (self.opened.get(block.n) or {}).get("built", {})

    def labs_block(self, built: bool | None = False) -> SegBlock | None:
        """An open segment's labs block (the science slot): unbuilt (built=False), built (True) or either (None).
        None when no open segment has one with a good design."""
        if not ENABLED:
            return None
        for n in self.live():
            pending = {r["slot"] for r in (self.opened[n].get("rework") or []) if not r.get("done")}
            for b in self.segment(n).blocks:
                if b.spec.kind == "labs" and b.ok and not b.growth and b.slot.id not in pending and \
                        (built is None or self.is_built(b) == built):
                    return b
        return None

    def planned_items(self) -> set[str]:
        """Every item a floorplan era (or an extra block of the live plan) makes in a slot (their factories wait
        for the slot, organic until then)."""
        out: set[str] = set(self.extras_of(self.current)) if self.opened else set()
        for n in SEGMENTS:
            try:
                out |= {s.product for s in segment_specs(n, kit_for(self.__dict__.get("_world")))}
            except Exception:  # noqa: BLE001 - an era that does not plan here: nothing of it counted
                continue
        return out

    def general_slots(self, item: str | None = None) -> list:
        """Reserve slots on the spine that no block of the live segment (copies included) uses and no factory has
        claimed: where a factory no era plans goes. Nearest the spine's start first. None before segment 1 opens
        (no bus yet: a slot out on the spine is only long belts away from the start yard), and none for an item an
        era plans (it waits for its own slot)."""
        if not ENABLED or not self.reserved or not self.opened:
            return []
        if item is not None and item in self.planned_items():
            return []
        claimed = self.__dict__.get("claimed") or {}
        # a slot planned for another block (its taps are on the bus) is not general
        used = {r["slot"] for k, r in (self.__dict__.get("fixed") or {}).items() if k != f"extra-{item}#0"}
        for n in self.live():
            used |= {b.slot.id for b in self.segment(n).blocks if b.ok}
        return sorted((s for s in self.slots if s.zone == "reserve" and s.corridor == "spine" and s.id not in used
                       and s.id not in claimed), key=lambda s: s.order)

    def claim(self, slot, item: str, site_id=None) -> None:
        """A free-form factory takes a general slot: its land is given back for buildings (the factory stands on
        it) and no segment plans a block there any more."""
        self.__dict__.setdefault("claimed", {})[slot.id] = {"item": item, "site": site_id}
        self.release(slot.tiles)
        self._seg = {k: v for k, v in self._seg.items() if k[0] in self.opened}   # later eras plan around it

    def onto_bus(self, n: int, block: SegBlock | None = None) -> set[str]:
        """Products a slot factory of segment n puts on the bus instead of into an output chest: what the make
        blocks take (Segment.consumed), and once the segment's labs stand, the packs they take. Before the labs
        are built the packs go into chests, where the stations elsewhere get them by belt; the planned bus has
        their lines all along (Atlas designs the labs block's pack terminals with the rest). With `block`: the
        packs only if a planned line starts at that block's output (Segment.feeds_line)."""
        seg = self.segment(n)
        out = set(seg.consumed())
        for b in seg.blocks:
            if b.spec.kind == "labs" and b.ok and self.is_built(b):
                packs = {p["item"] for p in b.ports if p["io"] == "in"} & seg.items()
                if block is not None and not seg.feeds_line(block):
                    packs = set()
                out |= packs
        return out

    def summary(self) -> dict:
        return {"reserved_tiles": len(self.block), "yard": self.yard,
                "spine_cells": len(self.corridors["spine"].cells) if "spine" in self.corridors else 0,
                "slots": {z: sum(1 for s in self.slots if s.zone == z) for z in sorted({s.zone for s in self.slots})},
                "oil_corridor": "oil" in self.corridors, "segments_open": sorted(self.opened),
                **({"planned_upto_era": self.__dict__.get("planned_upto"),
                    "spare_slots_free": len(free_spares(self)),
                    "slots_more": 'more reserve slots: {"do": "expand_slots", "count": n} grows the spine'}
                   if self.__dict__.get("linear") else {}),
                **({"wells_kept_clear": self.wells_note()} if self.__dict__.get("wells_clear") else {}),
                "warnings": self.warnings[-3:]}

    def wells_note(self) -> dict:
        """The crude wells the floorplan leaves alone, for the deciders: which, how (the spine cut short before
        them, their ground carved out of an open segment's land, or never in the plan) and what went."""
        rec = dict(self.__dict__.get("wells_clear") or {})
        if not rec:
            return {}
        out = {"wells": [list(w) for w in rec.get("wells", [])], "how": rec.get("how"),
               "keep": f"the land {WELL_KEEP} tiles round each well is not reserved: pumpjacks go there, and no new "
                       "spine cell or slot does"}
        for k in ("spine_cells", "dropped_slots", "carved_tiles", "why", "bus_lines_on_wells"):
            if rec.get(k):
                out[k] = rec[k]
        return out


def report_of(crew) -> dict | None:
    """The floorplan for the deciders' reports: what is reserved, the bus sites and the slot factories (None: no
    floorplan in this run)."""
    z = getattr(crew, "zones", None)
    if z is None or not getattr(z, "reserved", False):
        return None
    try:
        out = z.summary()
        out["bus_sites"] = [s.id for s in crew.base.sites if s.kind == "bus"]
        out["slot_factories"] = {s.id: f"{s.params.get('item')} in {s.params['slot']}" for s in crew.base.sites
                                 if (s.params or {}).get("slot")}
    except Exception:  # noqa: BLE001 - a report never fails on the floorplan
        return None
    try:
        out["slot_growth"] = slot_growth(crew, z)
    except Exception as exc:  # noqa: BLE001
        out["slot_growth"] = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    try:
        out["segments"] = bus_state(crew, z)
    except Exception as exc:  # noqa: BLE001
        out["segments"] = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    try:
        from .build_order import for_report
        order = for_report(z, crew)
        if order:
            out["build_order"] = order
    except Exception as exc:  # noqa: BLE001
        out["build_order"] = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    return out


def bus_state(crew, z) -> dict:
    """Each open segment as the deciders need to see it to fix it themselves: every block (built, planned, a copy)
    with its slot and rate, and every item on the bus with what fills it (head trunks, built blocks) and what takes
    from it, so a line with takers and nothing filling it shows as "empty". Run 20261130-103306: the overseer saw
    the green science factory in its slot "fed" and spent an hour on relinks; it never saw that the gear block
    filling the bus's gear line was only planned, and an order for it would have gone straight into its slot.
    Each head port also says what fills it (fed_by, head_chain): its belts, the columns they come from and the
    outposts whose trunks feed those, so the chain ore patch -> trunk -> column -> head is seen whole. Once crude is
    known, wells_kept_clear says which wells the floorplan left to pumpjacks and how (Zones.keep_wells_clear)."""
    sites = {(s.params or {}).get("segment_block"): s for s in crew.base.sites if (s.params or {}).get("segment_block")}
    out = {}
    for n in z.live():
        seg = z.segment(n)
        blocks, makes, takes = [], {}, {}
        for b in seg.blocks:
            if not b.ok:
                continue
            built = z.is_built(b)
            site = sites.get(b.key)
            blocks.append({"block": b.key, "item": b.product, "slot": b.slot.id,
                           "state": "built" if built else ("copy, planned" if b.growth else "planned"),
                           "per_minute": round(float(b.spec.per_s) * 60, 1),
                           **({"site": site.id} if site is not None else {})})
            if not built:
                continue
            for p in b.ports or []:
                book = makes if p.get("io") == "out" else takes
                book.setdefault(p["item"], []).append(b.key)
        heads = {}
        bus = bus_site(crew, n)
        for pt in ((bus.params.get("ports") or []) if bus is not None else []):
            if pt.get("bus_head"):
                heads[pt["item"]] = {"fed": bool(pt.get("fed")), "wants_per_min": round(head_want(pt), 1),
                                     "gets_per_min": round(head_got(crew, pt), 1)}
                try:                                  # which outposts and columns fill it: patch -> trunk -> column
                    chain = head_chain(crew, pt)
                except Exception as exc:  # noqa: BLE001 - a report line is never worth a crash
                    chain = [{"error": f"{type(exc).__name__}: {str(exc)[:80]}"}]
                if chain:
                    heads[pt["item"]]["fed_by"] = chain
        lines = {}
        for item in sorted(set(makes) | set(takes) | set(heads)):
            src = makes.get(item, [])
            head = heads.get(item)
            filled = bool(src) or bool(head and head["fed"])
            lines[item] = {"filled_by": src + (["head trunk"] if head and head["fed"] else []),
                           "taken_by": takes.get(item, []),
                           **({"head": head} if head else {}),
                           **({"empty": True} if takes.get(item) and not filled else {})}
        empty = [i for i, ln in lines.items() if ln.get("empty")]
        out[str(n)] = {"blocks": blocks, "bus_lines": lines, "laid": sorted(laid_items(crew, n)),
                       **({"wells_kept_clear": z.wells_note()} if z.__dict__.get("wells_clear") else {}),
                       **({"empty_lines": empty,
                           "fix": "an empty line's maker block is built by ordering {\"do\": \"build\", \"module\": "
                                  "\"factory\", \"item\": <item>} (it goes into the block's slot); a head item "
                                  "by a trunk into the bus site"} if empty else {})}
    return out


def slot_growth(crew, z) -> dict:
    """For the deciders: each built slot factory's room to grow in place ({"do": "grow", "site": id}), as
    "<now>/min -> <after one grow>/min (+machines)", or "slot full" (then "upgrade" or a second factory)."""
    out = {}
    for s in crew.base.sites:
        blk = z.block_by_key((s.params or {}).get("segment_block")) if (s.params or {}).get("segment_block") else None
        if blk is None or blk.spec.kind != "make" or not z.is_built(blk):
            continue
        plan = in_place_plan(z, blk)
        if plan is None:
            out[s.id] = f"{blk.product}: slot full at {blk.spec.per_s * 60:.1f}/min"
        else:
            more = ", ".join(f"+{k} {r}" for r, k in sorted(plan.machines.items()))
            out[s.id] = f"{blk.product}: {blk.spec.per_s * 60:.1f} -> {plan.per_s * 60:.1f}/min ({more})"
    return out


def _claim(kind: str, cid: str, role: str):
    from atlas.layout.ledger import Claim
    return Claim(kind, cid, role)


def head_apron(spine) -> set:
    """The land beside the bus head that stays free for the trunks' belts. Run 20261203-200516: the head's own iron
    column went up against the spine, on the copper port's way in, and red science never got copper."""
    if spine is None:
        return set()
    from atlas.layout.bus import runs_of
    r = runs_of(spine)[0]
    lo, W = r.span()[0], spine.width
    return {r.tile(p, lat) for p in range(lo, lo + HEAD) for d in range(1, HEAD_APRON + 1) for lat in (-d, W - 1 + d)}


def head_spots(spine, out: int = 0) -> list[tuple]:
    """Where head terminals may stand (tiles on the spine's edge, or `out` tiles outside it): the left edge first,
    HEAD_GAP apart, then the right edge. Era 3 brings in seven or more items and the head holds five a side."""
    from atlas.layout.bus import TAIL, runs_of
    r = runs_of(spine)[0]
    per_side = max(1, (HEAD - HEAD_ROOM - TAIL - 6) // HEAD_GAP + 1)
    return [r.tile(r.span()[0] + TAIL + 2 + HEAD_GAP * j, lat) for lat in (-out, spine.width - 1 + out)
            for j in range(per_side)]


def head_mouths(spine) -> set:
    """The last two tiles of a belt into each of the head's spots: kept free for the plates (and the oil block's coal)
    of later eras too. Map 315719412: a copper trunk was laid over the coal port's tile half an hour before the oil
    block needed it, and no coal ever got in."""
    return set(head_spots(spine, 1) + head_spots(spine, 2))


# ==================================================================== designing a segment
def _head_terminals(fp, items: list[str], rates: dict[str, float], at: dict | None = None) -> list:
    """Source terminals at the spine's head, left edge first, HEAD_GAP apart: where trunks bring plates in. An item in
    `at` keeps that tile (its line stands)."""
    from atlas.layout.bus import Terminal, locate, runs_of
    sp = fp.corridors["spine"]
    runs = runs_of(sp)
    out = []
    at = {i: (int(t[0]), int(t[1])) for i, t in (at or {}).items()}
    free = [t for t in head_spots(sp) if t not in at.values()]
    for item in items:
        tile = at.get(item) or (free.pop(0) if free else None)
        if tile is not None:                     # more than both edges hold: design_segment reports it
            t = Terminal(item, "src", tile, rates.get(item, 0.0), owner=f"head:{item}")
            # placed here, not only by the bus planner: a stored bus is not planned again (eval steady-bus-3: both
            # plates' head ports at one tile far down the spine after a reload, and no plate ever reached the bus)
            t.run, t.pos, t.side = locate(runs, tile, sp.width) or (t.run, t.pos, t.side)
            out.append(t)
    return out


def _same_block(a: SegBlock, b: SegBlock) -> bool:
    """The same design in the same slot (a block carried over from one segment to the next stays built)."""
    if a.slot.id != b.slot.id or a.wd is None or b.wd is None:
        return False
    if abs(float(a.spec.per_s) - float(b.spec.per_s)) > 0.01 * max(float(a.spec.per_s), 1e-9):
        return False

    def ents(blk):
        return sorted((e["name"], tuple(sorted(tuple(t) for t in e["tiles"])), e["dir"], e.get("recipe"))
                      for e in blk.wd.entities())
    return ents(a) == ents(b)


def _spare(crew, item: str) -> float:
    try:
        return float(crew.spare_rate(item) or 0.0)
    except Exception:  # noqa: BLE001 - a stub crew
        return 0.0


class _Designer:
    """Atlas's design memory for place(), with labs fed more packs than the strip designer takes (five: yellow's
    era on) designed by design.silo's intake layout (atlas plan.blocks.design_spec), as Atlas's own sim does."""

    def __init__(self, mem, cols=None):
        self.mem, self.cols = mem, cols              # cols: the only columns a port may stand in (clear_cols)

    def design(self, spec, kit, w=26, d=34, ports_ok=None):
        if self.cols is not None and ports_ok is not None:
            ports_ok = set(ports_ok) & self.cols(w, d)
        if getattr(spec, "kind", "") == "labs" and len(getattr(spec, "bus_in", {}) or {}) > 4:
            from atlas.plan.blocks import design_spec
            return design_spec(spec, kit, w, d, ports_ok)
        return self.mem.design(spec, kit, w, d, ports_ok)


def design_rate(des, product: str) -> float:
    """What a design's machines make of this, a second (0: none of them makes it). A block planned for an early era's
    rate was built as it was planned but booked at the live era's, so it never grew: stream 1204's red circuits made
    20/min, booked at 46.8, when purple's factories came to share them and blue science fell from 10 to 3/min."""
    from atlas.plan.data import game
    gd, total = game(), 0.0
    for e in des.entities:
        if e.recipe and e.kind == "machine":
            r = gd.recipe(e.recipe)
            total += gd.speed(e.name) / r.energy * r.makes(product)
    return total


def without_copies(z: Zones, bus, specs):
    """The standing bus without the taps of planned copies nobody built (and this plan does not want): a new era's
    lines and ports may have their room. On the stream's map all 38 lanes were spoken for, some of them by these."""
    import copy
    n, own = {}, set()
    for s in specs:
        own.add(f"{s.id}#{n.get(s.id, 0)}")
        n[s.id] = n.get(s.id, 0) + 1
    built = {k for st in z.opened.values() for k in (st.get("built") or {})}
    drop = {f"{k}@{r['slot']}" for k, r in (z.__dict__.get("fixed") or {}).items()
            if r.get("copy") and k not in own and k not in built}
    bus = copy.copy(bus)
    lines = {k: [t for t in ln.terms if t.owner not in drop] for k, ln in bus.lines.items()}
    while True:                                        # a line nobody draws on goes, and so does its transfer
        idle = {k for k, ts in lines.items() if not any(t.io in ("sink", "xfer-out") for t in ts)}
        if not idle:
            break
        lines = {k: [t for t in ts if t.io != "xfer-out" or t.peer not in idle] for k, ts in lines.items()
                 if k not in idle}
    from dataclasses import replace
    from .steady_bus import _tkey
    bus.lines = {k: replace(bus.lines[k], terms=ts) for k, ts in lines.items()}
    live = {k: {_tkey(t) if t.io != "xfer-out" else ("xfer", t.peer) for t in ts} for k, ts in lines.items()}
    bus.__dict__["tags"] = {t: tag for t, tag in bus.__dict__["tags"].items()
                            if tag[0] != "branch" or tag[2] in live.get(tag[1], ())}
    return bus


def clear_cols(fp, slot, bus, gap: int):
    """For _Designer: the columns of this slot whose branch would cross a standing bus `gap` tiles or more from every
    branch laid there. A new era's factories were drawn as if the bus were empty, and their belts ran into the
    transfers standing on it (yellow science, eval purple-6: 25 clashes)."""
    from atlas.design.model import Design, WorldDesign
    from atlas.layout.bus import locate, runs_of
    W, runs = fp.corridors["spine"].width, runs_of(fp.corridors["spine"])
    busy = {(r.k, -1 if lat < W // 2 else 1, pos) for t, tag in bus.__dict__["tags"].items() if tag[0] == "branch"
            for r in runs for pos, lat in [r.pos_lat(t)] if 0 <= lat < W and r.span()[0] <= pos <= r.span()[1]}

    def cols(w, d):
        probe = WorldDesign(Design("probe", w, d), slot.rect, slot.side)
        at = {x: locate(runs, probe.tile((x, -1)), W) for x in range(w)}
        return {x for x, g in at.items() if g and all((g[0], g[2], g[1] + j) not in busy for j in range(1 - gap, gap))}
    return cols


def design_segment(z: Zones, n: int, kit, fp, growth: bool = False, skip: frozenset = frozenset(),
                   fresh_bus: bool = False) -> Segment:
    """Plan n laid out (_design_segment); the block designs it made are kept in the block memory."""
    try:
        return _design_segment(z, n, kit, fp, growth=growth, skip=skip, fresh_bus=fresh_bus)
    finally:
        _save_memory()


def _design_segment(z: Zones, n: int, kit, fp, growth: bool = False, skip: frozenset = frozenset(),
                    fresh_bus: bool = False) -> Segment:
    from atlas.layout.bus import Terminal, design_bus
    from atlas.sim.base import world_check, _reach
    from atlas.sim.blocks import place
    from atlas.design.model import E
    seg = Segment(n, dict(SEGMENTS.get(n, {})), kit)
    if "spine" not in fp.corridors:
        seg.problems.append("no spine reserved")
        return seg
    specs = segment_specs(n, kit, z)
    mem = _memory()
    smap = dict(z.__dict__.get("slot_map") or {})        # every block's own slot (assign_slots), new worlds
    by_zone = {zone: sorted((s for s in fp.slots if s.zone == zone and s.corridor == "spine"), key=lambda s: s.order)
               for zone in ("make", "science", "reserve")}
    spare = list(by_zone["reserve"])
    used: set[str] = set((z.__dict__.get("claimed") or {}).keys())     # general slots a free-form factory took
    counts: dict[str, int] = {}
    prev = None
    if n > 1:                              # a later era: every block of the last one keeps its slot
        try:
            prev = z.segment(n - 1)
        except Exception:  # noqa: BLE001 - no earlier segment to build on: laid out on its own
            prev = None
    built_prev = ((z.opened.get(n - 1) or {}).get("built") or {}) if prev is not None else {}
    # every block of the last era keeps its slot, and so does a copy that was built (it stands there: an extra
    # block planned onto it would find its slot taken and go free-form)
    keep = {b.key: b.slot for b in (prev.blocks if prev is not None else [])
            if b.ok and (b.key in built_prev or not (b.growth or b.spec.id.startswith("extra-")))}
    # the slots the last era's copies hold, planned or built: never an extra block's (a mall block's). Run
    # 20261130-150303, minute ~222: a transport-belt extra was planned into reserve-1, where the gear copy
    # make-iron-gear-wheel#1 stood built; the plan reworked it and the circuit copy, and the bus was laid again
    copy_slots = {b.slot.id for b in (prev.blocks if prev is not None else []) if b.ok and b.growth}
    avoid = set(((z.__dict__.get("plans") or {}).get(n) or {}).get("avoid") or ())
    # a built block of the last era whose design still covers this era's rate keeps that design (it stays built,
    # nothing torn down): run 4f7178 reworked red and green science, both 15/min in either era, only because the
    # kit had moved on to faster machines. A segment opened before this rule keeps the plan it opened with
    cover = KEEP_COVER and (z.opened.get(n) or {}).get("keep_cover", n not in z.opened)
    linear = keep_all(z, n)
    # a world whose bus was laid the old way keeps the old way: a steady bus rarely grows from one (15 of 22 maps: no)
    laid = prev.bus if prev is not None else None
    steady = STEADY and (z.opened.get(n) or {}).get("steady", n not in z.opened and (
        laid is None or "tags" in laid.__dict__))
    old_bus = (z.__dict__.get("steady_bus") or laid) if steady else None
    if old_bus is not None and not growth and n not in z.opened:
        old_bus = without_copies(z, old_bus, specs)
    targets: dict[str, float] = {}
    prev_by_key = {b.key: b for b in (prev.blocks if prev is not None else []) if b.ok and not b.growth}
    prev_copies = {b.key: b for b in (prev.blocks if prev is not None else []) if b.ok and b.growth}
    plan = [(s, False) for s in specs]
    fixed = (z.__dict__.get("fixed") or {}) if steady and linear else None
    if growth and fixed is not None:       # the copies were planned with the world's bus (_later_eras)
        own, ids = {}, {}
        for s in specs:
            own[f"{s.id}#{ids.get(s.id, 0)}"] = s
            ids[s.id] = ids.get(s.id, 0) + 1
        for key in fixed:
            sid = key.rsplit("#", 1)[0]
            if key not in own and sid in ids and sid not in skip and fixed[key].get("copy"):
                plan.append((next(s for s in specs if s.id == sid), key))
    elif growth:                           # copies for the spare slots the era's own blocks leave free
        plan += [(s, True) for s in growth_specs([s for s in specs if s.id not in skip],
                                                 min(SPARE_SLOTS, len([sl for sl in spare if sl.id not in used])))]
    # a built block of the last era that this plan has no key for stays as it stands, its slot taken before any new
    # block picks one: a copy (this plan has no room or no wish for copies; run 20261130-150303 reworked the gear and
    # circuit copies when a transport-belt extra joined) or, linear, an own block of a spec the new kit plans fewer
    # copies of (eval base-late, late-f315: the built make-advanced-circuit#1 left the yellow plan, utility science
    # was planned into its slot onto its copper tap, and the era stayed shut on a mixed lane)
    cnt: dict[str, int] = {}
    keys = set()
    for spec, grow in plan:
        keys.add(grow if isinstance(grow, str) else f"{spec.id}#{cnt.get(spec.id, 0)}")
        cnt[spec.id] = cnt.get(spec.id, 0) + 1
    for b in (prev.blocks if prev is not None else []):
        if b.ok and (b.growth or linear) and b.key in built_prev and b.key not in keys and b.slot.id not in used:
            seg.blocks.append(SegBlock(b.key, b.spec, b.slot, b.wd, n=n, growth=b.growth))
            used.add(b.slot.id)
    for spec, grow in plan:
        copy = counts.get(spec.id, 0)
        counts[spec.id] = copy + 1
        key = grow if isinstance(grow, str) else f"{spec.id}#{copy}"
        grow = bool(grow)
        extra = spec.id.startswith("extra-")       # extras use the spare slots: the make slots are the eras'
        own = [s for s in by_zone.get(spec.zone, []) if s.id not in used] if not (grow or extra) else []
        kept_slot = keep.get(key)
        held = {sl.id for k2, sl in keep.items() if k2 != key}        # slots the last era's blocks keep
        old = prev_by_key.get(key)
        if linear and not grow and old is not None and key in built_prev and old.spec.kind == "labs" == spec.kind \
                and not set(spec.bus_in) <= set(old.spec.bus_in) and old.slot.id not in used:
            # past FINAL_ERA the labs take a pack they have no lane for (yellow: five packs): the built labs stand
            # and the foreman carries the new pack to them (_labs). A second labs block with every pack has no design,
            # and kept the whole yellow era shut (eval purple-6, minute 527 on)
            seg.blocks.append(SegBlock(key, old.spec, old.slot, old.wd, n=n))
            used.add(old.slot.id)
            continue
        if linear and not grow and old is not None and key in built_prev and old.product == spec.product \
                and old.spec.kind == spec.kind and old.slot.id not in used \
                and (spec.kind != "labs" or set(spec.bus_in) <= set(old.spec.bus_in)):
            # linear: a built block stands as it is (its design, slot and ports); what the new era wants more of
            # is its target, reached by growing (grow_check: in place, its copy, faster machines). Labs only if
            # they already have every pack lane this plan feeds them (an old world's labs do not: reworked)
            seg.blocks.append(SegBlock(key, old.spec, old.slot, old.wd, n=n))
            used.add(old.slot.id)
            if float(spec.per_s) > 1.02 * float(old.spec.per_s):
                targets[key] = float(spec.per_s)
            continue
        if cover and not grow and old is not None and key in built_prev and old.product == spec.product                 and old.spec.kind == spec.kind and set(spec.bus_in) <= set(old.spec.bus_in)                 and float(old.spec.per_s) >= KEEP_COVER * float(spec.per_s) and old.slot.id not in used:
            seg.blocks.append(SegBlock(key, old.spec, old.slot, old.wd, n=n))
            used.add(old.slot.id)
            continue
        old_copy = prev_copies.get(key) if grow else None
        if old_copy is not None and key in built_prev and old_copy.slot.id not in used:
            # a copy that was built stands as it is, its design, slot and ports (run 20261201-132334: segment 2
            # reworked the gear and circuit copies built minutes before, only because they were copies)
            seg.blocks.append(SegBlock(key, old_copy.spec, old_copy.slot, old_copy.wd, n=n, growth=True))
            used.add(old_copy.slot.id)
            continue
        built_here = key in ((z.opened.get(n) or {}).get("built") or {}) or key in built_prev
        saved = z.saved_design(key) if (not grow or built_here) else None
        if saved is None and steady:
            saved = z.fixed_design(key)
        if saved is not None and saved[0].id not in used and (linear or built_here or abs(
                float(saved[2] or 0) - float(spec.per_s)) <= 0.02 * float(spec.per_s)):
            # the block stands: its own design, as it was built, in its slot (the block memory). A plan worked out
            # again after a restart, or a later era's plan, holds exactly what stands there (a copy too)
            slot, des = saved[0], saved[1]
            rate = float(saved[2] or 0.0) if linear else 0.0
            if rate and spec.kind == "make":
                rate = min(rate, design_rate(des, spec.product) or rate)
            if rate and float(spec.per_s) > 1.02 * rate:
                targets[key] = float(spec.per_s)        # built for less: it grows toward this plan's rate
                spec = spec.at(float(spec.per_s) / rate)
            seg.blocks.append(SegBlock(key, spec, slot, des.to_world(slot.rect, slot.side), n=n, growth=grow))
            used.add(slot.id)
            continue
        mapped = z.slot_of(smap[key]) if key in smap and not (grow or extra) else None
        if kept_slot is not None and kept_slot.id not in used:
            tries = [kept_slot]
        elif mapped is not None and mapped.id not in used and mapped.id not in held:
            # its own slot, chosen and checked when the floorplan was drawn (spares only if the kit changed it)
            tries = [mapped] + [sl for sl in spare if sl.id not in used and sl.id not in held
                                and sl.id not in set(smap.values())]
        else:
            others = {sid for k2, sid in smap.items() if k2 != key}
            own = [sl for sl in own if sl.id not in others] or own
            # linear: never a slot a block of the last era keeps (it stands there, or will); a free reserve slot
            own = [sl for sl in own if sl.id not in held] or ([] if linear else own)
            free = [sl for sl in spare if sl.id not in used and sl.id not in held]
            if extra:                      # never a copy's slot; nor one add_extra found clashing (it grew the spine)
                free = [sl for sl in free if sl.id not in copy_slots and sl.id not in avoid]
            if steady and (grow or extra):           # nor a later era's
                kept = {r["slot"] for k2, r in (z.__dict__.get("fixed") or {}).items() if k2 != key}
                free = [sl for sl in free if sl.id not in others and sl.id not in kept]
            tries = own[:1] + free
        best = None
        over = old_bus if z.__dict__.get("steady_bus") is not None else None     # ports clear of a standing bus's branches
        for slot, gap in [(sl, g) for g in ((3, 2, 0) if over is not None else (0,)) for sl in tries]:
            wd, errs = place(fp, spec, slot, _Designer(mem, clear_cols(fp, slot, over, gap) if gap else None), kit)
            if wd is not None and not errs:
                best = SegBlock(key, spec, slot, wd, n=n, growth=grow)
                break
            if best is None:
                best = SegBlock(key, spec, slot, None, problems=errs or [f"{key}: no design in {slot.id}"], n=n,
                                growth=grow)
        if (grow or extra) and (best is None or not best.ok):
            continue                       # a copy or an unbuilt extra that fits nowhere is simply not planned
        if best is None:
            seg.problems.append(f"no slot for {key}")
            continue
        if best.ok:
            used.add(best.slot.id)
        else:
            seg.problems += best.problems
        seg.blocks.append(best)
    if targets:
        seg.__dict__["targets"] = targets
    heads = {t.item: t.tile for ln in (old_bus.lines.values() if old_bus is not None else ()) for t in ln.terms
             if t.io == "src" and t.owner.startswith("head:")}
    terms, sourced = _terminals(z, n, kit, fp, seg, heads)
    oil_terms = seg.__dict__.get("oil_terms") or []
    if not any(t.io == "sink" for t in terms):
        return seg
    patched = prev is not None and prev.bus is not None and not fresh_bus
    if steady:
        return _steady_segment(z, n, kit, fp, seg, terms, sourced, old_bus, growth, skip)
    if patched:
        # the last era's bus stands: re-planned around it, its untouched lines kept on their lanes
        from atlas.layout.bus import relay
        bus = relay(fp, prev.bus, terms, kit)[0]
    else:
        bus = design_bus(fp, terms, kit)
    if growth and GROWTH_PRUNE:
        # design_bus keeps one line per spine half: a copy may take an item's line from its original, or feed no
        # line at all (6 of 22 maps: the circuit copy sourced the line, the original nothing). A copy is kept only
        # when it and its original both feed the bus; otherwise it is left out and the bus laid out again
        srcs = {t.owner for ln in bus.lines.values() for t in ln.terms if t.io == "src"}
        bad = set()
        for b in seg.blocks:
            if not (b.ok and b.growth):
                continue
            orig = [o for o in seg.blocks if o.ok and not o.growth and o.spec.id == b.spec.id]
            if f"{b.key}@{b.slot.id}" not in srcs or any(f"{o.key}@{o.slot.id}" not in srcs for o in orig):
                bad.add(b.spec.id)
        if bad:
            return design_segment(z, n, kit, fp, growth=True, skip=frozenset(skip) | bad, fresh_bus=fresh_bus)
    seg.bus = bus
    seg.problems += bus.problems
    for b in seg.blocks:
        owner = f"{b.key}@{b.slot.id}"
        for ln in bus.lines.values():
            for t in ln.terms:
                if t.owner == owner and t.io == "sink":
                    split = bus.runs[t.run].tile(t.pos - 1, ln.lat) if ln.lat >= 0 else None
                    b.taps.append({"item": t.item, "line": ln.key, "lat": ln.lat, "tile": t.tile,
                                   "splitter": split})
    # the whole segment as one world: no clashes, every lane one item, every input port gets exactly its item
    ents, ports = [], []
    for b in seg.blocks:
        if not b.ok:
            continue
        for e in b.wd.entities():
            ts = e["tiles"]
            xs, ys = [t[0] for t in ts], [t[1] for t in ts]
            ents.append(E(e["name"], min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1, e["dir"],
                          e["kind"], e["recipe"], _reach(e["name"])))
        ports += [(f"{b.key}@{b.slot.id}", b.wd.tile((p.x, 0)), next(iter(p.items)))
                  for p in b.wd.design.ports if p.io == "in" and next(iter(p.items)) in sourced]
    seeds = dict(bus.seeds)
    for t in seg.head:                     # the trunks hand their plates onto the head terminals' edge tiles
        seeds[t.tile] = {"left": t.item, "right": t.item}
    for t in oil_terms:                    # ... and the oil block its plastic and sulfur onto its terminals'
        if t.io == "src":
            seeds[t.tile] = {"left": t.item, "right": t.item}
    seg.problems += world_check(ents + bus.entities, ports, seeds, kit)
    if seg.problems and patched:
        # the lanes kept from the last era clash with the new lines (map 3505858087): the whole bus planned again
        return design_segment(z, n, kit, fp, growth=growth, skip=skip, fresh_bus=True)
    return seg


def _terminals(z: Zones, n: int, kit, fp, seg: Segment, heads: dict | None = None) -> tuple[list, set]:
    """Plan n's ports on the spine as bus terminals: the head's plates (seg.head; an item in `heads` keeps its tile),
    the oil corridor's, and every block's (b.ports). Also the items the bus has (others: no line yet)."""
    from atlas.layout.bus import Terminal
    made = {b.product for b in seg.blocks if b.ok}
    need: dict[str, float] = {}
    for b in seg.blocks:
        for item, rate in b.spec.bus_in.items():
            if item not in made and item not in SCIENCE_PACKS:   # a pack no block makes yet: a later era's lane
                need[item] = need.get(item, 0.0) + rate
    sourced = made | set(need)
    # the oil block (oil_zone.py): plastic and sulfur come onto the bus at the oil corridor's terminals, not by
    # trunk into the head; the coal its plastic takes leaves the bus there (so the head brings coal in)
    oil_terms = _oil_terms(z, n, kit, fp, need, [tile for b in seg.blocks if b.ok for _, tile in b.wd.port_tiles()])
    if oil_terms:
        for t in oil_terms:
            if t.io == "src":
                need.pop(t.item, None)
            else:
                need[t.item] = need.get(t.item, 0.0) + t.rate
        seg.__dict__["oil_terms"] = oil_terms
        seg.__dict__["oil_demand"] = {t.item: t.rate for t in oil_terms if t.io == "sink"}
    order = [i for i in ("iron-plate", "copper-plate", "steel-plate", "stone-brick", "coal", "stone") if i in need]
    order += sorted(i for i in need if i not in order)
    seg.head = _head_terminals(fp, order, need, heads)
    if len(seg.head) < len(order):
        seg.problems.append(f"the spine head holds {len(seg.head)} head lines, this plan needs {len(order)} "
                            f"({', '.join(sorted(set(order) - {t.item for t in seg.head}))} left out)")
    terms = list(seg.head) + list(oil_terms)   # the same objects: design_bus locates them (run, pos, side)
    # a planned copy's packs are no source of the labs' lines: Atlas keeps one line per spine half and drops one
    # with no labs on its side, so a copy on the labs' side took the line and the original block (the one that is
    # built) had none (the fixture map: green's line ran from its copy in reserve-0, nothing from make-3)
    lab_packs = {i for b in seg.blocks if b.ok and b.spec.kind == "labs" for i in b.spec.bus_in}
    for b in seg.blocks:
        if not b.ok:
            continue
        b.ports = []
        for p, tile in b.wd.port_tiles():
            for item in p.items:
                b.ports.append({"io": p.io, "item": item, "tile": tile, "x": p.x, "rate": p.rate.get(item, 0.0)})
                if b.growth and p.io == "out" and item in lab_packs:
                    continue
                if p.io == "in" and item not in sourced:
                    continue                     # the labs' lane for a later era's pack: no line until it is made
                terms.append(Terminal(item, "src" if p.io == "out" else "sink", tile, p.rate.get(item, 0.0),
                                      owner=f"{b.key}@{b.slot.id}"))
    return terms, sourced


def _later_eras(z: Zones, n: int, kit, fp, seg: Segment) -> list[Segment]:
    """What the eras after plan n's will add, up to the last one the floorplan holds: one Segment per era with every
    block so far, the new ones in the slots kept for them (slot_map); then the copies of the busiest blocks, in spare
    slots. For planning the bus once."""
    from atlas.sim.blocks import place
    mem, smap = _memory(), dict(z.__dict__.get("slot_map") or {})
    blocks, used = list(seg.blocks), {b.slot.id for b in seg.blocks if b.ok}
    out = []
    for era in range(z.era_of(n) + 1, int(z.__dict__.get("planned_upto") or 0) + 1):
        counts: dict[str, int] = {}
        for spec in segment_specs(era, kit):
            key = f"{spec.id}#{counts.get(spec.id, 0)}"
            counts[spec.id] = counts.get(spec.id, 0) + 1
            slot = z.slot_of(smap.get(key, ""))
            if spec.kind == "labs" or any(b.key == key for b in blocks) or slot is None or slot.id in used:
                continue
            wd, errs = place(fp, spec, slot, _Designer(mem), kit)
            if wd is not None and not errs:
                blocks.append(SegBlock(key, spec, slot, wd, n=n + 1))
                used.add(slot.id)
        out.append(Segment(n, {}, kit, blocks=list(blocks)))
    if GROWTH:
        taken = used | set(smap.values()) | set(z.__dict__.get("claimed") or {})
        spare = [s for s in sorted(z.slots, key=lambda s: s.order) if s.zone == "reserve" and s.corridor == "spine"
                 and s.id not in taken]
        specs = [b.spec for b in blocks]
        for spec in growth_specs(specs, min(SPARE_SLOTS, len(spare))):
            key = f"{spec.id}#{sum(1 for b in blocks if b.spec.id == spec.id)}"
            for slot in spare:
                wd, errs = place(fp, spec, slot, _Designer(mem), kit)
                if wd is not None and not errs:
                    blocks.append(SegBlock(key, spec, slot, wd, n=n + 1, growth=True))
                    spare.remove(slot)
                    break
        for item in MALL_PLAN[:max(0, len(spare) - SPARE_SLOTS)]:
            spec = extra_spec(item, MALL_PER_MIN, kit)
            for slot in spare if spec is not None else ():
                wd, errs = place(fp, spec, slot, _Designer(mem), kit)
                if wd is not None and not errs:
                    blocks.append(SegBlock(f"{spec.id}#0", spec, slot, wd, n=n + 1))
                    spare.remove(slot)
                    break
        out.append(Segment(n, {}, kit, blocks=list(blocks)))
    return out


def _steady_segment(z: Zones, n: int, kit, fp, seg: Segment, terms, sourced, old_bus, growth, skip) -> Segment:
    """Plan n's bus without moving what is laid (steady_bus): an opened plan's is the stored one; a new plan's is the
    last bus with this plan's new ports on it; a new world's first bus has the ports of every era the floorplan holds
    (fewer eras when that does not check out), so the later eras only add to it."""
    from . import steady_bus
    if n in z.opened and z.__dict__.get("steady_bus") is not None:
        seg.bus = z.steady_bus
        srcs = {t.owner for ln in seg.bus.lines.values() for t in ln.terms if t.io == "src"}
        seg.blocks = [b for b in seg.blocks if not b.growth or f"{b.key}@{b.slot.id}" in srcs]     # (no line: no copy)
        _take_taps(seg)
        return seg
    later: list[Segment] = []
    if z.__dict__.get("steady_bus") is None and keep_all(z, n):
        later = _later_eras(z, n, kit, fp, seg)
    copies = {f"{b.key}@{b.slot.id}" for b in seg.blocks if b.growth}      # last: nothing may rely on one
    stages, heads = [[t for t in terms if t.owner not in copies]], {t.item: t.tile for t in seg.head}
    for s in later:
        stages.append(_terminals(z, n, kit, fp, s, heads)[0])
        heads.update({t.item: t.tile for t in s.head})
    spares = [t for t in terms if t.owner in copies]
    best = None
    for k in range(len(later), -1, -1):
        bus = steady_bus.grow(fp, stages[:k + 1] + [spares], kit, old_bus)
        blocks = later[k - 1].blocks if k else seg.blocks
        src = sourced | {b.product for b in blocks if b.ok} | {t.item for s in stages[:k + 1] for t in s if t.io == "src"}
        seeds = dict(bus.seeds)
        for t in [t for s in stages[:k + 1] for t in s if t.io == "src" and t.owner.split(":")[0] in
                  ("head", "corridor")]:
            seeds[t.tile] = {"left": t.item, "right": t.item}
        errs = list(bus.problems) + _world_errors(blocks, bus, src, seeds, kit)
        if best is None or not errs:
            best = (bus, errs, later[:k])
        if not errs:
            break
    seg.bus, errs, done = best
    if copies and GROWTH_PRUNE:                  # a copy is kept only when it and its original both feed the bus
        srcs = {t.owner for ln in seg.bus.lines.values() for t in ln.terms if t.io == "src"}
        bad = {b.spec.id for b in seg.blocks if b.ok and b.growth and (
            f"{b.key}@{b.slot.id}" not in srcs or any(f"{o.key}@{o.slot.id}" not in srcs for o in seg.blocks
                                                      if o.ok and not o.growth and o.spec.id == b.spec.id))}
        if bad:
            return design_segment(z, n, kit, fp, growth=True, skip=frozenset(skip) | bad)
    seg.problems += errs
    if done:
        own, ids = {b.key for b in seg.blocks}, {b.spec.id for b in seg.blocks}
        seg.__dict__["future"] = more = [b for b in done[-1].blocks if b.key not in own]
        if growth:                               # the planned copies of this plan's blocks, built when one falls short
            srcs = {t.owner for ln in seg.bus.lines.values() for t in ln.terms if t.io == "src"}
            seg.blocks += [SegBlock(b.key, b.spec, b.slot, b.wd, ports=list(b.ports), n=n, growth=True) for b in more
                           if b.spec.id in ids and b.product not in GROWTH_SKIP and f"{b.key}@{b.slot.id}" in srcs]
        seg.__dict__["future_oil"] = done[-1].__dict__.get("oil_terms") or []
    _take_taps(seg)
    return seg


def _take_taps(seg: Segment) -> None:
    """Each block's taps on the bus, for the items the bus has in this plan (the labs' later packs: not yet)."""
    bus = seg.bus
    has = {b.product for b in seg.blocks if b.ok and not b.growth} | {t.item for t in seg.head}
    has |= {t.item for t in seg.__dict__.get("oil_terms") or ()}
    for b in seg.blocks:
        owner = f"{b.key}@{b.slot.id}"
        b.taps = [{"item": t.item, "line": ln.key, "lat": ln.lat, "tile": t.tile,
                   "splitter": bus.runs[t.run].tile(t.pos - 1, ln.lat) if ln.lat >= 0 else None}
                  for ln in bus.lines.values() for t in ln.terms if t.owner == owner and t.io == "sink" and t.item in has]


def _world_errors(blocks, bus, sourced: set, seeds: dict, kit) -> list[str]:
    """The blocks and the bus as one world: no clashes, every lane one item, every input port gets exactly its item."""
    from atlas.design.model import E
    from atlas.sim.base import _reach, world_check
    ents, ports = [], []
    for b in blocks:
        if not b.ok:
            continue
        for e in b.wd.entities():
            xs, ys = [t[0] for t in e["tiles"]], [t[1] for t in e["tiles"]]
            ents.append(E(e["name"], min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1, e["dir"],
                          e["kind"], e["recipe"], _reach(e["name"])))
        ports += [(f"{b.key}@{b.slot.id}", b.wd.tile((p.x, 0)), next(iter(p.items)))
                  for p in b.wd.design.ports if p.io == "in" and next(iter(p.items)) in sourced]
    return world_check(ents + bus.entities, ports, seeds, kit)


def _oil_terms(z: Zones, n: int, kit, fp, need: dict, ports) -> list:
    """The oil corridor's terminals plan n's bus takes (atlas Terminals with rates), or [] (plastic and sulfur come
    into the head by trunk, as before). An opened plan keeps what it opened with (an older one: none); a new plan
    keeps the last plan's choice when that one took them, or the head when the head's plastic, sulfur or coal line
    is laid already; otherwise it takes them when the oil corridor has its slots and the oil block's design is
    clean."""
    from . import oil_zone
    from atlas.layout.bus import Terminal
    want = [i for i in oil_zone.OIL_ITEMS if i in need]
    if not want or "spine" not in fp.corridors:
        return []
    st = (z.opened or {}).get(n)
    prev = (z.opened or {}).get(n - 1)
    if st is not None:
        raw = st.get("oil_terms") or []
    elif prev is not None and prev.get("oil_terms"):
        raw = prev["oil_terms"]
    else:
        laid = set(z.__dict__.get("laid_lines") or ()) & {"plastic-bar", "sulfur", "coal"}
        if laid or not oil_zone.has_room(z) or not oil_zone.corridor_ids(fp):
            return []
        terms = oil_zone.terminals(z, fp, ports)
        # an oil stub reserved with the floorplan takes the bus terminals at once: its blocks were checked in its
        # slots before the land was taken (assign_slots), and its crude line comes once crude is known
        stub = bool(z.__dict__.get("oil_stub"))
        if not terms or (not stub and oil_zone.design_oil(z, kit, terms=terms) is None):
            return []
        raw = [(t.item, t.io, tuple(t.tile)) for t in terms]
    if not raw:
        return []
    try:
        coal = oil_zone.coal_need(oil_zone.oil_specs(kit))
    except Exception:  # noqa: BLE001
        coal = 0.0
    out = []
    for item, io, tile in raw:
        if io == "src" and item in want:
            out.append(Terminal(item, "src", (int(tile[0]), int(tile[1])), float(need[item]), owner="corridor:oil"))
        elif io == "sink" and item == "coal" and "plastic-bar" in want and coal > 0:
            out.append(Terminal(item, "sink", (int(tile[0]), int(tile[1])), coal, owner="corridor:oil"))
    return out


# ==================================================================== a slot block as what Factory.build places
@dataclass
class SlotBuild:
    """An Atlas block design in its slot, ready for Factory.build: steps in walking order, an output chest on the
    spine edge for a product no other slot takes off the bus, and the brain's input ports (fed by bus taps)."""
    item: str
    per_minute: float
    block: SegBlock
    steps: list = field(default_factory=list)        # atlas build.compile.Step
    stub: list = field(default_factory=list)         # Steps: per out port, an inserter and a chest on the spine edge
    chests: list = field(default_factory=list)       # (x, y) centre of each output chest
    ports: list = field(default_factory=list)        # brain feed ports: {"item", "end", "approach", "feed": True...}
    poles: list = field(default_factory=list)        # tiles
    focus: tuple = (0.0, 0.0)
    placer: str = "atlas-strip"
    notes: list = field(default_factory=list)
    bus_out: list = field(default_factory=list)      # products that go onto the bus (no output chest)

    def all_steps(self) -> list:
        return list(self.steps) + list(self.stub)

    def kit(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in self.all_steps():
            out[s.name] = out.get(s.name, 0) + 1
        return out

    def recipes(self) -> set[str]:
        return {s.recipe for s in self.steps if s.recipe}

    def tiles(self) -> set[Tile]:
        return {tuple(t) for s in self.all_steps() for t in s.tiles}


def slot_build(block: SegBlock, onto_bus=frozenset()) -> SlotBuild:
    """Convert a placed Atlas block into a SlotBuild: compile its entities to API steps (inserters face their
    pickup side, undergrounds carry their belt type) and turn each in port into a brain feed port on the spine
    edge tile (a bus tap's branch ends there). An out port whose item is in `onto_bus` (another make block of the
    segment takes it off the bus: Segment.consumed) runs straight into the bus's injection belt; any other gets an
    inserter and an output chest on the spine edge, where links and the courier take the product as from any
    factory."""
    from atlas.build.compile import from_world, step_of, walking_order
    wd = block.wd
    steps = walking_order(from_world(wd, "make"))
    sb = SlotBuild(block.product, round(block.spec.per_s * 60, 2), block, steps)
    x0, y0, w, h = wd.rect
    sb.focus = (x0 + w / 2, y0 + h / 2)
    sb.poles = [tuple(s.tiles[0]) for s in steps if s.kind == "pole"]
    tapped = {t["item"] for t in block.taps}
    for p in wd.design.ports:
        item = next(iter(p.items))
        rate = round(sum(p.rate.values()) * 60, 2)
        if p.io == "in" and tapped and item not in tapped and item in SCIENCE_PACKS:
            continue                             # a later era's pack lane: no line yet, so no port to feed
        if p.io == "out" and item in onto_bus:
            sb.bus_out.append(item)
        elif p.io == "out":
            ins_t, chest_t = wd.tile((p.x, -1)), wd.tile((p.x, -2))
            sb.stub.append(step_of("inserter", "inserter", [ins_t], wd.direction("north"), group="make"))
            sb.stub.append(step_of("iron-chest", "chest", [chest_t], "north", group="make"))
            sb.chests.append((chest_t[0] + 0.5, chest_t[1] + 0.5))
        else:
            end, appr = wd.tile((p.x, -1)), wd.tile((p.x, -2))
            sb.ports.append({"item": item, "end": list(end), "approach": list(appr), "chest": None, "inserter": None,
                             "face": wd.direction("south"), "feed": True, "per_minute": rate, "fed": None,
                             "slot": block.slot.id})
    sb.notes.append(f"segment block {block.key} in {block.slot.id} (Atlas strip design)")
    return sb


# ==================================================================== the labs slot
# Run 20261127-101219 (and every zones run before it): segment 1 designed labs#0 in its science slot, with the
# packs' bus lines planned from the science slots to it, but only factory goals ever went into slots. Every lab
# went up wherever there was clear ground (a hand-fed row by the spawn, then stations whose long pack belts were
# walled in or polluted), and the planned pack lines were never laid. Now a research_station goal builds the labs
# block in its slot; the pack lines go down with it and the science slots switch from output chests to the bus.
LABS_ASK_GAP_MIN = 30.0    # a labs, science or retire goal the zones proposed is proposed again after this long
RETIRE_AFTER_MIN = 10.0    # the slot's labs work this long, every pack port fed, before the other labs go


def labs_slot_design(w) -> SlotBuild | None:
    """The open segment's unbuilt labs block as a SlotBuild, or None (zones off, no such block, or its ground
    taken since: then the research station goes up free-form as before)."""
    z = getattr(w, "zones", None)
    if not ENABLED or z is None or not z.reserved:
        return None
    try:
        block = z.labs_block()
        if block is None:
            return None
        d = slot_build(block, z.onto_bus(block.n))
    except Exception as exc:  # noqa: BLE001 - the zones are an aid: any trouble and the labs go free-form
        w.log(f"[zones] no labs slot build ({type(exc).__name__}: {str(exc)[:120]}): free-form")
        return None
    taken = {t for t in d.tiles() if w.blocked(t) and t not in w.movable}
    if taken:
        # never free-form: the slot is cleared (ResearchStation.build raises SlotBlocked, the crew takes up what it
        # safely can and builds again; the deciders see the rest). Run 20261130-103306: "labs slot science-0 lost 6
        # tiles: free-form instead", eight times, and the labs stood outside the zone
        w.labs_blocked = (block.slot.id, taken)
        return None
    w.labs_blocked = None
    return d


def planned_labs_slot(base) -> str | None:
    """The slot an open segment plans its labs in, built or not, reworked or not (None: no floorplan labs)."""
    z = getattr(base, "zones", None)
    if z is None:
        try:
            from .modules import MODULES
            z = MODULES["factory"].zones           # attach() sets it for the live crew
        except Exception:  # noqa: BLE001
            z = None
    if z is None:
        return None
    try:
        if not ENABLED or not z.reserved or not z.opened:
            return None
        for n in z.live():
            for b in z.segment(n).blocks:
                if b.spec.kind == "labs" and b.ok and not b.growth:
                    return b.slot.id
    except Exception:  # noqa: BLE001 - no plan at hand: no refusal
        return None
    return None


def slot_blockers(w, base, tiles) -> list:
    """The sites standing on a slot's tiles (what took them), for clearing it instead of building elsewhere."""
    tiles = set(tiles)
    out = []
    for s in getattr(base, "sites", []):
        for name, x, y, d in s.entities:
            try:
                fp = set(w.footprint(name, x, y, d))
            except Exception:  # noqa: BLE001
                fp = {(math.floor(x), math.floor(y))}
            if fp & tiles:
                out.append(s)
                break
    return out


def labs_slot_site(base):
    """The labs a segment's science slot holds (None: not built)."""
    if not hasattr(base, "of"):
        return None                           # a stub base in a test
    return next((s for s in base.of("labs") if (s.params or {}).get("segment_block")), None)


def build_labs_slot(w, d: SlotBuild):
    """Place the labs block's Atlas design step by step (a refused building is a gap that repairs place later).
    Its pack ports are feed ports on the spine edge: the bus's pack lines tap into them (laid right after, by
    after_build). The site is kind "labs" but no station: no science link and no foreman feeder ever goes in."""
    import automation_bot as ab
    from .modules import Site
    try:
        from . import viz
        viz.design_slot(d.block)
    except Exception:  # noqa: BLE001 - the stream's view is never a reason to fail
        pass
    placed, failed, gaps = place_steps(w, d.all_steps())
    block = d.block
    labs = [(s.x, s.y) for s in d.all_steps() if s.name == "lab"]
    site = Site("labs", {"count": len(labs), "slot": block.slot.id, "segment_block": block.key, "bus_out": [],
                         "bus_fed": True}, d.focus)
    site.labs = labs
    site.poles = [tuple(q) for q in d.poles]
    ports = [dict(pt) for pt in d.ports]
    for pt in ports:
        w.keepout |= {tuple(pt["end"]), tuple(pt["approach"])}
    site.params["ports"] = ports
    site.params["inputs"] = sorted({pt["item"] for pt in ports})
    site.port_lanes = sorted({tuple(t) for pt in ports for t in (pt["end"], pt["approach"])})
    site.note = f"{placed} built in zone slot {block.slot.id} ({len(labs)} labs, packs by bus)" + (
        f", {len(failed)} failed (first: {failed[0][:120]})" if failed else "")
    if gaps:
        from .gaps import record
        record(site, gaps)
    if failed and placed < len(failed) * 2:
        raise ab.BuildError(f"labs slot mostly failed: {failed[0][:120]}")
    w.zones.mark_built(block, d.focus)
    w.log(f"[zones] labs block {block.key} built in {block.slot.id}: {len(labs)} labs, packs come by bus")
    return site


def switch_to_bus(crew, n: int, items, leftovers_only: bool = False) -> list[str]:
    """Built slot factories of segment n whose product is one of `items` and still goes into an output chest
    (built before the labs: Zones.onto_bus) put it on the bus from now on. Their output inserter and chest stand
    where the planned bus line's injection goes: both come up (with the packs in the chest), and so does every
    belt link out of that chest (the stations elsewhere lose that colour; the slot's labs take it by bus).
    leftovers_only: only sites switched before whose inserter or chest still stands (a take-up that failed):
    taken up again, so the bus repair can place the line's belt there. The take-up is a "remove" step (never
    paused): run 20261127-101219 had the overseer's pause land inside it, green's inserter stayed on its line's
    first tile and the bus repair failed there with cannot_place."""
    from .world import Preempted
    z = crew.zones
    seg = z.segment(n)
    items = set(items)
    notes = []
    by_key = {b.key: b for b in seg.blocks}
    for s in list(crew.base.sites):
        key = (s.params or {}).get("segment_block")
        b = by_key.get(key)
        if b is None or b.spec.kind != "make" or b.product not in items:
            continue
        switched = b.product in (s.params.get("bus_out") or [])
        if switched != leftovers_only:
            continue
        if not switched and b.product not in seg.consumed() and not seg.feeds_line(b):
            continue                          # no planned line starts at its output: its chest stays
        stub = slot_build(b, frozenset()).stub
        tiles = {tuple(t) for st in stub for t in st.tiles}
        left = [e for e in s.entities if (math.floor(e[1]), math.floor(e[2])) in tiles
                and e[0] in ("inserter", "iron-chest")]
        if switched and not left:
            continue
        chests = [(x, y, what) for x, y, what in s.chests if (math.floor(x), math.floor(y)) in tiles]
        gone = []
        with crew.w.step("remove"):
            for x, y, _ in chests:
                for ln in [q for q in getattr(crew, "links", []) if tuple(q.get("source") or ()) == (x, y)]:
                    try:
                        crew._unlink(ln)
                    except Preempted:
                        raise
                    except Exception as exc:  # noqa: BLE001 - one stuck link never keeps the packs off the bus
                        crew.log(f"[zones] taking up a link out of site {s.id}'s chest failed: {str(exc)[:100]}")
            for e in left:
                try:
                    crew.w.pickup(*e)
                except Preempted:
                    raise
                except Exception as exc:  # noqa: BLE001 - taken up again from the next science check
                    crew.log(f"[zones] taking up {e[0]} at ({e[1]}, {e[2]}) failed: {str(exc)[:100]}")
                    continue
                gone.append(e)
        s.entities[:] = [e for e in s.entities if e not in gone]
        s.chests[:] = [c for c in s.chests if c not in chests]
        if not switched:
            s.params.setdefault("bus_out", []).append(b.product)
            notes.append(f"site {s.id} puts its {b.product} on the bus now ({len(gone)} buildings of its output "
                         "chest taken up)")
        elif gone:
            notes.append(f"site {s.id}: {len(gone)} leftover building(s) of its old output chest taken up; "
                         + _lay_freed(crew, n, b.product, {(math.floor(e[1]), math.floor(e[2])) for e in gone}))
        if notes:
            crew.log(f"[zones] {notes[-1]}")
    return notes


def _lay_freed(crew, n: int, item: str, tiles: set) -> str:
    """The item's bus line pieces on tiles just freed, placed now. Their gaps leave the bus site's repair list;
    any the game still refuses get their repair tries back (a gap tried twice counts as blocked for good)."""
    site = bus_site(crew, n)
    steps = [st for st in (crew.zones.segment(n).jobs().get(f"bus:{item}") or [])
             if {tuple(t) for t in st.tiles} & tiles]
    if site is None or not steps:
        return f"no {item} line piece there"
    done = {tuple(k) for k in site.params.setdefault("placed", [])}

    def rec(st) -> None:
        site.params["placed"].append(list(step_key(st)))
        site.entities.append((st.name, st.x, st.y, st.direction))
    with crew.w.step("build"):
        placed, failed, _ = place_steps(crew.w, steps, done, rec)
    keys = {step_key(st) for st in steps}
    gaps = site.params.get("gaps") or []
    put = {tuple(k) for k in site.params["placed"]}
    site.params["gaps"] = [g for g in gaps if (g.get("name"), round(float(g.get("x", 0)) * 2) / 2,
                                               round(float(g.get("y", 0)) * 2) / 2) not in put]
    for g in site.params["gaps"]:
        if (g.get("name"), round(float(g.get("x", 0)) * 2) / 2, round(float(g.get("y", 0)) * 2) / 2) in keys:
            g["tries"] = 0
    return f"{placed} {item} line piece(s) laid there" + (f", {len(failed)} refused (repair retries)" if failed else "")


def _propose(crew, goal: dict) -> bool:
    try:
        from .agenda import agenda_of
        ok, _ = agenda_of(crew).propose(crew, goal, who="zones")
        return bool(ok)
    except Exception:  # noqa: BLE001 - a crew without an agenda: queue it plainly
        urgent = getattr(crew, "urgent", None)
        if urgent is None:
            return False
        urgent.append(goal)
        return True


HEAD_STARVES = 0.5        # a head port that brings under this share of what its standing blocks take


def _head_starves(crew, item: str) -> bool:
    found = head_port_for(crew, item)
    if found is None or users_wait(crew, item) is False:
        return False
    pt = found[1]
    return head_got(crew, pt) < HEAD_STARVES * float(pt.get("per_minute") or 0)


def _first_feeds(crew) -> None:
    """The first trunk into a head port that gets nothing goes before the build order's next block: that block
    waits on it. Eval final-oil: the oil block stood 40 minutes without coal, each new block queued ahead of it."""
    urgent = getattr(crew, "urgent", None)
    if not urgent:
        return
    from .overseer import rules_end
    empty = {(s.id, pt["item"]) for n in crew.zones.live() for s in [bus_site(crew, n)] if s is not None
             for pt in s.params.get("ports", []) if pt.get("item") and not pt.get("fed")}
    first = [g for g in urgent if g.get("do") == "trunk" and (g.get("site"), g.get("item")) in empty]
    # ... and the plates of a head port whose standing blocks starve. Stream run 1204, minute 60 to 117: the iron head
    # got 19 of 130 a minute while labs, circuits and green science went up ahead of its iron field
    first += [g for g in urgent if g.get("for_head") and g.get("do") == "build" and _head_starves(crew, g["for_head"])]
    # a slot block's faster or extra machines too: minutes of work that lift the rate the whole base waits on. Eval
    # purple-1: blue science stood at 10/min for two hours, its upgrade last in a queue of far fields
    slots = {s.id for s in crew.base.sites if (s.params or {}).get("segment_block")}
    first += [g for g in urgent if g.get("do") in ("upgrade", "grow") and g.get("site") in slots]
    if first:
        rest = [g for g in urgent if g not in first]
        k = rules_end(rest)
        urgent[:] = rest[:k] + first + rest[k:]


ORDER_ASK_MIN = 15.0      # the build order's front step is proposed again at most this often (it went, or failed)


def order_check(crew, z, now: float) -> str:
    """The build order's front step (build_order.front), proposed through the agenda (it merges a goal already
    queued and keeps the overseer's vetoes), once ORDER_ASK_MIN:
    - a slot block or the labs: its factory or research_station goal, into its own slot;
    - the oil block: the oil zone once its crude line stands and its design is clean; while no crude is known it
      waits; else (crude known, no clean design) the oil workshops, so blue never waits on the floorplan;
    - a head input (steel, bricks): its smelter column or mine;
    - a step whose recipe is still locked: the research that unlocks it.
    The zones' other checks put up nothing out of turn (build_order.allows); the deciders' own orders go up when
    they give them."""
    from . import build_order
    if not build_order.has_order(z) or not z.opened:
        return ""
    f = build_order.front(z, crew)
    if f is None:
        return ""
    if f.get("era", 0) > FINAL_ERA:
        starved = science_starved(crew)
        if starved:                            # past the final era only while the sciences below it run
            return f"zones: build order step {f['n']} ({f['key']}) waits: {starved} starves"
    asked = z.__dict__.setdefault("order_asked", {})
    # a step's research and its build are two questions: the oil block stood 12 minutes after its last research (stream
    # run 1204, minute 229) because that research had been asked for just before
    asking = f["key"] + (":research" if f["state"] == "waiting" else "")
    if now - asked.get(asking, -1e9) < ORDER_ASK_MIN:
        return ""
    why = f"zones: build order step {f['n']}, {f['key']}"
    goals: list[dict] = []
    if f["state"] == "waiting":
        kn = getattr(crew, "kn", None)
        unlocked = set(getattr(kn, "unlocked", ()) or ())
        done = set(getattr(kn, "researched", ()) or ())
        for r in f["recipes"]:
            tech = kn.unlocking_tech(r) if r not in unlocked and hasattr(kn, "unlocking_tech") else None
            if tech and tech not in done:
                goals = [{"do": "research", "tech": tech, "reflex": f"{why}, needs {tech}"}]
                break
    elif f["kind"] in ("block", "labs"):
        b = z.block_by_key(f["key"])
        if b is None or not b.ok:
            return ""                          # its era's plan is not open yet: it opens on the era's first recipe
        if f["kind"] == "labs":
            goals = [{"do": "build", "module": "research_station", "count": int(getattr(b.spec, "labs", 0) or 6),
                      "reflex": f"{why}: the labs go into {b.slot.id}; the packs come to them by bus"}]
        else:
            goals = [{"do": "build", "module": "factory", "item": b.product,
                      "per_minute": round(float(b.spec.per_s) * 60, 1), "reflex": f"{why}: into {b.slot.id}"}]
    elif f["kind"] == "oil":
        from . import oil_zone
        if not z.oil_linked():                 # before a workshop takes the wells (map 757466790)
            _safe(crew, "the way to the crude", join_crude, crew, z, now)
        if oil_zone.route_ok(crew):
            goals = [oil_zone.goal(f"{why}: the oil block goes into its slots")]
        elif not z.oil_linked() and z.oil_snapshot(crew.w, crew.base) is None:
            return ""                          # no crude known yet: the oil scout looks; the step waits
        else:
            goals = [input_goal(i, 20.0, f"{why}: the oil block has no clean design ({z.__dict__.get('oil_why') or '?'})"
                                f": {i} from a workshop", crew) for i in build_order.OIL_ITEMS]
    elif f["kind"] == "input":
        goals = [input_goal(f["item"], 15.0, why, crew)]
    if not goals:
        return ""
    moved = [g for g in goals if _promote(crew, g)]
    ok = [g for g in goals if g not in moved and _propose_front(crew, g)]
    if ok or moved:
        asked[asking] = now
        _first_feeds(crew)
        return f"zones: build order step {f['n']} ({f['key']}) " + ("moved up in the queue" if moved else "queued")
    return ""


def science_starved(crew) -> str:
    """The science packs the current research takes that the base makes slower than STARVED_PER_MIN (game statistics;
    "" when none): what an era past the final one would draw on. A pack backed up behind full labs is not asked for
    by the research, so it never counts. Eval yellow-3 (late-f315): green and blue fell to 0-1.6 a minute from minute
    610 (furnaces out of coal, as in base-late) while the crew built yellow's blocks and workshops; base-late fed its
    furnaces at 707 and recovered, these games never did. yellow-stream's research packs never fell below 2.8."""
    w, kn = getattr(crew, "w", None), getattr(crew, "kn", None)
    cur = (getattr(w, "research", None) or {}).get("current")
    try:
        need = set(kn.research_cost(cur)) if cur else set()
    except Exception:  # noqa: BLE001 - a tech the catalog does not know
        need = set()
    stats = (getattr(w, "stats", None) or {}).get("items") or {}
    made = {(s.params or {}).get("item") for s in getattr(crew.base, "sites", ()) if (s.params or {}).get("segment_block")}
    return ", ".join(sorted(i for i in need & made if i != "utility-science-pack"
                            and float((stats.get(i) or {}).get("made_per_min") or 0) < STARVED_PER_MIN))


def order_now(crew) -> None:
    """The build order's front step, asked for before each goal is picked too: a long job that builds nothing (10
    modules, 13 minutes) left it unasked until the next build."""
    z = getattr(crew, "zones", None)
    if ENABLED and z is not None:
        _safe(crew, "build order", order_check, crew, z, crew._minute())
        _safe(crew, "first feeds", _first_feeds, crew)


def _promote(crew, goal: dict) -> bool:
    """The build order's step is in the plan or the close-out queue already (someone asked for the same thing): it
    moves to the urgent queue, so it goes next and does not wait behind every fix. Eval steady-bus-11, map 828074920:
    the engine factory, blue science's next step, sat in the close-out queue while far ore fields went first. Run 20261201-132334: the labs (step 3) sat in
    the plan queue as the strategist's research_station goal from minute 126 to 223 while urgent fixes ran, and the
    zones' own proposal of them merged into it and stayed there."""
    try:
        from .agenda import _target
    except Exception:  # noqa: BLE001
        return False
    urgent = getattr(crew, "urgent", None)
    if urgent is None:
        return False
    t = _target(goal)
    q, i = next(((q, k) for q in (getattr(crew, "plan_queue", None) or [], getattr(crew, "closeout_queue", None) or [])
                 for k, g in enumerate(q) if _target(g) == t), (None, None))
    if q is None:
        return False
    g = q.pop(i)
    rates = [float(x["per_minute"]) for x in (g, goal) if x.get("per_minute")]
    if rates:
        g = {**g, "per_minute": max(rates)}
    reflex = str(goal.get("reflex") or "")
    if reflex and reflex not in str(g.get("reflex") or ""):
        g = {**g, "reflex": (str(g.get("reflex")) + "; " if g.get("reflex") else "") + reflex}
    from .overseer import rules_end
    urgent.insert(rules_end(urgent), g)
    return True


FEEDER_ASK_MIN = 20.0     # a feeder block's factory goal is proposed again at most this often
FEEDER_GRACE_MIN = 30.0   # the deciders see an empty bus line (report_of: empty_lines) and act first; the rule
                          # floor only steps in after this long (it is the backstop, not the fix)


def feeder_check(crew, z, now: float) -> str:
    """A built slot block takes an item by bus that a block of its own segment makes: that block goes up (its
    factory goal goes into its slot, its output onto the bus line). Nothing else ever asked for them: the science
    blocks and the labs had their goals (science_check), the intermediates waited for a factory goal for their item,
    and none came while free-form factories in the start yard made that item. Run 20261130-103306: green science
    stood in make-3 from minute 122 with its gear and circuit ports "fed" by bus lines nothing filled (make-0 and
    make-1 only planned), and made nothing. The deciders see the empty line in their reports (bus_state) and are
    expected to order the block; this proposes it only after FEEDER_GRACE_MIN without one."""
    from . import build_order
    if build_order.has_order(z):
        return ""                                          # the build order puts every block up in turn
    asked = z.__dict__.setdefault("feeder_asked", {})
    seen = z.__dict__.setdefault("feeder_seen", {})       # block key -> minute it was first wanted unbuilt
    unlocked = getattr(getattr(crew, "kn", None), "unlocked", None)
    notes = []
    for n in z.live():
        seg = z.segment(n)
        wanted = {p["item"] for b in seg.blocks if b.ok and not b.growth and z.is_built(b)
                  for p in (b.ports or []) if p.get("io") == "in"}
        for b in seg.blocks:
            if b.growth or not b.ok or b.spec.kind != "make" or b.product not in wanted or z.is_built(b):
                continue
            if unlocked is not None and b.product not in unlocked:
                continue
            if now - seen.setdefault(b.key, now) < FEEDER_GRACE_MIN:
                continue                                   # the deciders' turn first
            if now - asked.get(b.key, -1e9) < FEEDER_ASK_MIN:
                continue
            goal = {"do": "build", "module": "factory", "item": b.product,
                    "per_minute": round(float(b.spec.per_s) * 60, 1),
                    "reflex": f"zones: built slot blocks take {b.product} by bus and nothing has filled its line "
                              f"for {now - seen[b.key]:.0f} min: its block {b.key} goes into {b.slot.id}"}
            if _propose(crew, goal):
                asked[b.key] = now
                notes.append(f"zones: {b.product} feeder queued for {b.slot.id}")
    return "; ".join(notes)


def science_check(crew, z, now: float) -> str:
    """The labs slot's own goals, each proposed once per LABS_ASK_GAP_MIN:
    - the labs block, once a science slot factory stands (a research_station goal: ResearchStation builds the
      slot's design);
    - a science block not built yet, once the labs stand (its factory goal goes into its slot, onto the bus);
    - the other labs, once the slot's labs have worked RETIRE_AFTER_MIN with every pack port fed: removed (their
      packs now go to the slot, so they would stand idle)."""
    asked = z.__dict__.setdefault("labs_asked", {})
    due = lambda k: now - asked.get(k, -1e9) >= LABS_ASK_GAP_MIN
    notes = []
    lb = z.labs_block(built=None)
    if lb is None:
        return ""
    seg = z.segment(lb.n)
    packs = {p["item"] for p in lb.ports if p["io"] == "in"} & seg.items()     # (lanes for later packs: no line yet)
    makers = [b for b in seg.blocks if b.spec.kind == "make" and b.ok and not b.growth and b.product in packs]
    from . import build_order
    if not z.is_built(lb):
        if any(z.is_built(b) for b in makers) and due("labs") and build_order.allows(z, crew, key=lb.key):
            goal = {"do": "build", "module": "research_station", "count": int(getattr(lb.spec, "labs", 0) or 6),
                    "reflex": f"zones: the science slot {lb.slot.id} takes the labs ({lb.key}); the packs come "
                              "to them by bus"}
            if _propose(crew, goal):
                asked["labs"] = now
                notes.append(f"zones: labs block {lb.key} queued for {lb.slot.id}")
        return "; ".join(notes)
    # the labs stand: their pack lines must be laid, and no old output chest may stand on them (self-heal)
    laid = laid_items(crew, lb.n)
    if not packs <= laid and due("pack-lines") and propose_bus(crew, lb.n, "the labs' pack lines"):
        asked["pack-lines"] = now
        notes.append("zones: the labs' pack lines queued (not laid yet)")
    notes += switch_to_bus(crew, lb.n, packs & laid, leftovers_only=True)
    unlocked = getattr(getattr(crew, "kn", None), "unlocked", None)
    for b in makers:
        if unlocked is not None and b.product not in unlocked:
            continue                          # (segment 1 opens before green's recipe: its slot waits for it)
        if not z.is_built(b) and due(b.key) and build_order.allows(z, crew, key=b.key):
            goal = {"do": "build", "module": "factory", "item": b.product,
                    "per_minute": round(float(b.spec.per_s) * 60, 1),
                    "reflex": f"zones: the slot's labs take {b.product} by bus: its block {b.key} goes into "
                              f"{b.slot.id}"}
            if _propose(crew, goal):
                asked[b.key] = now
                notes.append(f"zones: {b.product} queued for {b.slot.id}")
    site = labs_slot_site(crew.base)
    if site is None:
        return "; ".join(notes)
    fed = all(pt.get("fed") for pt in site.params.get("ports", []))
    working = (site.health or {}).get("working", 0) > 0
    since = z.__dict__.setdefault("labs_running", {})
    if not (fed and working):
        since.pop("slot", None)
        return "; ".join(notes)
    t0 = since.setdefault("slot", now)
    if now - t0 < RETIRE_AFTER_MIN:
        return "; ".join(notes)
    for other in crew.base.of("labs"):
        if other is site or (other.params or {}).get("segment_block") or not due(f"retire-{other.id}"):
            continue
        goal = {"do": "remove", "site": other.id,
                "reflex": f"zones: the floorplan's labs (site {site.id} in {site.params.get('slot')}) take every "
                          "pack by bus; these labs stand idle"}
        if _propose(crew, goal):
            asked[f"retire-{other.id}"] = now
            notes.append(f"zones: labs site {other.id} retired (the slot's labs run)")
    return "; ".join(notes)


# ==================================================================== one set of factories, not two
# Run 4f7178: segment 1's slot factories for red and green science, gears and circuits went up at minutes 290-356,
# and the start yard's own red (site 16) and green (site 19) factories kept running beside them on the same scarce
# iron until the end. Once a slot factory runs, the start-yard factory for the same item comes down as soon as
# nothing standing takes from it any more (its links go first: the slot's labs retire the old labs, so the old
# packs factory loses its last consumer; then its gear and circuit feeders lose theirs), and its inputs go back
# to the pool (spare for the bus head).
GATE_ASK_MIN = 20.0        # the research segment 1 waits on is asked again at most this often
GATE_TECHS = (("assembling-machine-1", "automation"), ("long-handed-inserter", "automation"),
              ("underground-belt", "logistics"))
RETIRE_SLOT_MIN = 10.0     # a slot factory runs this long (every port fed, machines working) before its twin goes


def _slot_running(site) -> bool:
    if not all(pt.get("fed") for pt in site.params.get("ports", []) if pt.get("item")):
        return False
    census = getattr(site, "census", None) or {}
    working = sum(int(c.get("working", 0)) for name, c in census.items() if "assembling-machine" in name)
    return working > 0 or (getattr(site, "health", None) or {}).get("working", 0) > 0


def _takers(crew, site, item: str) -> list:
    """Standing sites that take `item` from this site by belt (links out of its chests or line, taps of them)."""
    srcs = {(x, y) for x, y, s in crew.outputs(item) if s is site}
    if not srcs:
        return []
    root = getattr(crew, "_coal_root", lambda ln: tuple(ln.get("source") or ()))
    out = []
    for ln in getattr(crew, "links", []):
        if ln.get("item") != item:
            continue
        r = root(ln)
        if tuple(ln.get("source") or ()) in srcs or (r is not None and tuple(r) in srcs):
            to = crew.base.get(ln.get("to_site"))
            if to is not None and to is not site:
                out.append(to)
    for key in (getattr(crew, "science_links", None) or {}):
        if tuple(key) in srcs:
            out.append(site)                          # packs to a research station
    return out


def gate_research(crew, z, now: float) -> str:
    """While the floorplan is reserved and segment 1 is shut for want of research, that research is asked for
    (front of the queue, once a GATE_ASK_MIN): automation, then logistics (underground belts: the bus and every
    slot design cross belts), and electric mining. Returns a note."""
    if not z.reserved or z.is_open(1):
        return ""
    kn = getattr(crew, "kn", None)
    unlocked = set(getattr(kn, "unlocked", ()) or ())
    done = set(getattr(kn, "researched", ()) or ())
    want = [t for r, t in GATE_TECHS if r not in unlocked]
    if "electric-mining-drill" not in done and "electric-mining-drill" not in unlocked:
        want.append("electric-mining-drill")
    if not want:
        return ""
    tech = want[0]
    asked = z.__dict__.setdefault("gate_asked", {})
    if now - asked.get(tech, -1e9) < GATE_ASK_MIN:
        return ""
    goal = {"do": "research", "tech": tech,
            "reflex": f"zones: segment 1 (the bus and its slots) opens once {tech} is in"}
    if _propose_front(crew, goal):
        asked[tech] = now
        return f"zones: {tech} research queued (segment 1 waits for it)"
    return ""


def retire_twins(crew, z, now: float) -> str:
    """The start-yard factories whose item a running slot factory of the live segment makes, with nothing standing
    taking from them, proposed for removal (once per LABS_ASK_GAP_MIN). A science pack's twin waits until the
    slot's labs run (the old labs take its packs by hand until then)."""
    if not z.opened:
        return ""
    watch = z.__dict__.setdefault("retire_watch", {})
    asked = z.__dict__.setdefault("labs_asked", {})
    running: set[str] = set()
    for s in crew.base.sites:
        key = (s.params or {}).get("segment_block")
        if not key or s.kind != "factory":
            continue
        item = s.params.get("item")
        if not item:
            continue
        if not _slot_running(s):
            watch.pop(key, None)
            continue
        if now - watch.setdefault(key, now) >= RETIRE_SLOT_MIN:
            running.add(item)
    if not running:
        return ""
    labs_run = "slot" in (z.__dict__.get("labs_running") or {})
    notes = []
    for s in list(crew.base.sites):
        item = (s.params or {}).get("item")
        if s.kind != "factory" or (s.params or {}).get("segment_block") or item not in running:
            continue
        if item.endswith("science-pack") and not labs_run:
            continue
        if _takers(crew, s, item) or not (now - asked.get(f"twin-{s.id}", -1e9) >= LABS_ASK_GAP_MIN):
            continue
        goal = {"do": "remove", "site": s.id,
                "reflex": f"zones: the slot factory makes {item} now and nothing takes from site {s.id}: one set "
                          "of factories, its inputs go back to the pool"}
        if _propose(crew, goal):
            asked[f"twin-{s.id}"] = now
            notes.append(f"zones: start-yard {item} factory site {s.id} retired (its slot factory runs)")
            crew.log(f"[zones] {notes[-1]}")
    return "; ".join(notes)


# ==================================================================== the crew's hooks
def attach(crew, zones: Zones | None) -> None:
    """One Zones object for the crew, its world (world.free asks it) and the factory module."""
    crew.zones = zones
    crew.w.zones = zones
    if zones is not None:
        zones._world = crew.w                 # transient: a segment re-planned after a resume reads the live world
    try:
        from .modules import MODULES
        MODULES["factory"].zones = zones
    except Exception:  # noqa: BLE001
        pass


def join_crude(crew, z, now: float) -> str:
    """The way from the crude wells to the oil block, looked at and kept free as soon as crude is known."""
    w = crew.w
    _safe(crew, "a look at the way to the crude", crude_survey, w, z)
    snap = z.oil_snapshot(w, crew.base)
    if snap is None:
        return ""
    z.oil_tried = now
    think = getattr(w, "think", None)
    res = think("planning the oil corridor", z.plan_oil, snap) if think is not None else z.plan_oil(snap)
    if not z.apply_oil(*res, log=crew.log):
        return ""
    return "zones: crude line reserved" if "oil-line" in z.corridors else "zones: oil corridor reserved"


def _safe(crew, what: str, fn, *args) -> str:
    """One step of the build hook on its own: a failure is logged and skips only that step."""
    try:
        return fn(*args) or ""
    except Exception as exc:  # noqa: BLE001 - the zones are an aid
        try:
            crew.log(f"[zones] {what} skipped: {type(exc).__name__}: {str(exc)[:140]}")
        except Exception:  # noqa: BLE001
            pass
        return ""


def wells_check(crew, z, now: float) -> str:
    """Once per change of the known crude wells: the floorplan gives their ground up (Zones.keep_wells_clear), and
    the oil corridor is tried again at once (its field may have been inside the spine: run 20261130-150303 logged
    "no oil corridor fits yet" with all three wells there)."""
    if not z.reserved or "spine" not in z.corridors:
        return ""
    wells = known_wells(crew.w)
    key = sorted(wells)
    if not wells or [tuple(w) for w in (z.__dict__.get("wells_seen") or [])] == key:
        return ""
    z.wells_seen = key                       # first: a failure is logged once (_safe), not on every build
    rec = z.keep_wells_clear(wells, log=crew.log)
    if not rec.get("changed"):
        return ""
    z.oil_tried = None
    if rec.get("how") == "cut":
        return (f"zones: spine cut short before the crude wells ({rec.get('spine_cells')} cells, "
                f"{len(rec.get('dropped_slots') or [])} slots dropped)")
    if rec.get("how") == "carved":
        return f"zones: crude wells' ground carved out of the floorplan ({rec.get('carved_tiles')} tiles)"
    return f"zones: slots on crude wells' ground dropped ({', '.join(rec.get('dropped_slots') or [])})"


def _plan_power_now(crew, z) -> str:
    w = crew.w
    snap = z.snapshot(w, crew.base)
    snap["yard"] = z.yard or snap["yard"]
    think = getattr(w, "think", None)
    res = think("planning the power slots", z.plan_power, snap) if think is not None else z.plan_power(snap)
    return "zones: power slots reserved" if z.apply_power(*res, log=crew.log) else ""


def after_build(crew, site) -> str:
    """Called by the crew after every build. The first electric build reserves the floorplan; once segment 1's
    conditions hold, the segment opens. Never raises: zones are an aid, never a reason for a build to fail."""
    if not ENABLED:
        return ""
    try:
        w = crew.w
        z = getattr(crew, "zones", None)
        if z is None:
            now0 = crew._minute() if hasattr(crew, "_minute") else 0.0
            if now0 > START_BY_MIN:
                # an old base (resumed past the opening): the floorplan would be drawn round a finished base and
                # its slots would only copy what stands; it stays organic
                return ""
            z = Zones()
            attach(crew, z)
        elif getattr(w, "zones", None) is not z:
            attach(crew, z)
        note = ""
        now = crew._minute() if hasattr(crew, "_minute") else 0.0
        bus_laid = {i for s in getattr(getattr(crew, "base", None), "sites", None) or [] if s.kind == "bus"
                    for i in (s.params.get("laid") or ())}
        if bus_laid:                                     # what lines stand (an older save: from its bus sites)
            z.laid_lines = set(z.__dict__.get("laid_lines") or ()) | bus_laid
        due = (z.tried_minute is None and (site.electric or site.kind == "steam_power")) or \
            (z.tried_minute is not None and now - z.tried_minute >= RETRY_MIN)
        if not z.reserved and due:
            z.tried_minute = now
            survey(w, crew.base)
            snap = z.snapshot(w, crew.base)
            think = getattr(w, "think", None)
            res = think("planning the floorplan out of the start yard", z.plan, None, None, None, snap) \
                if think is not None else z.plan(snap=snap)
            n = z.apply(*res, log=crew.log)
            note = f"zones: {n} tiles reserved out of the start yard"
        if z.reserved and not any(s.zone == "power" for s in z.slots) and (
                now - z.__dict__.get("power_tried", -1e9) >= RETRY_MIN):
            z.power_tried = now
            got = _safe(crew, "power slots", _plan_power_now, crew, z)
            if got:
                note = (note + "; " if note else "") + got
        if z.reserved:                                   # before the oil corridor and any growth plan on them
            got = _safe(crew, "crude wells kept clear", wells_check, crew, z, now)
            if got:
                note = (note + "; " if note else "") + got
        if z.reserved and OIL_LAZY and not z.oil_linked() and \
                (z.oil_tried is None or now - z.oil_tried >= RETRY_MIN):
            got = join_crude(crew, z, now)
            if got:
                note = (note + "; " if note else "") + got
        if z.reserved and not z.is_open(1) and z.tried_open != now:
            ok, _ = z.ready(1, crew)
            if ok:
                z.tried_open = now
                kit = kit_for(w)
                scan = scan_from_world(w, z.centre)
                think = getattr(w, "think", None)
                seg = think("laying out segment 1 (slots, blocks and bus)", z.segment, 1, None, kit, scan) \
                    if think is not None else z.segment(1, None, kit, scan)
                if seg.problems and any(b.growth for b in seg.blocks):
                    # the planned copies must never keep a segment shut: plan it without them
                    z.__dict__.setdefault("no_growth", set()).add(1)
                    crew.log(f"[zones] segment 1 with copies in its spare slots does not check out "
                             f"({seg.problems[0][:120]}): planned without them")
                    if think is not None:
                        seg = think("laying out segment 1 (slots, blocks and bus)", z.segment, 1, None, kit, scan)
                    else:
                        seg = z.segment(1, None, kit, scan)
                if seg.problems:                         # never open a segment whose bus does not check out
                    crew.log(f"[zones] segment 1 not opened: {seg.problems[0][:160]}")
                    z.warnings.append(f"segment 1: {seg.problems[0][:160]}")
                else:
                    z.open_segment(1, w, kit, minute=now, log=crew.log)
                    queued = propose_bus(crew, 1, "segment 1 opened")
                    note = (note + "; " if note else "") + "zones: segment 1 open" + (
                        ", its bus queued" if queued else "")
        if site.kind == "labs" and site.params.get("segment_block"):
            # the slot's labs stand: their pack lines go down now (the science slots' chests switch to the bus)
            lb = z.block_by_key(site.params["segment_block"])
            if lb is not None:
                laid = lay_bus(crew, lb.n, z.segment(lb.n).inputs_of(z.active_blocks(lb.n)))
                note = (note + "; " if note else "") + f"zones: labs' pack lines: {laid}"
        if site.kind == "oil_zone":
            # the oil block stands: the coal line its plastic takes off the bus goes down (with its tap)
            for n in z.live():
                if oil_lines(crew, z.segment(n)):
                    laid = lay_bus(crew, n, z.segment(n).inputs_of(z.active_blocks(n)))
                    note = (note + "; " if note else "") + f"zones: the oil block's bus lines: {laid}"
        nxt = (z.current or 0) + 1
        era_next = z.era_of(z.current) + 1 if z.current else 0
        tried = z.__dict__.setdefault("tried_era", {})
        if z.reserved and z.current and era_next in SEGMENTS and now - tried.get(era_next, -1e9) >= RETRY_MIN:
            grew = ensure_room(crew, z, era_next, now)
            if grew:
                note = (note + "; " if note else "") + grew
            z.__dict__.setdefault("plans", {})[nxt] = {"era": era_next, "extras": z.extras_of(z.current)}
            ok, why_not = z.ready(nxt, crew)
            if not ok:
                z.plans.pop(nxt, None)
                if z.__dict__.get("era_wait") != why_not:      # said once, whenever the reason changes
                    z.era_wait = why_not
                    crew.log(f"[zones] era {era_next} waits: {why_not}")
                    z.warnings.append(f"era {era_next} waits: {why_not}")
            if ok:
                tried[era_next] = now
                kit = kit_for(w)
                think = getattr(w, "think", None)
                seg = think(f"laying out segment {nxt} (slots, blocks and the bus patched)", z.segment, nxt, None,
                            kit) if think is not None else z.segment(nxt, None, kit)
                bad = [p for p in seg.problems] + [f"{b.key}: {b.problems[0] if b.problems else 'no design'}"
                                                   for b in seg.blocks if not b.ok and not b.growth]
                if bad and nxt not in z.__dict__.get("no_growth", ()):
                    # planned copies must never keep an era shut: planned without them, and without the bus room
                    # held for those nobody built (without_copies)
                    z.__dict__.setdefault("no_growth", set()).add(nxt)
                    z._seg = {k: v for k, v in z._seg.items() if k[0] != nxt}
                    seg = think(f"laying out segment {nxt} without copies", z.segment, nxt, None, kit)                         if think is not None else z.segment(nxt, None, kit)
                    bad = [p for p in seg.problems] + [f"{b.key}: {b.problems[0] if b.problems else 'no design'}"
                                                       for b in seg.blocks if not b.ok and not b.growth]
                if bad:
                    crew.log(f"[zones] segment {nxt} not opened: {bad[0][:160]}")
                    z.warnings.append(f"segment {nxt}: {bad[0][:160]}")
                    z._seg = {k: v for k, v in z._seg.items() if k[0] != nxt}   # designed again next time
                    z.plans.pop(nxt, None)
                else:
                    z.open_segment(nxt, w, kit, minute=now, log=crew.log)
                    queued = propose_bus(crew, nxt, f"segment {nxt} opened")
                    note = (note + "; " if note else "") + f"zones: segment {nxt} open" + (
                        ", its bus and reworks queued" if queued else "")
                    short = z.head_short(nxt, crew)
                    if short:
                        note += "; " + propose_inputs(crew, nxt, short)
        if site.params.get("segment_block"):            # a slot factory: ports on laid lines are fed by their taps
            for n in z.live():
                feed_ports(crew, n)
        for what, fn in (("head check", head_check), ("research for segment 1", gate_research),
                         ("build order", order_check),
                         ("feeder blocks", feeder_check), ("retiring twins", retire_twins),
                         ("spare slots", spares_check), ("oil block", _oil_check)):
            got = _safe(crew, what, fn, crew, z, now)
            if got:
                note = (note + "; " if note else "") + got
        grown = grow_check(crew, z, now)
        if grown:
            note = (note + "; " if note else "") + grown
        sci = science_check(crew, z, now)
        if sci:
            note = (note + "; " if note else "") + sci
        return note
    except Exception as exc:  # noqa: BLE001 - never let the planner break a build
        try:
            crew.log(f"[zones] skipped: {type(exc).__name__}: {str(exc)[:160]}")
        except Exception:  # noqa: BLE001
            pass
        return ""


def _oil_check(crew, z, now: float) -> str:
    from .oil_zone import oil_check
    return oil_check(crew, z, now)


def _flat_out(site) -> bool | None:
    """Is a slot factory running flat out on the last patrol's look (most assemblers working, almost none with
    their output backed up)? None: not looked at yet."""
    census = getattr(site, "census", None) or {}
    st: dict[str, int] = {}
    for name, c in census.items():
        if "assembling-machine" in name:
            for k, v in c.items():
                st[k] = st.get(k, 0) + int(v)
    total = sum(st.values())
    if not total:
        return None
    full = st.get("full_output", 0) + st.get("waiting_for_space_in_destination", 0)
    return st.get("working", 0) / total >= GROW_WORKING and full / total <= GROW_FULL


def slot_sites(crew, z, item: str) -> list:
    """The built slot factories (sites) of the open segments' blocks making this item, originals first."""
    keys = []
    for n in z.live():
        for b in z.segment(n).blocks:
            if b.ok and b.product == item and z.is_built(b):
                keys.append(b.key)
    by_key = {(s.params or {}).get("segment_block"): s for s in crew.base.sites}
    return [by_key[k] for k in keys if k in by_key]


def grow_slot(crew, z, item: str, why: str = "") -> str | None:
    """More of a floorplan item: its slot factory grows instead of a free-form factory going up elsewhere.
    None when this is not for the slot (the item is no block of an open segment, or one of its blocks, a planned
    copy included, is still unbuilt: Factory._slot_design builds that). Otherwise the slot factory gets more
    machines inside its own slot while it has room (grow_in_place), else its machines are swapped for faster ones
    in place (upgrade.py; assembling machine 1 -> 2 is 1.5x); raises BuildError when neither can be done (then a
    free-form factory may cover the rest)."""
    if not any(b.ok and b.product == item for n in z.live() for b in z.segment(n).blocks):
        return None
    if z.slot_block(item) is not None:
        return None                                  # a slot or a planned copy is free: Factory builds it
    from . import upgrade
    from .world import BuildError
    for site in slot_sites(crew, z, item):
        blk = z.block_by_key((site.params or {}).get("segment_block"))
        if blk is not None and in_place_plan(z, blk) is not None:
            try:
                note = grow_in_place(crew, site.id)
            except BuildError as exc:
                crew.log(f"[zones] {item}: site {site.id} could not grow in place ({str(exc)[:120]})")
                continue
            crew.log(f"[zones] {item}: more asked ({why}); {note}")
            return f"{item} slot factory site {site.id} grew instead of a new factory: {note}"
    for site in slot_sites(crew, z, item):
        if upgrade.candidates(crew, site):
            note = crew.upgrade(site.id)
            crew.log(f"[zones] {item}: more asked ({why}); slot factory site {site.id} grows in place: {note}")
            return f"{item} slot factory site {site.id} grew instead of a new factory: {note}"
    raise BuildError(f"every {item} slot factory has its slot full and the fastest machines unlocked")


BUS_AUDIT_MIN = 10.0      # game minutes between two looks at the bus around the same slot factory
BUS_AUDIT_REACH = 16      # tiles round a slot block's port whose planned bus pieces one look checks


BUS_CHECK_MIN = 20.0      # game minutes between two looks over the whole laid bus (bus_check)


def _bus_plan(crew, z, n: int):
    """(bus site, steps that should stand) for live segment n: every piece of each fully laid network, and the
    pieces a partly laid one has placed so far."""
    bsite = bus_site(crew, n)
    if bsite is None:
        return None, []
    laid = set(bsite.params.get("laid") or [])
    partial = set(bsite.params.get("partial") or [])
    placed = {tuple(k) for k in bsite.params.get("placed") or []}
    out = []
    for nm, job in z.segment(n).jobs().items():
        item = nm.split(":", 1)[1]
        if item not in laid:
            continue
        for st in job:
            if item not in partial or step_key(st) in placed:
                out.append(st)
    return bsite, out


def _missing(crew, steps, walk: bool) -> tuple[list, int]:
    """The planned steps not on the ground (only among the tiles looked at), and how many were looked at."""
    from .gaps import look_tiles, stands
    if not steps:
        return [], 0
    ents, seen = look_tiles(crew, [(math.floor(st.x), math.floor(st.y)) for st in steps], walk=walk)
    looked = [st for st in steps if (math.floor(st.x), math.floor(st.y)) in seen]
    return [st for st in looked if not stands(ents, st.name, float(st.x), float(st.y), st.direction,
                                              getattr(st, "belt_type", None))], len(looked)


def _bus_gaps(bsite, missing, why: str) -> int:
    from .gaps import record
    return record(bsite, [{"name": st.name, "x": st.x, "y": st.y, "dir": st.direction, "tries": 0, "why": why,
                           **({"type": st.belt_type} if getattr(st, "belt_type", None) else {}),
                           **({"recipe": st.recipe} if getattr(st, "recipe", None) else {})} for st in missing])


def bus_check(crew, walk: bool = False, site_id=None) -> list[str]:
    """The whole laid bus against its plan: every planned piece of a laid network that is not on the ground is a gap
    on the bus site (repair places it, exactly as planned: name, direction, underground type). Looks in windows, so a
    line of any length is covered; `walk` goes out to windows beyond observe range (a repair), else they wait for the
    next pass. Run 20261201-132334: a missing underground on the gear line starved red science from minute 213 on;
    the bus repair the overseer ordered said "nothing to repair", because it only knew the holes on record."""
    z = getattr(crew, "zones", None)
    if not ENABLED or z is None or not getattr(z, "opened", None):
        return []
    notes = []
    for n in (z.live() if hasattr(z, "live") else []):
        try:
            bsite, steps = _bus_plan(crew, z, n)
        except Exception:  # noqa: BLE001 - no plan at hand: nothing to compare with
            continue
        if bsite is None or (site_id is not None and bsite.id != site_id):
            continue
        try:
            miss, looked = _missing(crew, steps, walk)
        except Exception:  # noqa: BLE001 - a look that failed: the next pass looks again
            continue
        new = _bus_gaps(bsite, miss, "missing on the ground (bus check against the plan)") if miss else 0
        if new:
            notes.append(f"segment {n}'s bus: {new} planned piece(s) missing on the ground (first: {miss[0].name} "
                         f"at ({miss[0].x}, {miss[0].y})): queued for repair")
    return notes


def bus_audit(crew) -> list[str]:
    """The bus checked against its plan: around a slot factory that starves (or whose output backs up) while its
    ports count as fed, its items' whole lines; and every BUS_CHECK_MIN the whole laid bus (bus_check). Each planned
    piece not on the ground is a gap (gaps.record on the bus site; the rule floor's gap alert orders the repair). The
    plan says exactly which piece goes on which tile, so nothing is guessed (the general belt-hole audit skips the
    floorplan: a guessed bridge once joined iron into cable). Run 20261130-150303: viewers saw a hole in the bus's
    iron line to the gear factory; its port counted as fed, red science starved for gears, and no part of the bot saw
    it. Run 20261201-132334: the look at a whole line was one observe, refused as too big, so no audit ever ran."""
    z = getattr(crew, "zones", None)
    if not ENABLED or z is None or not getattr(z, "opened", None):
        return []
    from .gaps import WAITING
    now = crew._minute() if hasattr(crew, "_minute") else 0.0
    seen = z.__dict__.setdefault("bus_audit_at", {})
    notes = []
    if now - z.__dict__.get("bus_check_at", -1e9) >= BUS_CHECK_MIN:
        z.bus_check_at = now
        notes += bus_check(crew)
    for s in list(crew.base.sites):
        key = (s.params or {}).get("segment_block")
        h = s.health or {}
        total = sum(h.values())
        if not key or not total:
            continue
        starving = sum(h.get(k, 0) for k in WAITING) >= 0.5 * total
        backed = (h.get("full_output", 0) + h.get("waiting_for_space_in_destination", 0)) >= 0.5 * total
        ports = [pt for pt in s.params.get("ports", []) if pt.get("item")]
        if not (starving or backed) or (starving and not all(pt.get("fed") for pt in ports)):
            continue                                     # an unfed port: the link step's job, not a hole
        if now - seen.get(s.id, -1e9) < BUS_AUDIT_MIN:
            continue
        blk = z.block_by_key(key)
        if blk is None:
            continue
        items = {p["item"] for p in blk.ports or []
                 if p.get("item") and ((p.get("io") == "in") == starving or (starving and backed))}
        looked_all = True
        for n in z.live():
            try:
                bsite, steps = _bus_plan(crew, z, n)
            except Exception:  # noqa: BLE001
                continue
            if bsite is None:
                continue
            ports_at = [tuple(p["tile"]) for p in blk.ports or []]
            # the port items' whole lines (the hole that starved gear block 23 stood 17 tiles upstream of its port),
            # the poles near the ports
            near = [st for st in steps
                    if any(f"bus:{i}" in _jobs_of(z, n, st) for i in items)
                    or (st.name.endswith("electric-pole") and any(math.dist((st.x, st.y), c) <= BUS_AUDIT_REACH
                                                                  for c in ports_at))]
            try:
                miss, looked = _missing(crew, near, walk=False)
            except Exception:  # noqa: BLE001 - out of sight from here: the next pass looks again
                looked_all = False
                continue
            if looked < len(near):
                looked_all = False
            new = _bus_gaps(bsite, miss, f"missing on the ground on {key}'s lines (bus audit)") if miss else 0
            if new:
                notes.append(f"segment {n}'s bus: {new} planned piece(s) missing on site {s.id}'s lines "
                             f"({'starving' if starving else 'output backed up'}): queued for repair")
        if looked_all:
            seen[s.id] = now
    return notes


def _jobs_of(z, n: int, st) -> set[str]:
    """The bus networks a planned step belongs to (cached per segment plan)."""
    seg = z.segment(n)
    idx = seg.__dict__.get("_step_jobs")
    if idx is None:
        idx = {}
        for nm, job in seg.jobs().items():
            for s2 in job:
                idx.setdefault(step_key(s2), set()).add(nm)
        seg.__dict__["_step_jobs"] = idx
    return idx.get(step_key(st), set())


def replan_breaks(crew, z, old: int, seg) -> list[str]:
    """What taking segment `old` over with `seg` would tear up: built blocks whose design or slot changes (or that
    it drops) and laid bus pieces its plan no longer has. [] when it only adds beside what stands."""
    out = []
    try:
        prev = z.segment(old)
    except Exception as exc:  # noqa: BLE001 - no plan at hand: nothing can be checked, so nothing is risked
        return [f"segment {old} could not be worked out ({type(exc).__name__})"]
    built = (z.opened.get(old) or {}).get("built", {})
    new_by_key = {b.key: b for b in seg.blocks if b.ok}
    for p in prev.blocks:
        if not p.ok or p.key not in built:
            continue
        b = new_by_key.get(p.key)
        if b is None or not _same_block(p, b):
            out.append(f"built block {p.key} in {p.slot.id} would be rebuilt")
    site = bus_site(crew, old)
    if site is not None:
        try:
            keys = {step_key(st) for job in seg.jobs().values() for st in job}
        except Exception as exc:  # noqa: BLE001
            return out + [f"the new bus could not be worked out ({type(exc).__name__})"]
        stale = [k for k in (site.params.get("placed") or []) if tuple(k) not in keys]
        # a steady bus keeps every line on its lane: a new tap only turns belts it crosses into undergrounds, in place
        swaps = "tags" in getattr(seg.bus, "__dict__", {}) and len(stale) <= STEADY_SWAPS and             not any("pole" in str(k[0]) for k in stale)
        if stale and not swaps:
            out.append(f"{len(stale)} laid bus piece(s) would come up for a re-route")
    return out


def add_extra(crew, z, item: str, per_min: float) -> SegBlock | None:
    """A factory for an item no era plans joins the zones bus-fed: the live plan is planned again with an extra
    block for it (its inputs bus items only), every block keeping its slot, the extra in a free one, the bus
    patched for its inputs (the take-over of an era change: adopt_bus, rework_old). Returns the block to build
    (Factory._slot_design builds it), or None: no live plan, the item already planned, no slot or no design
    (then the factory goes free-form outside the zones, as before).
    Expansion in place only: the extra never takes a slot a block, copy, claim or site holds, and a plan that would
    tear anything up (extra_conflicts, replan_breaks) is not opened. With no general slot free, or with the plan
    clashing, the spine grows past its end once (grow_for_extra) and the extra is planned into the new slot; still
    no luck: free-form. Mall blocks come this way (mall.py; run 20261130-150303)."""
    if not ENABLED or not z.opened or item in z.planned_items():
        return None
    if not z.general_slots() and f"extra-{item}#0" not in (z.__dict__.get("fixed") or {}):
        now0 = crew._minute() if hasattr(crew, "_minute") else 0.0
        if not grow_for_extra(crew, z, item, now0) or not z.general_slots():
            return None
    cur = z.current
    nxt = cur + 1
    plans = z.__dict__.setdefault("plans", {})
    now = crew._minute() if hasattr(crew, "_minute") else 0.0

    def drop() -> None:
        plans.pop(nxt, None)
        z._seg = {k: v for k, v in z._seg.items() if k[0] != nxt}

    grown, avoid = False, set()
    while True:
        plans[nxt] = {"era": z.era_of(cur), "extras": {**z.extras_of(cur), item: round(float(per_min), 1)},
                      **({"avoid": sorted(avoid)} if avoid else {})}
        try:
            w = crew.w
            think = getattr(w, "think", None)
            seg = think(f"planning the zones again with a {item} block", z.segment, nxt) if think is not None \
                else z.segment(nxt)
        except Exception as exc:  # noqa: BLE001
            crew.log(f"[zones] no {item} block for the zones ({type(exc).__name__}: {str(exc)[:100]}): free-form")
            drop()
            return None
        blk = next((b for b in seg.blocks if b.product == item and b.ok and not b.growth), None)
        bad = list(seg.problems) + [b.key for b in seg.blocks if not b.ok and not b.growth]
        if blk is None or bad:
            crew.log(f"[zones] no {item} block fits the zones ({(bad or ['no design'])[0][:120]}): free-form")
            drop()
            return None
        clash = extra_conflicts(crew, z, cur, seg, blk)
        if not clash:
            break
        drop()
        before = {s.id for s in z.slots}
        if not grown and grow_for_extra(crew, z, item, now):      # a fresh slot past the spine's end, then again
            grown = True
            avoid = before                                         # the extra goes into the new slot only
            continue
        # an extra is an expansion: beside what stands, or not at all (then free-form)
        crew.log(f"[zones] no {item} block in the zones without moving what stands ({clash[0][:140]}): free-form")
        z.warnings.append(f"{item} extra refused: {clash[0][:120]}")
        return None
    z.open_segment(nxt, crew.w, seg.kit, minute=now, log=crew.log)
    propose_bus(crew, nxt, f"a {item} block joined the zones")
    crew.log(f"[zones] {item} joins the zones as {blk.key} in {blk.slot.id}, fed by the bus")
    return blk


def extra_conflicts(crew, z, cur: int, seg: Segment, blk: SegBlock) -> list[str]:
    """What a plan with an extra block would disturb (empty: nothing): the extra's slot holds a built site, a claim
    or a block of the live plan (originals and copies, planned or built), and whatever the take-over would tear up
    (replan_breaks: built blocks rebuilt or dropped, laid bus pieces no longer planned). Run 20261130-150303,
    minute ~222: a transport-belt extra went into reserve-1 over the built gear copy, reworked it and the circuit
    copy, and the re-laid bus picked up ~120 poles."""
    out = []
    prev = z.segment(cur)
    live = {b.slot.id: b.key for b in prev.blocks if b.ok}
    stood = {(s.params or {}).get("slot"): s.id for s in crew.base.sites if (s.params or {}).get("slot")}
    claimed = z.__dict__.get("claimed") or {}
    sid = blk.slot.id
    if sid in live:
        out.append(f"{sid} is {live[sid]}'s slot")
    if sid in stood:
        out.append(f"site {stood[sid]} stands in {sid}")
    if sid in claimed:
        out.append(f"{sid} is claimed by a {claimed[sid].get('item')} factory")
    return out + replan_breaks(crew, z, cur, seg)


EXTRA_GROW_SLOTS = 1      # general slots one growth for an extra block adds


def grow_for_extra(crew, z, item: str, now: float) -> str:
    """No general slot is free for an extra block (a mall block for belts, inserters...: run 20261130-150303
    hand-crafted 315 belts in one go): the spine grows past its end for EXTRA_GROW_SLOTS more reserve slots, the
    way ensure_room grows it before an era (Zones.plan_more / apply_more: nothing built moves, the slots already
    planned keep their blocks). Tried once per RETRY_MIN, whatever the item. Returns a note ("" when it did not
    grow: then the factory goes free-form as before)."""
    tried = z.__dict__.setdefault("extend_tried", {})
    if now - tried.get("extra", -1e9) < RETRY_MIN:
        return ""
    tried["extra"] = now
    w = crew.w
    try:
        survey(w, crew.base)
    except Exception:  # noqa: BLE001 - plan on what is seen
        pass
    try:
        snap = z.snapshot(w, crew.base)
        snap["yard"] = z.yard or snap["yard"]
        think = getattr(w, "think", None)
        args = (snap, 0, EXTRA_GROW_SLOTS)
        spine, slots = think(f"growing the spine for a {item} block", z.plan_more, *args) if think is not None \
            else z.plan_more(*args)
    except Exception as exc:  # noqa: BLE001 - the zones are an aid: no growth, the factory goes free-form
        crew.log(f"[zones] the spine could not grow for a {item} block ({type(exc).__name__}: {str(exc)[:100]})")
        return ""
    slots = [s for s in slots if s.zone == "reserve"]
    n = z.apply_more(spine, slots, log=crew.log) if slots else 0
    if not n:
        crew.log(f"[zones] no general slot is free for a {item} block and the spine cannot grow past its end "
                 "(land taken): free-form")
        z.warnings.append(f"no general slot for {item}: the spine cannot grow")
        return ""
    return f"zones: the spine grew {n} slot(s) for a {item} block"


EXPAND_MAX = 6            # reserve slots one expand_slots order adds at most


def free_spares(z) -> list:
    """Reserve slots on the spine nothing holds: no live block (copies included), no claim, no growth block."""
    return z.general_slots() if z.opened else sorted(
        (s for s in z.slots if s.zone == "reserve" and s.corridor == "spine"
         and s.id not in (z.__dict__.get("claimed") or {})), key=lambda s: s.order)


def expand_slots(crew, z, count: int = 2, why: str = "", now: float | None = None) -> str:
    """{"do": "expand_slots", "count": n}: the spine grows past its end for n more reserve slots (Zones.plan_more /
    apply_more: nothing built moves, every planned slot keeps its block). Any decider may order it when it wants
    room for factories the floorplan has no slot for; the zones order it themselves when fewer than SPARE_SLOTS
    spares are left (spares_check). At most EXPAND_MAX slots an order, one order per RETRY_MIN. Raises BuildError
    when the spine cannot grow (land taken, or at MAX_SPINE)."""
    from .modules import BuildError
    if not ENABLED or not z.reserved or "spine" not in z.corridors:
        raise BuildError("no floorplan to expand (zones off or nothing reserved)")
    now = crew._minute() if now is None else now
    tried = z.__dict__.setdefault("extend_tried", {})
    if now - tried.get("expand", -1e9) < RETRY_MIN:
        raise BuildError(f"the spine was grown {now - tried['expand']:.0f} min ago; again after {RETRY_MIN:.0f} min")
    tried["expand"] = now
    count = max(1, min(EXPAND_MAX, int(count or 2)))
    w = crew.w
    try:
        survey(w, crew.base)
    except Exception:  # noqa: BLE001 - plan on what is seen
        pass
    snap = z.snapshot(w, crew.base)
    snap["yard"] = z.yard or snap["yard"]
    think = getattr(w, "think", None)
    spine, slots = think(f"growing the spine for {count} more slots", z.plan_more, snap, 0, count) \
        if think is not None else z.plan_more(snap, 0, count)
    slots = [s for s in slots if s.zone == "reserve"]
    n = z.apply_more(spine, slots, log=crew.log) if slots else 0
    if not n:
        z.warnings.append("expand_slots: the spine cannot grow past its end")
        raise BuildError("the spine cannot grow past its end (the land ahead is taken or it is at its longest)")
    z._seg = {k: v for k, v in z._seg.items() if k[0] in z.opened}
    msg = f"the spine grew {n} reserve slot(s) ({', '.join(s.id for s in slots[:n])})" + (f": {why}" if why else "")
    crew.log(f"[zones] {msg}")
    return msg


def spares_check(crew, z, now: float) -> str:
    """Fewer than SPARE_SLOTS free reserve slots left: the zones ask for more (an expand_slots goal), so a factory
    nobody planned (or a copy) always has a slot to go to. Asked at most once per RETRY_MIN."""
    if not ENABLED or not z.reserved or not z.opened or not z.__dict__.get("linear"):
        return ""
    if len(free_spares(z)) >= SPARE_SLOTS:
        return ""
    asked = z.__dict__.setdefault("grow_asked", {})
    if now - asked.get("expand", -1e9) < RETRY_MIN:
        return ""
    goal = {"do": "expand_slots", "count": SPARE_SLOTS,
            "reflex": f"zones: {len(free_spares(z))} spare slot(s) left on the spine: it grows for {SPARE_SLOTS} more"}
    if _propose(crew, goal):
        asked["expand"] = now
        return f"zones: spare slots low, the spine grows ({SPARE_SLOTS} more queued)"
    return ""


def grow_check(crew, z, now: float) -> str:
    """A built slot block that has run flat out for GROW_FLAT_MIN grows, in this order:
    1. in place: more machines inside its own slot while it has room (a {"do": "grow", "site": id} goal, which
       any decider may also order: Crew.grow -> grow_in_place). Science blocks too: their extra packs go onto the
       same line the labs take;
    2. its planned copy: a factory goal for its item (Factory._slot_design puts it in the copy's spare slot, the
       bus taps come with it). Never for science (GROWTH_SKIP: no copies are planned);
    3. faster machines in its slot (upgrade.py).
    Returns a note."""
    watch = z.__dict__.setdefault("grow_watch", {})       # block key -> minute first seen flat out
    asked = z.__dict__.setdefault("grow_asked", {})       # growth key -> minute its goal was proposed
    sites = {s.params.get("segment_block"): s for s in crew.base.sites if (s.params or {}).get("segment_block")}
    notes = []
    for n in z.live():                           # (a segment without planned copies still grows by upgrades)
        seg = z.segment(n)
        for b in seg.blocks:
            if b.growth or not b.ok or not z.is_built(b) or b.spec.kind != "make":
                continue
            site = sites.get(b.key)
            if site is None:
                continue
            target = block_target(z, b)
            if target > 1.05 * float(b.spec.per_s):
                # linear growth: the era wants more of it than it was built for, so it grows toward that rate
                # now (each step at most 1.5x), not after GROW_FLAT_MIN flat out
                since = now - GROW_FLAT_MIN
                repeat = GROW_TARGET_REPEAT_MIN
                why = (f"this era wants {target * 60:.1f}/min, it makes {float(b.spec.per_s) * 60:.1f}/min")
            else:
                flat = _flat_out(site)
                if flat is None:
                    continue
                st = ((getattr(crew.w, "stats", None) or {}).get("items") or {}).get(str(site.params.get("item"))) or {}
                if str(site.params.get("item")).endswith("science-pack") and st and not st.get("used_per_min"):
                    flat = False                          # no research takes these packs yet (stream 1204: purple)
                if not flat:
                    watch.pop(b.key, None)
                    continue
                since = watch.setdefault(b.key, now)
                if now - since < GROW_FLAT_MIN:
                    continue
                repeat = GROW_REPEAT_MIN
                why = f"has run flat out for {now - since:.0f} min"
            how, copy = _growth_way(crew, z, seg, b, site)
            if how is None:
                continue
            ask_key = {"in_place": f"in-place:{b.key}:{round(float(b.spec.per_s), 4)}",
                       "copy": copy.key if copy is not None else "", "upgrade": f"upgrade:{site.id}"}[how]
            if ask_key in asked and now - asked[ask_key] < repeat:
                continue
            if how == "in_place":
                plan = in_place_plan(z, b)
                where = (f"more machines in its slot {b.slot.id} ({b.spec.per_s * 60:.1f} -> "
                         f"{plan.per_s * 60:.1f}/min)")
                goal = {"do": "grow", "site": site.id,
                        "reflex": f"zones: {b.key} {why}: {where}"}
            elif how == "copy":
                rate = round(float(copy.spec.per_s) * 60, 1)
                goal = {"do": "build", "module": "factory", "item": b.product, "per_minute": rate,
                        "reflex": f"zones: {b.key} {why}: its copy in "
                                  f"{copy.slot.id} goes up"}
                where = f"the copy goes into {copy.slot.id}"
            else:
                goal = {"do": "upgrade", "site": site.id,
                        "reflex": f"zones: {b.key} {why}: faster machines "
                                  "in its slot"}
                where = f"faster machines in site {site.id}"
            if _propose(crew, goal):
                asked[ask_key] = now
                notes.append(f"zones: more {b.product} ({b.key} {why}; {where})")
                crew.log(f"[zones] growing {b.key}: {why}, {where}")
    return "; ".join(notes)


def block_target(z, b) -> float:
    """The rate (a second) the live era wants of a built block that stands as an earlier era built it (linear
    growth: design_segment keeps it and names the era's rate); 0 when it has none."""
    st = z.opened.get(b.n) or {}
    t = (st.get("targets") or {}).get(b.key)
    if t is None:
        try:
            t = (z.segment(b.n).__dict__.get("targets") or {}).get(b.key)
        except Exception:  # noqa: BLE001 - no plan at hand: no target
            t = None
    return float(t or 0.0)


def _growth_way(crew, z, seg, b, site):
    """How a flat-out block grows next: ("in_place", None) while its slot has room for more of its machines,
    ("copy", copy) when its planned copy is not built yet, ("upgrade", None) when faster machines are unlocked,
    else (None, None)."""
    if in_place_plan(z, b) is not None:
        return "in_place", None
    copy = next((c for c in seg.blocks if c.growth and c.ok and c.spec.id == b.spec.id and not z.is_built(c)), None)
    if copy is not None:
        return "copy", copy
    from . import upgrade
    if upgrade.candidates(crew, site):
        return "upgrade", None
    return None, None


def in_place_plan(z, b: SegBlock):
    """The block grown in place (slot_grow.GrowPlan), or None: growth in place is off, the block is a labs block
    or a planned copy, its slot has no room for more of its machines, or the grown block would take more of a bus
    item than one belt carries (all the segment's planned blocks counted; design_bus keeps one line per spine
    half). Worked out once per block and rate (transient: Zones.__getstate__ drops it)."""
    if not GROW_IN_PLACE or b is None or not b.ok or b.growth or b.spec.kind != "make":
        return None
    cache = z.__dict__.setdefault("_grow_plans", {})
    key = (b.key, b.slot.id, round(float(b.spec.per_s), 6))
    if key in cache:
        return cache[key]
    from . import slot_grow
    plan = None
    try:
        seg = z.segment(b.n)
        from atlas.plan.data import game
        cap = 2 * game().lane_rate(seg.kit.belt)
        others = [o for o in seg.blocks if o.ok and not o.growth and o.key != b.key]

        def fits(spec, f) -> bool:
            return all(v + sum(float(o.spec.bus_in.get(item, 0.0)) for o in others) <= cap + 1e-9
                       for item, v in spec.bus_in.items() if item != spec.product)

        plan = slot_grow.extend(b.wd.design, b.spec, seg.kit, slot_tiles=set(b.slot.tiles), to_world=b.wd.tile,
                                fits=fits)
    except Exception:  # noqa: BLE001 - growth in place is an aid: any trouble and the block grows the old ways
        plan = None
    cache[key] = plan
    return plan


def _grown_block(b: SegBlock, design, per_s: float) -> SegBlock:
    """The block with a grown design put in (a new SegBlock): its spec at the grown rate (bus_in scaled: the
    head's demand), its ports' rates from the grown design (the same ports, larger rates)."""
    from dataclasses import replace
    f = per_s / max(float(b.spec.per_s), 1e-12)
    rates = {(p.io, p.x): p.rate for p in design.ports}
    ports = []
    for pt in b.ports:
        r = rates.get((pt["io"], pt["x"]))
        ports.append({**pt, "rate": r.get(pt["item"], pt["rate"])} if r is not None else dict(pt))
    out = replace(b, spec=b.spec.at(1.0 / f) if abs(f - 1.0) > 1e-9 else b.spec,
                  wd=design.to_world(b.slot.rect, b.slot.side), ports=ports)
    out.__dict__["grown_per_s"] = per_s
    return out


def _site_tier(name: str, have: set) -> str:
    """The fastest successor of a machine or inserter that already stands in the site (an upgraded slot factory
    grows with the machines it has now), else the design's own."""
    from .upgrade import SUCCESSOR
    out, nxt = name, SUCCESSOR.get(name)
    while nxt:
        if nxt in have:
            out = nxt
        nxt = SUCCESSOR.get(nxt)
    return out


def growth_steps(site, b: SegBlock, plan) -> list:
    """The added entities of a grown design as atlas build steps in world coordinates, in walking order."""
    from dataclasses import replace
    from atlas.build.compile import step_of, walking_order
    wd = plan.design.to_world(b.slot.rect, b.slot.side)
    steps = [step_of(e.name, e.kind, [wd.tile(t) for t in e.tiles], wd.direction(e.dir), e.recipe, group="make")
             for e in plan.added]
    have = {e[0] for e in (getattr(site, "entities", None) or [])}
    out = []
    for st in walking_order(steps):
        name = _site_tier(st.name, have)
        out.append(replace(st, name=name) if name != st.name else st)
    return out


def grow_in_place(crew, site_id) -> str:
    """A built slot block gets more machines inside its own slot (in_place_plan): only the added buildings are
    placed, recorded on its site, refused ones kept as gaps (Crew.repair). Then the grown design stands in the
    plan (Zones.record_growth): the site's rate and port rates, the bus head's demand and the feeders' goals all
    see the larger block. Nothing that stands is touched. Raises BuildError when it cannot grow (then the old
    ways: a copy, faster machines)."""
    from .world import BuildError
    z = crew.zones
    site = crew.base.get(site_id)
    if site is None:
        raise BuildError(f"there is no site {site_id}")
    blk = z.block_by_key((site.params or {}).get("segment_block")) if z is not None else None
    if blk is None or not z.is_built(blk):
        raise BuildError(f"site {site_id} is no built slot block of the live floorplan")
    plan = in_place_plan(z, blk)
    if plan is None:
        raise BuildError(f"{blk.key} in {blk.slot.id}: no room for more machines in its slot")
    w = crew.w
    steps = growth_steps(site, blk, plan)
    blocked, movable = getattr(w, "blocked", None), getattr(w, "movable", None) or set()
    if blocked is not None:
        taken = {tuple(t) for st in steps for t in st.tiles if blocked(tuple(t)) and tuple(t) not in movable}
        if taken:
            raise BuildError(f"{blk.key}: {len(taken)} tile(s) of its growth in {blk.slot.id} are taken, e.g. "
                             f"{sorted(taken)[0]}")
    kit: dict[str, int] = {}
    for st in steps:
        kit[st.name] = kit.get(st.name, 0) + 1
    crew.unlock_items(list(kit))
    make_for = getattr(crew, "make_for", None)
    (make_for or crew.make)(kit)
    old = float(blk.spec.per_s)
    doing = getattr(w, "doing", None)
    if doing is not None:
        doing(f"growing {blk.key} in place in {blk.slot.id}")
    prev = getattr(w, "recorder", None)
    w.recorder = site.entities
    try:
        placed, failed, gaps = place_steps(w, steps)
    finally:
        w.recorder = prev
    if not placed:
        raise BuildError(f"{blk.key}: none of its {len(steps)} added buildings could be placed"
                         + (f" (first: {failed[0][:120]})" if failed else ""))
    z.record_growth(blk, plan)
    f = plan.per_s / max(old, 1e-12)
    site.params["per_minute"] = round(float(site.params.get("per_minute") or old * 60) * f, 2)
    for pt in site.params.get("ports", []):
        if pt.get("per_minute"):
            pt["per_minute"] = round(float(pt["per_minute"]) * f, 2)
    site.poles = list(getattr(site, "poles", None) or []) + [tuple(st.tiles[0]) for st in steps if st.kind == "pole"]
    minute = crew._minute() if hasattr(crew, "_minute") else None
    site.params["grown"] = list(site.params.get("grown") or []) + [
        {"minute": minute, "per_minute": round(plan.per_s * 60, 1), "machines": dict(plan.machines)}]
    if gaps:
        from .gaps import record
        record(site, gaps)
    try:
        if bus_site(crew, blk.n) is not None:
            update_head(crew, blk.n)                 # the head's ports sized to the grown block at once
    except Exception:  # noqa: BLE001 - a stub crew: head_check sizes them later
        pass
    try:
        from . import viz
        viz.design_slot(z.block_by_key(blk.key) or blk)     # the overlay shows the grown design
    except Exception:  # noqa: BLE001
        pass
    added =", ".join(f"+{k} {r}" for r, k in sorted(plan.machines.items()))
    note = (f"{blk.key} grew in place in {blk.slot.id}: {added} ({old * 60:.1f} -> {plan.per_s * 60:.1f}/min), "
            f"{placed} building(s) placed" + (f", {len(failed)} failed (first: {failed[0][:100]})" if failed else ""))
    crew.log(f"[zones] {note}")
    if failed and placed < len(failed) * 2:
        raise BuildError(f"growth in place mostly failed: {note}")
    return note


CRUDE_LOOK = 40            # tiles looked at around the ground between the wells and the oil block


def crude_survey(world, z) -> None:
    """The land between the nearest wells and the oil block, looked at before its crude line is planned. Map
    757466790: the wells lay past a strip of unseen land, no line was found, and a free-form workshop took the crude."""
    stub = [t for c in z.corridors.values() if c.kind == "oil" for t in c.tiles]
    wells = known_wells(world)
    if not stub or not wells:
        return
    sc = (sum(t[0] for t in stub) / len(stub), sum(t[1] for t in stub) / len(stub))
    for well in sorted(wells, key=lambda t: math.dist(t, sc))[:1]:
        (x0, x1), (y0, y1) = (sorted((round(a), round(b))) for a, b in zip(well, sc))
        survey(world, None, centre=((x0 + x1) / 2, (y0 + y1) / 2),
               half=(x1 - x0) // 2 + CRUDE_LOOK, half_y=(y1 - y0) // 2 + CRUDE_LOOK)


def survey(world, base, half: int = 160, step: int = 40, centre=None, half_y: int | None = None) -> None:
    """Remote looks (no walking) over the land round the base, so the floorplan has ground to plan on. Points the
    level's observe range does not reach are skipped. The looks (radius 32) overlap: 64 apart they left a diamond of
    unseen land between every four, and a 40-wide spine never crossed one (the zones test, seed 626262: 107k tiles
    seen out to 200 tiles, yet every spine stopped after 1-2 cells)."""
    centre = centre or (base.centre if base is not None else None) or getattr(world, "pos", None)
    look = getattr(world, "observe", None)
    half_y = half if half_y is None else half_y
    if centre is None or look is None:
        return
    rng = float(getattr(world, "observe_range", 60)) - 2
    pos = getattr(world, "pos", centre)
    for dx in range(-half, half + 1, step):
        for dy in range(-half_y, half_y + 1, step):
            x, y = centre[0] + dx, centre[1] + dy
            if math.dist((x, y), pos) > rng:
                continue
            around = [(math.floor(x) + ox, math.floor(y) + oy) for ox in (-16, 0, 16) for oy in (-16, 0, 16)]
            if all(t in world.seen for t in around):
                continue
            try:
                look(32, x=x, y=y, include=["entities", "resources", "obstacles", "water"])
            except Exception:  # noqa: BLE001 - a refused look: plan on what is known
                continue


# ==================================================================== the segment bus, built
BUS_BUDGET_MIN = 30.0     # game minutes a bus goal may take (crew.GOAL_BUDGET_MIN["bus"])
HEAD_SHORT = 0.5          # a head port's sources give less than this share of its demand: plates first
HEAD_FULL = 0.9           # a fed head port whose belt brings less than this share of what the era takes is short
HEAD_USED = 0.6           # ... and it is not short while less than this share of what its belt can bring is made
HEAD_CHECK_MIN = 15.0     # game minutes between looks at what the head ports really get (after_build)
HEAD_ASK_MIN = 30.0       # the same head input's own plates are asked again at most this often
HEAD_DRILLS_MIN = 4       # the head's own field has at least this many drills
# The ore each head plate is smelted from: a field of it built while the head port is short gets its column beside
# the head (head_route). Bricks only once the bus carries them (a head port of stone-brick exists).
HEAD_ORE = {"iron-plate": "iron-ore", "copper-plate": "copper-ore", "stone-brick": "stone"}
HEAD_COLUMN_REACH = 12    # tiles (Manhattan) from a head column's foot to the head port's approach at most


RECIPE_MACHINES = ("chemical-plant", "oil-refinery")     # besides assemblers: their recipe set once they stand


def step_key(s) -> tuple:
    return (s.name, round(s.x * 2) / 2, round(s.y * 2) / 2)


def _already_there(w, s) -> bool:
    """Does this planned piece stand on the ground already (same name, place, direction, underground type)?"""
    from .gaps import stands
    try:
        d = w.observe(3, x=s.x, y=s.y, include=["entities"])
    except Exception:  # noqa: BLE001 - no look from here: not known to stand
        return False
    return stands(d.get("entities") or [], s.name, float(s.x), float(s.y), s.direction, s.belt_type)


def ug_hijack(r: dict, name: str, x: float, y: float, d: str, belt_type: str | None, ours: set) -> str | None:
    """Did this underground, once placed, take over another line's underground? The game pairs a new one with any
    in reach and may flip it to do so: it came out another type or way than asked, or pairs with one this job does
    not plan. Then the other line's pair is cut (eval green-d1de4b, minute 227: a bus exit put between the old bus's
    iron underground pair took its entrance, the old exit stood orphaned and iron stopped there; at 228-232 eight
    more came out flipped onto the line that fed red and green). None: it is as planned."""
    ent = (r.get("data") or {}).get("entity") or {}
    if not ent:
        return None
    if (belt_type and ent.get("belt_type") and ent["belt_type"] != belt_type) or             (ent.get("direction") and ent["direction"] != d):
        return (f"the game made it a{'n' if ent.get('belt_type') == 'input' else ''} {ent.get('belt_type')} facing "
                f"{ent.get('direction')} to pair with another line's underground: taken back up")
    pw = ent.get("pairs_with")
    if pw and (round(float(pw[0]) * 2) / 2, round(float(pw[1]) * 2) / 2) not in ours:
        return f"it paired with another line's underground at ({pw[0]}, {pw[1]}): taken back up"
    return None


def place_steps(w, steps, done: set | None = None, on_placed=None, make_way=None,
                own: set | None = None) -> tuple[int, list[str], list[dict]]:
    """Place atlas build steps one by one: (placed, failures, gaps). Steps whose key is in `done` are skipped
    (a resumed job) and every step placed is added to it. A building the game refuses is a gap (fab.build's
    format, so Crew.repair places it later); an assembler gets its recipe once it stands."""
    import automation_bot as ab
    from fab.build import _gap, _retry
    placed, failed, gaps = 0, [], []
    # the undergrounds this job plans (placed already or still to come): a new one may pair only with these
    ours = {(round(st.x * 2) / 2, round(st.y * 2) / 2) for st in steps if st.belt_type}
    ours |= {(k[1], k[2]) for k in (done or ()) if "underground" in str(k[0])}
    ours |= set(own or ())                       # the site's own undergrounds (a stale one comes up after)
    for s in steps:
        k = step_key(s)
        if done is not None and k in done:
            continue
        tiles = {tuple(t) for t in s.tiles}
        # an old segment's piece on these tiles comes up just now (put back if this one is refused)
        was = make_way(s) if make_way is not None else None
        try:
            if s.belt_type:                      # an underground: the API takes its belt type
                w.clear(tiles)
                w.near(s.x, s.y)
                if any(abs(w.pos[0] - t[0] - 0.5) < 1.2 and abs(w.pos[1] - t[1] - 0.5) < 1.2 for t in tiles):
                    w.step_out(tiles)
                r = _retry(w, tiles, lambda s=s: w.run.place(s.name, s.x, s.y, s.direction, s.belt_type))
                if not r.get("ok"):
                    raise ab.BuildError(f"place {s.name} at ({s.x}, {s.y}): {r.get('code')} {r.get('message', '')}")
                why = ug_hijack(r, s.name, s.x, s.y, s.direction, s.belt_type, ours)
                if why:
                    w.pickup(s.name, s.x, s.y, (r.get("data") or {}).get("entity", {}).get("direction") or s.direction)
                    raise ab.BuildError(f"place {s.name} at ({s.x}, {s.y}): {why}")
                w.used.update(tiles)
                w.inventory[s.name] = max(0, w.inventory.get(s.name, 0) - 1)
            else:
                w.place(s.name, s.x, s.y, s.direction, tiles)
        except ab.BuildError as exc:
            if not _already_there(w, s):
                failed.append(f"{s.name} at ({s.x}, {s.y}): {str(exc)[:120]}")
                gaps.append(_gap(s.name, s.x, s.y, s.direction, str(exc), recipe=s.recipe, type=s.belt_type))
                for e in was or ():
                    if e[0].endswith("transport-belt"):
                        try:
                            w.place(e[0], e[1], e[2], e[3], {(math.floor(e[1]), math.floor(e[2]))})
                        except ab.BuildError:
                            pass                 # the gap on record is repaired later
                continue
            # the very piece stands already (a repair put it there, or an earlier lay): it counts as placed. Run
            # 20261201-132334: a bus lay found its own underground in the way, called it a hole, and the deciders,
            # told the bus was cut there, picked the working piece up
        placed += 1
        if done is not None:
            done.add(k)
        if on_placed is not None:
            on_placed(s)
        if s.recipe and (s.name.startswith("assembling-machine") or s.name in RECIPE_MACHINES):
            r = w.run.set_recipe(s.x, s.y, s.recipe)
            if not r.get("ok"):
                failed.append(f"recipe {s.recipe} at ({s.x}, {s.y}): {r.get('code')}")
                gaps.append(_gap(s.name, s.x, s.y, s.direction, f"recipe: {r.get('code')}", recipe=s.recipe,
                                 placed=True))
    return placed, failed, gaps


def bus_site(crew, n: int, create: bool = False):
    """The site that records segment n's bus: what was placed (so a paused or failed bus goal resumes where it
    stopped), which item networks are laid, its gaps (Crew.repair), and the head ports trunks feed."""
    site = next((s for s in crew.base.of("bus") if s.params.get("segment") == n), None)
    if site is None and create:
        from .modules import Site
        sp = crew.zones.corridors["spine"]
        cx = sum(c[0] for c in sp.cells) / len(sp.cells) + sp.width / 2
        cy = sum(c[1] for c in sp.cells) / len(sp.cells) + sp.width / 2
        site = crew.base.add(Site("bus", {"segment": n, "laid": [], "placed": [], "ports": []}, (cx, cy)))
        try:
            site.built_minute = crew._minute()
        except Exception:  # noqa: BLE001
            pass
        site.note = f"segment {n} bus along the spine"
    return site


def laid_items(crew, n: int) -> set[str]:
    site = bus_site(crew, n)
    return set(site.params.get("laid") or ()) if site is not None else set()


def lay_bus(crew, n: int, items, extra=()) -> str:
    """Place the poles and the belt networks of `items` from segment n's planned bus (each item: its lines,
    transfers, taps and injections), skipping what already stands. Only the lines the open slots use: the caller
    passes their input items. Then the ports those lines tap are fed, and the head ports updated."""
    from collections import Counter
    z = crew.zones
    seg = z.segment(n)
    jobs = seg.jobs()
    if not jobs:
        return "segment has no bus"
    items = set(items) | oil_lines(crew, seg)
    # a segment that took over from the last one adopts its bus first, whichever goal lays it: a slot factory's
    # "bus first" made a second bus site for segment 2 on top of segment 1's live one (eval green-d1de4b: its
    # undergrounds paired into the old bus's pairs and cut copper and iron to every factory)
    adopted = adopt_bus(crew, n) if bus_site(crew, n) is None else ""
    site = bus_site(crew, n, create=True)
    laid = set(site.params.setdefault("laid", []))
    partial = set(site.params.setdefault("partial", []))      # in use, laid only as far as the standing blocks
    names = ["bus:poles"] + [f"bus:{i}" for i in sorted(items) if f"bus:{i}" in jobs]
    todo = [nm for nm in names if nm.split(":", 1)[1] not in laid or nm.split(":", 1)[1] in partial]
    msg = f"{adopted}; " if adopted else ""
    if todo:
        # a slot factory built before the labs has its output chest where its product's line injects: the chest
        # comes up first, and the factory puts it on the bus from now on
        switched = switch_to_bus(crew, n, {nm.split(":", 1)[1] for nm in todo} & z.onto_bus(n))
        if switched:
            msg = "; ".join(switched) + "; "
        done = {tuple(k) for k in site.params.setdefault("placed", [])}
        reach = bus_reach_items(z, seg, list(z.active_blocks(n, extra)) + list(extra))
        use = bus_use(crew, seg, list(z.active_blocks(n, extra)) + list(extra))
        short: set[str] = set()                  # networks laid only as far as the standing blocks need
        steps = []
        for nm in todo:
            item = nm.split(":", 1)[1]
            far = None if reach is None else (max(reach.values(), default=0) if item == "poles"
                                              else reach.get(item, -1))
            for s in jobs[nm]:
                if step_key(s) in done:
                    continue
                if use is not None and item != "poles":
                    if use.isdisjoint(tuple(t) for t in s.tiles):
                        short.add(nm)
                        continue
                elif far is not None and _step_along(seg, s) > far:
                    short.add(nm)
                    continue
                steps.append(s)
        # along the spine, every line at once: network by network the crew walked 170 tiles between a U-shaped spine's
        # legs for each few belts (eval purple-6; its whole bus: 25,000 tiles of walking, 4,900 in this order)
        steps.sort(key=lambda s: _walk_order(seg, s))
        steps = _skip_standing(crew, site, steps, done)
        kit = dict(Counter(s.name for s in steps))
        if kit:
            with crew.w.step("unlock"):
                crew.unlock_items(list(kit))
            with crew.w.step("make"):
                crew.make(kit)

        def rec(s) -> None:
            site.params["placed"].append(list(step_key(s)))
            site.entities.append((s.name, s.x, s.y, s.direction))
            if s.kind == "pole":
                site.poles.append(tuple(s.tiles[0]))

        crew.w.doing(f"laying segment {n}'s bus: {', '.join(nm[4:] for nm in todo)}")
        with crew.w.step("build"):
            own = {(round(float(e[1]) * 2) / 2, round(float(e[2]) * 2) / 2)
                   for e in list(site.entities) + list(site.params.get("stale_after") or []) if "underground" in e[0]}
            placed, failed, gaps = place_steps(crew.w, steps, done, rec, make_way=stale_make_way(crew, site),
                                               own=own)
        if gaps:
            from .gaps import record
            record(site, gaps)
        for nm in todo:                          # a network is laid once all of it stands or is a gap to repair
            item = nm.split(":", 1)[1]           # (laid in part: in use, finished as blocks further out go up)
            if item not in site.params["laid"]:
                site.params["laid"].append(item)
            if nm in short and item not in site.params["partial"]:
                site.params["partial"].append(item)
            elif nm not in short and item in site.params["partial"]:
                site.params["partial"].remove(item)
        z.laid_lines = set(z.__dict__.get("laid_lines") or ()) | set(site.params["laid"])
        msg += f"laid {placed} bus pieces ({', '.join(nm[4:] for nm in todo)})" + (
            f", {len(failed)} refused (gaps for repair; first: {failed[0][:100]})" if failed else "") + (
            f"; {', '.join(nm[4:] for nm in sorted(short))} only as far as the standing blocks" if short else "")
        if site.poles:
            try:
                msg += "; " + crew.connect(site)
            except Exception as exc:  # noqa: BLE001 - the poles stand; connecting is retried by the crew
                msg += f"; not connected yet ({str(exc)[:80]})"
    fed = feed_ports(crew, n)
    head = update_head(crew, n, extra)
    if fed:
        msg += f"; {fed} slot port(s) fed by bus taps"
    if head:
        msg += f"; head ports for {', '.join(head)}"
    return msg or "bus already laid"


def bus_use(crew, seg, blocks) -> set | None:
    """The tiles of a steady bus these blocks need (steady_bus.needed); None for a bus planned the old way."""
    if seg.bus is None or "tags" not in seg.bus.__dict__:
        return None
    from .steady_bus import needed
    owners = {f"{b.key}@{b.slot.id}" for b in blocks} | {f"head:{t.item}" for t in seg.head}
    return needed(seg.bus, owners | ({"corridor:oil"} if oil_built(crew) else set()))


BUS_STRETCH = (8, 10)     # tiles along and across the spine the crew lays every piece of before it steps on
BUS_PARTIAL = True        # a floorplan with a build order lays its bus only as far as the standing blocks need
BUS_REACH_PAST = 12       # tiles past the farthest standing block's port a partly laid bus line still runs


def _along_of(seg, t) -> int | None:
    """Tiles from the spine's start to this tile (None: not on the spine)."""
    from atlas.layout.bus import along
    runs = getattr(seg.bus, "runs", None) or [] if seg.bus is not None else []
    for r in runs:
        lo, hi = r.span()
        pos, lat = r.pos_lat((int(t[0]), int(t[1])))
        if 0 <= lat < r.w and lo <= pos <= hi:
            return along(runs, r.k, pos)
    return None


def _walk_order(seg, step) -> tuple[int, int]:
    """Where a bus step comes when the crew walks up the spine once, side to side."""
    stretch = _step_along(seg, step) // BUS_STRETCH[0]
    t = (int(step.tiles[0][0]), int(step.tiles[0][1]))
    lat = next((r.pos_lat(t)[1] for r in getattr(seg.bus, "runs", None) or [] if _on_run(r, t)), 0) // BUS_STRETCH[1]
    return stretch, -lat if stretch % 2 else lat


def _on_run(r, t) -> bool:
    lo, hi = r.span()
    pos, lat = r.pos_lat(t)
    return 0 <= lat < r.w and lo <= pos <= hi


def _step_along(seg, step) -> int:
    """How far along the spine a bus step stands (its nearest tile); 0 off the spine (always laid)."""
    best = None
    for t in getattr(step, "tiles", None) or []:
        g = _along_of(seg, t)
        if g is not None and (best is None or g < best):
            best = g
    return best if best is not None else 0


def bus_reach(z, seg, blocks) -> int | None:
    """How far along the spine the bus must reach for these blocks (their ports, BUS_REACH_PAST beyond the farthest),
    or None (lay every piece) on an older floorplan, or when a port is off the spine. Run 20261130-224114: the red
    science block's "bus first" laid the whole segment's poles and iron line, 972 pieces up a 13-cell spine for blocks
    that did not stand yet, and red science came 50 minutes after its goal started."""
    if not BUS_PARTIAL or not z.__dict__.get("order_v") or seg.bus is None:
        return None
    far = 0
    for b in blocks:
        for p in (b.ports or []):
            g = _along_of(seg, p["tile"])
            if g is None:
                return None
            far = max(far, g)
    return far + BUS_REACH_PAST


def _skip_standing(crew, site, steps, done: set) -> list:
    """The steps whose piece is not on the ground yet; the ones standing go onto the bus site's record (no kit, no
    placing). Run 20261201-132334: segment 3's bus, most of it standing from segment 1's, gathered 3171 belts and
    called 2249 standing pieces holes."""
    if len(steps) < 8:
        return steps
    from .gaps import look_tiles, stands
    try:
        ents, seen = look_tiles(crew, [(math.floor(s.x), math.floor(s.y)) for s in steps])
    except Exception:  # noqa: BLE001 - no look: place them all, a standing one counts as placed (place_steps)
        return steps
    out = []
    for s in steps:
        if (math.floor(s.x), math.floor(s.y)) in seen and stands(ents, s.name, float(s.x), float(s.y), s.direction,
                                                                 getattr(s, "belt_type", None)):
            k = step_key(s)
            done.add(k)
            site.params.setdefault("placed", []).append(list(k))
            site.entities.append((s.name, s.x, s.y, s.direction))
            if s.kind == "pole":
                site.poles.append(tuple(s.tiles[0]))
            continue
        out.append(s)
    return out


def bus_reach_items(z, seg, blocks) -> dict[str, int] | None:
    """Per bus item, how far along the spine its line must reach: BUS_REACH_PAST beyond the farthest port of a
    standing block that takes or gives that item (an item no standing block touches: not laid yet). None: lay every
    piece (an older floorplan, partial laying off, a port off the spine). Run 20261201-132334: the labs stand at the
    spine's far end, so one reach for all lines laid every plate, gear and circuit line the whole way (3171 belts)
    for blocks that did not stand."""
    if bus_reach(z, seg, blocks) is None:
        return None
    out: dict[str, int] = {}
    for b in blocks:
        for p in (b.ports or []):
            g = _along_of(seg, p["tile"])
            if g is None:
                return None
            item = p.get("item")
            if item:
                out[item] = max(out.get(item, 0), g + BUS_REACH_PAST)
    return out


def oil_built(crew) -> bool:
    return any(s.kind == "oil_zone" for s in getattr(getattr(crew, "base", None), "sites", None) or [])


def oil_lines(crew, seg) -> set[str]:
    """The lines the oil block takes off the bus at its terminals (coal), once it stands."""
    od = seg.__dict__.get("oil_demand") or {}
    return set(od) if od and oil_built(crew) else set()


def feed_ports(crew, n: int) -> int:
    """Every slot factory's input port on a laid line is fed by its tap: marked like a link's (port["fed"]), so
    the link step, relink, triage and the stale checks never belt into it. Returns how many were marked now."""
    laid = laid_items(crew, n)
    count = 0
    for s in crew.base.sites:
        if not s.params.get("segment_block"):
            continue
        for pt in s.params.get("ports", []):
            if pt.get("item") in laid and not pt.get("fed"):
                pt["fed"] = ["bus", pt["item"]]
                pt["bus_tap"] = True
                count += 1
    return count


def update_head(crew, n: int, extra=()) -> list[str]:
    """The bus site's head ports: one per plate line that is laid, sized to what the active slots (built, and the
    one being built) take. Existing port dicts are kept (a link that feeds one keeps its port)."""
    z = crew.zones
    seg = z.segment(n)
    site = bus_site(crew, n)
    if site is None:
        return []
    laid = set(site.params.get("laid") or ())
    want = seg.demand(z.active_blocks(n, extra))
    planned = seg.demand([b for b in seg.blocks if b.ok and not b.growth])
    if oil_lines(crew, seg):                   # the oil block's coal comes in at the head like the plates
        for k, v in (seg.__dict__.get("oil_demand") or {}).items():
            want[k] = want.get(k, 0.0) + v
            planned[k] = planned.get(k, 0.0) + v
    ports = site.params.setdefault("ports", [])
    have = {pt["item"]: pt for pt in ports}
    out = []
    for hp in seg.head_ports(z.corridors["spine"]):
        item = hp["item"]
        if item not in laid or item not in want:
            continue
        rate = round(want[item] * 60, 1)
        pt = have.get(item)
        if pt is None:
            pt = hp
            ports.append(hp)
        pt["per_minute"] = rate
        # what the whole era takes of it: the head's own supply is sized to this, ahead of the slots
        pt["planned_per_minute"] = round(max(want[item], planned.get(item, 0.0)) * 60, 1)
        out.append(item)
    return out


def head_want(pt) -> float:
    """A minute of the item the head port is for: what the era's blocks take (planned_per_minute), at least what
    the built ones do."""
    return max(float(pt.get("per_minute") or 0), float(pt.get("planned_per_minute") or 0))


def head_got(crew, pt) -> float:
    """A minute of the item the head port's belt really brings: 0 unfed; its chain's share when the chain's ports
    take more than its source gets (crew._budget, boosts and second trunks counted)."""
    if not pt.get("fed"):
        return 0.0
    want = float(pt.get("per_minute") or 0)
    gets = getattr(crew, "port_gets", None)
    if gets is not None and getattr(crew, "links", None) is not None:
        got = gets(pt)                                # inserters on the way counted (Crew.port_gets)
        return want if got is None else got
    links, budget, root_of = getattr(crew, "links", None), getattr(crew, "_budget", None), getattr(crew, "_coal_root",
                                                                                                    None)
    if not links or budget is None or root_of is None:
        return want                                   # fed by the bus or a stub crew: as booked
    end = tuple(pt.get("end") or ())
    ln = next((q for q in links if (q.get("port") is pt or tuple((q.get("port") or {}).get("end") or ()) == end)
               and q.get("boost_into") is None and q.get("kind") not in ("science", "trunk")), None)
    if ln is None:
        return want
    root = root_of(ln)
    load, supply = budget(pt["item"]).get(tuple(root) if root is not None else None) or [want, want]
    if load <= 0.5:
        return supply
    return want * min(1.0, supply / load)


def head_plates_goal(crew, pt, short: float) -> dict | None:
    """The head's own plates: a field of the ore (a dense one near the base when its patches have room, else the
    nearest big patch) sized to `short`, its smelting column beside the bus head (column_near), so its plate line
    is a short belt into the head port, not whatever another line has left over. Run 4f7178: the head's iron came
    from one 37.5/min mine for 350 game minutes while the bus took 130/min. None for an item that is no plate."""
    ore = (getattr(crew, "PLATE_ORE", None) or {}).get(pt.get("item"))
    if ore is None:
        return None
    from .outposts import DRILL_PER_MIN, belt_drills
    unlocked = getattr(getattr(crew, "kn", None), "unlocked", None)
    cap = belt_drills(unlocked) if unlocked is not None else 27
    drills = max(HEAD_DRILLS_MIN, min(cap, math.ceil(short / DRILL_PER_MIN) + 1))
    goal = None
    try:
        from .supply import near_field
        full = getattr(crew, "patch_full", lambda r: False)
        goal = near_field(crew, ore, short, "furnace") if not full(ore) else None
    except Exception:  # noqa: BLE001 - a stub crew: the plain outpost
        goal = None
    if goal is None:
        goal = {"do": "build", "module": "outpost", "resource": ore, "count": drills, "near_first": True}
    goal = dict(goal)
    goal["count"] = max(int(goal.get("count") or 0), drills) if not goal.get("near_base") else goal["count"]
    goal["column_near"] = list(pt.get("approach") or pt.get("end"))
    goal["for_head"] = pt["item"]
    return goal


def head_ports_of(crew) -> list[tuple]:
    """(bus site, head port) of every live segment's bus."""
    z = getattr(crew, "zones", None)
    if not ENABLED or z is None or getattr(crew, "base", None) is None:
        return []
    out = []
    for n in z.live():
        site = bus_site(crew, n)
        for pt in (site.params.get("ports") or []) if site is not None else []:
            if pt.get("bus_head") and pt.get("item"):
                out.append((site, pt))
    return out


def head_port_for(crew, item: str):
    """(bus site, head port) for this plate, or None: no live bus takes it at its head."""
    return next(((s, pt) for s, pt in head_ports_of(crew) if pt["item"] == item), None)


def _line_linked(crew, col) -> bool:
    ln = col.params.get("line")
    if not ln:
        return False
    src = tuple(ln["source"])
    return bool(ln.get("taps")) or any(tuple(q.get("source") or ()) == src for q in getattr(crew, "links", None) or [])


def head_pending(crew, item: str) -> float:
    """Plates a minute already on their way to the head port of `item` that its belt does not bring yet: head
    columns (for_head) whose line no belt takes on yet, and head fields whose column or trunk is not done. So a
    second field is not routed to the head for a gap the first one already fills."""
    base = crew.base
    out = 0.0
    for col in base.of("smelter_column"):
        if col.params.get("for_head") != item or _line_linked(crew, col):
            continue
        ln = col.params.get("line") or {}
        rate = getattr(crew, "line_rate", None)
        try:
            out += float(rate(ln, col)) if rate is not None and ln else float(ln.get("rate") or 0.0)
        except Exception:  # noqa: BLE001 - a stub crew: as booked
            out += float(ln.get("rate") or 0.0)
    stone = 0.5 if item == "stone-brick" else 1.0
    for o in base.of("outpost"):
        if o.params.get("for_head") == item and o.params.get("trunk_to") is None:
            out += float(o.params.get("per_minute") or 0.0) * stone
    return out


def head_short(crew, pt) -> float:
    """A minute of plates the head port lacks: what the era takes, less what its belt brings and what is on its way."""
    want = head_want(pt)
    try:
        got = head_got(crew, pt)
    except Exception:  # noqa: BLE001 - a crew without belts: as booked
        got = want if pt.get("fed") else 0.0
    return want - got - head_pending(crew, pt["item"])


def head_route(crew, params: dict) -> str:
    """Before a field or outpost of a head plate's ore is built: while the floorplan's bus takes that plate at its
    head and the head port still wants more (head_short), the field is the head's: its smelting column goes
    beside the head port (column_near, for_head; head_auto marks it routed here, so the probe may fall back to
    today's placement when no column fits there). Its plates then go straight onto the bus over a few belts, not
    a long plate link from a column by the patch. Run 20261130-103306: 5 iron-ore trunks into 5 columns, and
    the plates into the bus head through 3 separate links. Returns a note ("" when nothing changed)."""
    from .outposts import PRODUCT, column_into
    r = params.get("resource")
    plate = PRODUCT.get(r)
    if plate is None or HEAD_ORE.get(plate) != r or column_into(params) != "furnace" \
            or params.get("column_near") is not None:
        return ""
    hit = head_port_for(crew, plate)
    if hit is None:
        return ""
    _, pt = hit
    short = head_short(crew, pt)
    if short <= 0.5:
        return ""
    params["column_near"] = list(pt.get("approach") or pt["end"])
    params["for_head"] = plate
    params["head_auto"] = True
    return f"its column goes beside the bus head ({plate}: {short:.0f}/min short there)"


def column_feed(crew, col) -> dict:
    """A smelting column and the ore that comes in: its furnaces and the outposts whose trunks reach it (a joined
    field's trunk runs into the first one's side)."""
    outs = [o for o in crew.base.of("outpost") if o.params.get("trunk_to") == col.id]
    return {"furnaces": int(col.params.get("count") or 0),
            "ore_from": [{"outpost": o.id, "resource": o.params.get("resource"),
                          "drills": int(o.params.get("count") or 0),
                          "ore_per_min": round(float(o.params.get("per_minute") or 0.0), 1),
                          **({"joined_trunk": True} if o.params.get("join_column") == col.id else {})}
                         for o in outs]}


def head_chain(crew, pt) -> list[dict]:
    """What fills a head port, as the chain ore patch -> trunk -> column -> head: every belt into the port (its own
    link and the belts fed into its side), each with its source site; a smelting column with the outposts whose
    trunks bring its ore. Head columns and head fields not belted in yet are listed too, with what is missing.
    Run 20261130-103306: the deciders saw "fed" and a rate, never which of 8 columns and 6 outposts it was."""
    links = getattr(crew, "links", None) or []
    end = tuple(pt.get("end") or ())
    own = [ln for ln in links if (ln.get("port") is pt or tuple((ln.get("port") or {}).get("end") or ()) == end)
           and ln.get("boost_into") is None and ln.get("kind") not in ("trunk", "science")]
    side = [ln for ln in links if any(ln.get("boost_into") is o for o in own)]
    root_of = getattr(crew, "_coal_root", None)
    site_of = getattr(crew, "_source_site", None)
    out, cols = [], set()
    for ln, how in [(q, "its own belt") for q in own] + [(q, "into its belt's side") for q in side]:
        root = tuple(ln.get("source") or ())
        try:
            root = tuple(root_of(ln) or root) if root_of is not None else root
            src = site_of(root, pt["item"]) if site_of is not None else None
        except Exception:  # noqa: BLE001 - a report line is never worth a crash
            src = None
        e = {"how": how, "from": ln.get("from") or list(root), "belts": ln.get("belts")}
        if src is not None:
            e.update({"site": src.id, "kind": src.kind})
            if src.kind == "smelter_column":
                e.update(column_feed(crew, src))
                cols.add(src.id)
        out.append(e)
    for col in crew.base.of("smelter_column"):
        if col.params.get("for_head") == pt["item"] and col.id not in cols:
            out.append({"how": "not belted into the head yet", "site": col.id, "kind": "smelter_column",
                        **column_feed(crew, col)})
    for o in crew.base.of("outpost"):
        if o.params.get("for_head") == pt["item"] and o.params.get("trunk_to") is None:
            out.append({"how": "its column or trunk is not done yet", "outpost": o.id,
                        "resource": o.params.get("resource"), "drills": int(o.params.get("count") or 0)})
    return out


WAIT_SHARE = 0.15         # an item is short once this share of the machines that take it stand without ingredients


def line_ends(bus) -> set[Tile]:
    """The free tiles the bus's lines end towards: a belt laid there later is fed by the line. Eval purple-1: the brick
    line ended towards (85, -147), a coal trunk crossed that tile, and bricks put out six sites' furnaces."""
    ahead = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}
    tiles = {t for e in bus.entities for t in e.tiles}
    return {(t[0] + ahead[e.dir][0], t[1] + ahead[e.dir][1]) for e in bus.entities
            if e.name.endswith(("belt", "splitter")) and e.kind != "ug-in" and e.dir in ahead for t in e.tiles} - tiles


def users_wait(crew, item: str) -> bool | None:
    """Do the slot factories that take this item off the bus stand without ingredients (last patrol's census)? None:
    none of them looked at yet. Ports book what a block could take flat out; a full factory takes less. Eval purple-1:
    copper "made 190, its ports want 523" while every cable machine was fed or full, and the crew spent 45 minutes on
    a copper field 320 tiles out."""
    z = getattr(crew, "zones", None)
    if z is None or not hasattr(z, "live"):
        return None
    sites = {(s.params or {}).get("segment_block"): s for s in crew.base.sites}
    waits = total = 0
    for n in z.live():
        for b in z.segment(n).blocks:
            if item not in (getattr(b.spec, "bus_in", None) or {}) or b.key not in sites:
                continue
            for name, c in (getattr(sites[b.key], "census", None) or {}).items():
                if "assembling-machine" in name:
                    total += sum(int(v) for v in c.values())
                    waits += sum(int(c.get(k, 0)) for k in ("item_ingredient_shortage", "no_ingredients"))
    return waits >= WAIT_SHARE * total if total else None


def backs_up(crew, item: str, got: float) -> bool:
    """The whole base makes well under what this one belt can bring: the plates stand on it unused, and more of them
    would too. Eval steady-bus-11, map 828074920: copper's lines stood full (35 made a minute, 244 could come), and
    the crew left for a far copper field instead of building the engines blue science waited for."""
    if users_wait(crew, item) is False:
        return True
    made = (((getattr(getattr(crew, "w", None), "stats", None) or {}).get("items") or {}).get(item) or {}).get("made_per_min")
    return made is not None and made < HEAD_USED * got


def field_not_needed(crew, item: str) -> str | None:
    """Why a field queued for the bus head is not built after all (asked as it is about to start), or None."""
    if item == "steel-plate":
        dry = next((c for c in crew.base.of("smelter_column") if c.params.get("resource") == "iron-plate" and any(
            pt.get("item") == "iron-plate" and not pt.get("fed") for pt in c.params.get("ports") or [])), None)
        if dry is not None:                           # stream run 1204, minute 354: a second column of 12
            return f"steel column site {dry.id} waits for iron: another one would too"
    found = head_port_for(crew, item)
    if found is None or not found[1].get("fed"):
        return None
    got = head_got(crew, found[1])
    return (f"{item} stands unused on the belts to the bus head: no new field for it"
            if backs_up(crew, item, got) else None)


def cable_not_needed(crew, goal: dict) -> str | None:
    """Why a copper cable factory is not built after all, or None: every slot block makes its own, and nothing that
    stands takes it by belt. Eval purple-1: two of them, queued before the blocks stood, took 20 minutes."""
    if goal.get("module") != "factory" or goal.get("item") != "copper-cable" or not getattr(crew, "zones", None)             or not crew.zones.live() or any(pt.get("item") == "copper-cable" and not pt.get("fed")
                                            for _, pt in crew.item_ports()):
        return None
    return "every block makes its own copper cable and no standing machine takes it by belt"


def head_supply(crew, n: int, now: float | None = None) -> str:
    """Plates into the head. Every head port, fed or not, is weighed by what its belt really brings (head_got)
    against what the blocks that stand take; one short of HEAD_FULL gets, sized to what the era takes (head_want):
    - its own plates when the spare sources cannot cover the gap (head_plates_goal: a field whose column stands
      beside the head; once a HEAD_ASK_MIN), and
    - a trunk goal: an unfed port's first feed, a fed one's second belt joined from the side (crew.trunk ->
      _second_trunk); the boost step also feeds the new column's line in by itself."""
    site = bus_site(crew, n)
    if site is None:
        return ""
    z = crew.zones
    if now is None:
        now = crew._minute() if hasattr(crew, "_minute") else 0.0
    asked = z.__dict__.setdefault("head_asked", {})
    notes = []
    for pt in site.params.get("ports", []):
        if not pt.get("item"):
            continue
        item, want = pt["item"], head_want(pt)
        try:
            got = head_got(crew, pt)
        except Exception:  # noqa: BLE001 - a crew without belts: as booked
            got = want if pt.get("fed") else 0.0
        # only blocks that stand eat plates: more comes as they go up. Eval steady-bus-3, map 828074920: four more
        # fields (40 game minutes) for blocks not built yet, while the plates backed up and green science waited
        if pt.get("fed") and (got >= HEAD_FULL * float(pt.get("per_minute") or want) or backs_up(crew, item, got)):
            continue
        try:
            short = want - got - head_pending(crew, item)       # a head column on its way fills part of it
        except Exception:  # noqa: BLE001 - a stub crew
            short = want - got
        try:
            spare = crew.spare_rate(item, lines=True) if item == "steel-plate" else crew.spare_rate(item)
        except Exception:  # noqa: BLE001 - a stub crew
            spare = want
        if spare < short and now - asked.get(item, -1e9) >= HEAD_ASK_MIN:
            goal = head_plates_goal(crew, pt, short - spare)
            if goal is None and item not in getattr(crew, "PLATE_ORE", {"iron-plate": 1, "copper-plate": 1}):
                # steel, plastic, sulfur...: a producer sized to the gap, again whenever the head runs short (not
                # only once when the era opened: runs 1127-1610 and 1130-1033 never made sulfur after the first
                # workshop failed). Run review, docs/blue-science-stall-analysis.md, bottleneck 2
                goal = input_goal(item, short - spare,
                                  f"zones: the bus head takes {want:.0f} {item}/min and gets {got:.0f}; the spare "
                                  f"sources have {spare:.0f}: more is made", crew)
                if goal is not None:
                    from .agenda import agenda_of
                    try:
                        ok, _ = agenda_of(crew).propose(crew, goal, who="zones")
                    except Exception:  # noqa: BLE001 - a crew without an agenda
                        ok = False
                    if ok:
                        asked[item] = now
                        notes.append(f"more {item} queued for the head ({short - spare:.0f}/min short)")
                    goal = None
            if goal is not None:
                goal["reflex"] = (f"zones: the bus head takes {want:.0f} {item}/min and gets {got:.0f}; the spare "
                                  f"sources have {spare:.0f}: its own field, its column beside the head")
                if _propose_front(crew, goal):
                    asked[item] = now
                    notes.append(f"the head's own {item} queued ({goal['resource']}, {goal['count']} drills)")
        if propose_trunk(crew, site, item):
            notes.append(f"{'second ' if pt.get('fed') else ''}trunk of {item} into the bus head queued")
    return "; ".join(notes)


def _propose_front(crew, goal: dict) -> bool:
    try:
        from .agenda import agenda_of
        ok, _ = agenda_of(crew).propose(crew, goal, who="zones", front=True)
        return bool(ok)
    except Exception:  # noqa: BLE001 - a crew without an agenda: queue it plainly
        urgent = getattr(crew, "urgent", None)
        same = lambda g: {k: v for k, v in g.items() if k != "reflex"} == \
            {k: v for k, v in goal.items() if k != "reflex"} or \
            (goal.get("for_head") is not None and g.get("for_head") == goal.get("for_head"))
        if urgent is None or any(same(g) for g in urgent):
            return False
        urgent.append(goal)
        return True


def head_check(crew, z, now: float) -> str:
    """Every HEAD_CHECK_MIN: the live bus's head ports weighed again (head_supply). Before this they were looked at
    only when a bus goal ran, and a port counted as done once any belt fed it."""
    last = z.__dict__.get("head_checked")
    if last is not None and now - last < HEAD_CHECK_MIN:
        return ""
    z.head_checked = now
    notes = []
    for n in z.live():
        if bus_site(crew, n) is None:
            continue
        update_head(crew, n)
        h = head_supply(crew, n, now)
        if h:
            notes.append(h)
    return "; ".join(notes)


def _unlocked(crew) -> set:
    return set(getattr(getattr(crew, "kn", None), "unlocked", ()) or ())


def era_recipes_in(crew, era: int) -> bool:
    return era in OPEN_RECIPES and OPEN_RECIPES[era] <= _unlocked(crew)


def ensure_room(crew, z, era: int, now: float) -> str:
    """Before an era opens: when the floorplan holds fewer free spine slots than it needs, the spine grows past
    its end (Zones.plan_more / apply_more). Tried once per RETRY_MIN per era, only once the era's recipes are in.
    Returns a note, "" when nothing was needed or done."""
    if not era_recipes_in(crew, era):
        return ""
    w = crew.w
    kit = kit_for(w)
    have, need = z.room(era, kit)
    if have >= need:
        return ""
    tried = z.__dict__.setdefault("extend_tried", {})
    if now - tried.get(era, -1e9) < RETRY_MIN:
        return ""
    tried[era] = now
    try:
        survey(w, crew.base)
    except Exception:  # noqa: BLE001 - plan on what is seen
        pass
    snap = z.snapshot(w, crew.base)
    snap["yard"] = z.yard or snap["yard"]
    think = getattr(w, "think", None)
    args = (snap, need - have)
    spine, slots = think(f"growing the spine for era {era}", z.plan_more, *args) if think is not None \
        else z.plan_more(*args)
    n = z.apply_more(spine, slots, log=crew.log)
    if not n:
        crew.log(f"[zones] era {era} needs {need} spine slots, the floorplan has {have}, and the spine cannot grow "
                 "past its end (land taken)")
        z.warnings.append(f"era {era}: the spine cannot grow ({have}/{need} slots)")
        return ""
    return f"zones: the spine grew {n} slots for era {era}"


def waits_for_zone(crew, item: str) -> str | None:
    """Why a factory for `item` waits for a slot instead of going up free-form, or None (build it as asked): a
    later era than the live one plans it, that era's recipes are in, and it has waited less than ERA_WAIT_MAX."""
    z = getattr(crew, "zones", None)
    if not ENABLED or z is None or not z.reserved or not z.opened or not item:
        return None
    if z.slot_block(item) is not None:
        return None                                   # a slot is free for it now: Factory builds it there
    cur = z.era_of(z.current) if z.current else 0
    kit = kit_for(crew.w)
    era = next((e for e in sorted(SEGMENTS) if e > cur and
                any(sp.product == item for sp in segment_specs(e, kit))), None)
    if era is None:
        return None
    missing = sorted(OPEN_RECIPES.get(era, set()) - _unlocked(crew))
    if missing and item not in OPEN_RECIPES.get(era, ()):
        return None
    # one of the era's own recipes while the era's research is still coming in (advanced circuits researched
    # before blue science, or blue science asked for by a research goal before its own research is done): it
    # waits for its slot too, since the era opens once the rest is in. Run 20261130-150303: the advanced-circuit
    # factory (and its own cable and green-circuit feeders) went up outside the zones while era 2 waited on
    # chemical-science-pack, then the AMP-2 research goal built blue science, engines and pipes outside as well
    now = crew._minute() if hasattr(crew, "_minute") else 0.0
    # its own clock while research is still missing: an early wait that ran out (rail researched long before the
    # purple era) must not use up the wait the era's science gets once all its recipes are in
    key = f"{era}:{','.join(missing)}" if missing else era
    since = z.__dict__.setdefault("era_wait_since", {}).setdefault(key, now)
    if now - since > ERA_WAIT_MAX:
        return None                                   # it cannot open: free-form rather than nothing
    why = (f"the era opens once {', '.join(missing)} is researched" if missing else
           z.__dict__.get("era_wait") or "it opens after the next build")
    return (f"{item} waits for its slot in era {era} of the floorplan (waiting {now - since:.0f} of "
            f"{ERA_WAIT_MAX:.0f} min; {why})")


HEAD_FROM_WORKSHOP = ("sulfur", "plastic-bar", "battery", "processing-unit", "electric-engine-unit", "rocket-fuel",
                      "sulfuric-acid", "lubricant", "solid-fuel")


def try_open_next(crew) -> str:
    """Work the zones' after-build step now (the next era opens if it may): a factory goal that waits for its
    era's slot asks for it at once instead of after the next build."""
    from types import SimpleNamespace
    return after_build(crew, SimpleNamespace(kind="", electric=False, params={}, id=None))


STEEL_PER_FURNACE = 3.75   # steel a minute one stone furnace makes (supply.py)


def input_goal(item: str, per_min: float, why: str, crew=None) -> dict:
    """The goal that makes a head input outside the slots: the floorplan's oil block for plastic and sulfur when it
    fits (oil_zone.route_ok), else an oil workshop for fluid-made items, a smelter column on iron plates for steel
    (furnaces sized to the rate), a stone or coal mine, else a factory."""
    per_min = max(5.0, round(float(per_min), 1))
    if crew is not None and item in ("plastic-bar", "sulfur"):
        try:
            from . import oil_zone
            if oil_zone.route_ok(crew):        # into the oil slots, onto the bus at the oil corridor's terminals
                return oil_zone.goal(why)
        except Exception:  # noqa: BLE001 - the workshop as before
            pass
    if item == "coal":                         # the oil block's coal into the head: a coal mine (its chests)
        return {"do": "build", "module": "electric_mine", "resource": "coal", "count": 4, "into": "chest",
                "reflex": why}
    if item in HEAD_FROM_WORKSHOP:             # fluids in: the brain's oil workshops
        return {"do": "build", "module": "workshop", "item": item, "per_minute": per_min, "reflex": why}
    if item == "steel-plate":
        count = max(2, min(12, math.ceil(per_min / STEEL_PER_FURNACE)))
        # onto one belt: from a chest per furnace the head's belt got one furnace's 3.75 a minute while 12 stood full
        # (eval steady-bus-20, 828074920). The crew's own steel column keeps its chests
        return {"do": "build", "module": "smelter_column", "resource": "iron-plate", "count": count, "into": "line",
                "for_head": item, "reflex": why}
    if item in ("stone", "stone-brick"):       # a stone mine (into furnaces for bricks)
        return {"do": "build", "module": "electric_mine", "resource": "stone", "count": 4,
                "into": "furnace" if item == "stone-brick" else "chest", "reflex": why}
    return {"do": "build", "module": "factory", "item": item, "per_minute": per_min, "reflex": why}


def propose_inputs(crew, n: int, items) -> str:
    """Workshops (or factories) for head inputs of segment n that nothing makes yet, sized to what its blocks
    take, through the agenda."""
    z = crew.zones
    try:
        want = z.segment(n).demand(z.segment(n).blocks)
    except Exception:  # noqa: BLE001
        want = {}
    from . import build_order
    starved = science_starved(crew) if z.era_of(n) > FINAL_ERA else ""
    if starved:
        return f"head inputs wait: {starved} starves"
    out = []
    for item in items:
        if not build_order.allows(z, crew, item=item):
            out.append(f"{item} waits its turn in the build order")
            continue
        per_min = max(10.0, round(float(want.get(item, 0.0)) * 60, 1))
        why = f"zones: segment {n}'s head takes {item} and nothing makes it yet"
        goal = input_goal(item, per_min, why, crew)
        # first in line after the rule floor, like the head's trunks, which wait on it: at the back, late-f315's
        # battery, processing-unit and electric-engine workshops still waited 60 game min later (eval yellow-2)
        ok = _propose_front(crew, goal)
        out.append(f"{item} {'queued' if ok else 'not queued'}")
    return "head inputs: " + ", ".join(out)


def propose_trunk(crew, site, item: str) -> bool:
    goal = {"do": "trunk", "site": site.id, "item": item, "reflex": "zones: the bus head takes plates"}
    try:
        from .agenda import agenda_of
        # first in line after the rule floor's fuel and power: every slot factory on the bus waits on it (the
        # zones test, seed 737373: queued at the back, it was still waiting when another decider dropped it)
        ok, _ = agenda_of(crew).propose(crew, goal, who="zones", front=True)
        return ok
    except Exception:  # noqa: BLE001 - a crew without an agenda: queue it plainly
        urgent = getattr(crew, "urgent", None)
        if urgent is not None and not any(g.get("do") == "trunk" and g.get("site") == site.id
                                          and g.get("item") == item for g in urgent):
            urgent.append(goal)
            return True
        return False


def propose_bus(crew, n: int, why: str) -> bool:
    goal = {"do": "bus", "segment": n, "reflex": f"zones: {why}"}
    try:
        from .agenda import agenda_of
        ok, _ = agenda_of(crew).propose(crew, goal, who="zones")
        return ok
    except Exception:  # noqa: BLE001
        urgent = getattr(crew, "urgent", None)
        if urgent is not None and not any(g.get("do") == "bus" and g.get("segment") == n for g in urgent):
            urgent.append(goal)
            return True
        return False


def adopt_bus(crew, n: int) -> str:
    """Segment n took over from n-1: the old bus site becomes n's. Pieces n's bus no longer plans come up; the rest
    stay as placed (lay_bus skips them) and every network is laid again for n (only what is missing goes down)."""
    z = crew.zones
    old = (z.opened.get(n) or {}).get("from")
    if old is None or bus_site(crew, n) is not None:
        return ""
    site = bus_site(crew, old)
    seen = {n}
    while site is None and old is not None and old not in seen:
        # the segment before took over too but never laid its bus: the newest bus that stands is adopted (eval
        # green-d1de4b: segment 3 opened at minute 198 while segment 2's bus was never laid, and a fresh bus site
        # for 3 went down on top of segment 1's live one)
        seen.add(old)
        old = (z.opened.get(old) or {}).get("from")
        site = bus_site(crew, old) if old is not None else None
    if site is None:
        return ""
    steps = [st for job in z.segment(n).jobs().values() for st in job]
    keys = {step_key(st) for st in steps}
    # a piece on a tile n's bus reuses counts only if it faces the planned way (and is the planned underground
    # end): eval red-d1de4b kept segment 1's belts on tiles segment 2 turned another way, so red's copper tap stood
    # west instead of north, the lay skipped it as placed, and red and green never got copper again
    want = {step_key(st): (st.direction, getattr(st, "belt_type", None)) for st in steps
            if "belt" in st.name}
    wrong = set()
    for e in site.entities:
        k = (e[0], round(e[1] * 2) / 2, round(e[2] * 2) / 2)
        if k in want and len(e) > 3 and e[3] and e[3] != want[k][0]:
            wrong.add(k)
    placed = [tuple(k) for k in site.params.get("placed") or []]
    stale = [k for k in placed if k not in keys or k in wrong]
    staleset = set(stale)
    # make before break: no stale piece comes up here. Each one comes up only when one of n's pieces needs its tile,
    # right before that piece goes down (lay_bus: make_way), and the rest after the lay (take_up_stale), so the
    # standing blocks keep power and plates while n's bus goes down. Eval red-d1de4b took them up first: 12 game
    # minutes with no power at red and green, 25 with no bus; segment 2's bus reuses most of segment 1's tiles, so
    # "only the ones in the way" (the first try) still took up 10 poles and 400 belts before laying anything
    keep_ents, later = [], []
    for e in list(site.entities):
        k = (e[0], round(e[1] * 2) / 2, round(e[2] * 2) / 2)
        (later if k in staleset else keep_ents).append(e if k not in staleset else list(e))
    site.entities = keep_ents
    site.params["segment"] = n
    if "tags" in getattr(getattr(z.segment(n), "bus", None), "__dict__", {}):      # a steady bus: what is laid serves on, and n adds to it
        site.params["partial"] = list(site.params.get("laid") or [])
    else:
        site.params["laid"] = []
    site.params["placed"] = [list(k) for k in placed if k in keys and k not in wrong]
    site.params["stale_after"] = later
    site.params.pop("gaps", None)
    site.note = f"segment {n} bus along the spine (from segment {old}'s)"
    return f"segment {old}'s bus is segment {n}'s now: {len(later)} of its pieces come up as the new bus goes down" + (
        f" ({len(wrong)} faced the wrong way)" if wrong else "")


def _piece_tiles(e) -> list[tuple[int, int]]:
    """The tiles a recorded bus piece (name, x, y, direction) covers: a splitter two, side by side across its
    direction; anything else one."""
    x, y = float(e[1]), float(e[2])
    if e[0].endswith("splitter"):
        d = e[3] if len(e) > 3 else "north"
        if d in ("north", "south"):
            return [(math.floor(x - 0.5), math.floor(y)), (math.floor(x + 0.49), math.floor(y))]
        return [(math.floor(x), math.floor(y - 0.5)), (math.floor(x), math.floor(y + 0.49))]
    return [(math.floor(x), math.floor(y))]


def stale_make_way(crew, site):
    """A callback for place_steps: before a new bus piece goes down, the stale pieces (adopt_bus) on its tiles come
    up, just then. None when nothing is stale."""
    later = site.params.get("stale_after") or []
    if not later:
        return None
    at: dict = {}
    for e in later:
        for t in _piece_tiles(e):
            at.setdefault(t, []).append(e)

    def make_way(step) -> list:
        up = []
        for t in {tuple(t) for t in (getattr(step, "tiles", None) or [])}:
            for e in at.pop(t, []):
                if e not in later:
                    continue
                try:
                    if crew.w.pickup(e[0], e[1], e[2], e[3] if len(e) > 3 else "north"):
                        later.remove(e)
                        up.append(e)
                except Exception:  # noqa: BLE001 - it stays recorded; the place reports the tile as a gap
                    pass
        return up
    return make_way


def take_up_stale(crew, n: int) -> str:
    """After segment n's bus is laid: the old segment's pieces it no longer plans come up (adopt_bus kept those not
    in the way, so the standing blocks kept power and plates while the new bus went down)."""
    site = bus_site(crew, n)
    later = (site.params.get("stale_after") or []) if site is not None else []
    if not later:
        return ""
    w, up, keep = crew.w, 0, []
    for e in later:
        try:
            w.doing(f"taking up segment {n}'s stale bus piece {e[0]} at ({e[1]:.0f}, {e[2]:.0f})")
            if w.pickup(e[0], e[1], e[2], e[3] if len(e) > 3 else "north"):
                up += 1
                continue
        except Exception:  # noqa: BLE001 - a piece that will not come up stays recorded
            pass
        keep.append(tuple(e))
    site.params["stale_after"] = []
    site.entities.extend(keep)                    # what would not come up stays the bus site's own
    return f"{up} stale bus piece(s) taken up after the new lay" + (f", {len(keep)} would not come up" if keep else "")


def rework_old(crew, n: int) -> list[str]:
    """The blocks segment n reworks: each old slot site comes up, then its new design is queued (a factory goal,
    or the labs). Done once per block (the rework entry is marked)."""
    z = crew.zones
    st = z.opened.get(n) or {}
    notes = []
    for r in st.get("rework") or []:
        if r.get("done"):
            continue
        site = next((s for s in crew.base.sites if (s.params or {}).get("segment_block") == r["key"]
                     and (s.params or {}).get("slot") == r["slot"]), None)
        blk = next((b for b in z.segment(n).blocks if b.slot.id == r["slot"] and b.ok and not b.growth), None)
        if site is not None and blk is not None and not r.get("dropped") and blk.spec.kind != "labs" \
                and site.kind in ("factory", "workshop"):
            # a factory reworked in its slot: a replace that clears it first and puts it back as it was should the
            # new design fail (Crew._clear_and_build), run as its own goal after the bus is laid. Eval
            # blue-3682a2 took the only circuit block up inside the bus goal, the new design failed, and green
            # science ran dry for the rest of the game
            goal = {"do": "replace", "site": site.id, "clear_first": True, "override": True,
                    "with": {"do": "build", "module": "factory", "item": blk.product,
                             "per_minute": round(float(blk.spec.per_s) * 60, 1)},
                    "reflex": f"zones: segment {n} reworks {blk.key} in {blk.slot.id}"}
            # at the front: the new bus feeds the new design's ports, so the old block starves from the lay on (eval
            # blue-3682a2: the circuit rework waited 130 game minutes behind other goals while green stood dead)
            if _propose_front(crew, goal):
                r["done"] = True
                notes.append(f"{blk.key} rework queued first for {blk.slot.id} (the old block stands until then)")
            continue
        if site is not None and site.kind == "labs" and not r.get("dropped"):
            # the labs are reworked for the new era's pack lanes; until a new pack is made the old labs research
            # with what they have. Eval blue-3682a2 took them up at segment 2's bus goal, long before any blue: the
            # research stopped and red and green backed up to a halt. Tried again at the next bus goal
            new = {pt.get("item") for pt in (getattr(blk, "ports", None) or []) if pt.get("io") == "in"} if blk else set()
            packs = [p for p in ("chemical-science-pack", "production-science-pack", "utility-science-pack")
                     if not new or p in new]
            makes = getattr(crew, "makes", None)

            def made(p: str) -> bool:
                try:
                    return bool(makes(p))
                except Exception:  # noqa: BLE001 - a stub crew: not known to be made
                    return False
            if makes is not None and not any(made(p) for p in packs):
                notes.append(f"site {site.id} ({r['key']}) keeps its design until the new era's packs are made")
                continue
        if site is not None:
            try:
                crew.remove(site.id, force=True)
                notes.append(f"site {site.id} ({r['key']}) taken up for segment {n}'s design")
            except Exception as exc:  # noqa: BLE001 - tried again on the next bus goal
                notes.append(f"site {site.id} would not come up: {str(exc)[:80]}")
                continue
        r["done"] = True
        if r.get("dropped"):
            continue
        blk = next((b for b in z.segment(n).blocks if b.slot.id == r["slot"] and b.ok and not b.growth), None)
        if blk is None:
            continue
        if blk.spec.kind == "labs":
            goal = {"do": "build", "module": "research_station", "count": int(getattr(blk.spec, "labs", 0) or 8),
                    "reflex": f"zones: segment {n}'s labs ({blk.key}) go into {blk.slot.id}"}
        else:
            goal = {"do": "build", "module": "factory", "item": blk.product,
                    "per_minute": round(float(blk.spec.per_s) * 60, 1),
                    "reflex": f"zones: segment {n} reworks {blk.key} in {blk.slot.id}"}
        if _propose(crew, goal):
            notes.append(f"{blk.key} queued for {blk.slot.id}")
    return notes


def run_bus_goal(crew, goal: dict) -> str:
    """The "bus" goal: segment n's poles, the lines its built slots use, their taps, and trunks into the head. A
    segment that took over from the last one first adopts its bus and reworks the blocks whose design changed."""
    z = getattr(crew, "zones", None)
    n = int(goal.get("segment") or 1)
    if z is None or not z.is_open(n):
        import automation_bot as ab
        raise ab.BuildError(f"segment {n} is not open (zones off, or not ready yet)")
    if z.live() and n not in z.live():
        n = z.live()[0]          # queued before a newer plan took the bus over: run 463620 made a second bus site for
    seg = z.segment(n)           # the old segment, whose head ports then asked for plates of their own
    pre = [x for x in [adopt_bus(crew, n)] + rework_old(crew, n) if x]
    msg = ("; ".join(pre) + "; " if pre else "") + lay_bus(crew, n, seg.inputs_of(z.active_blocks(n)))
    after = take_up_stale(crew, n)
    if after:
        msg += f"; {after}"
    h = head_supply(crew, n)
    return msg + (f"; {h}" if h else "")


def bus_first(crew, module: str, params: dict) -> str:
    """Before a slot factory is built: the bus lines it and the other built slots draw on (with their taps), and
    plates into the head. Returns a note ("" for anything that is not a slot factory)."""
    if module != "factory" or not ENABLED or getattr(crew, "zones", None) is None:
        return ""
    try:
        from .modules import MODULES
        block = MODULES["factory"].slot_block(params, crew.w)
    except Exception:  # noqa: BLE001
        return ""
    if block is None:
        return ""
    z = crew.zones
    seg = z.segment(block.n)
    active = z.active_blocks(block.n, extra=[block])
    note = lay_bus(crew, block.n, seg.inputs_of(active), extra=[block])
    h = head_supply(crew, block.n)
    return f"bus first: {note}" + (f"; {h}" if h else "") + "; "
