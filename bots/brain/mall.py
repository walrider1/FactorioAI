"""The mall: construction items made by assemblers in the floorplan's slots, not by the character's hands.

Run 20261130-150303 (the stream): the crew built everything from its own inventory and hand-crafted what it
lacked. Viewers watched it craft 315 transport belts in one go and spend long stretches hand-crafting gears,
belts and inserters while the base's plates went down belts. Plates come from a construction depot by now
(modules.Depot); the crafted items still came from the character's hands.

What this module keeps:
- the hand-craft book: every craft the character does, per item over the last game hour (count and game
  seconds), on the crew (crew.hand_log, saved with it). FreeWorld.craft reports each craft (world.on_craft);
- the mall's chests: which sites' output chests hold a construction item and what they held at the last look
  (crew.mall_seen: the patrol's look, or what the crew took out); Crew.from_mall takes items out of them before
  anything is hand-crafted;
- the deciders' view (report): `hand_crafted` and `mall`;
- the rule floor's backstop (check): an item hand-crafted past a threshold with no mall block making it gets its
  factory goal proposed once, after a grace period in which the deciders are expected to order it themselves.
  The factory goal goes into the zones as an extra block with an output chest (zones.add_extra), the spine
  growing for a slot when none is free (zones.grow_for_extra).
"""

from __future__ import annotations

import math

# construction items a mall makes: what the crew places (belts, inserters, poles, pipes, machines, chests). Each is
# made by an assembler from bus items (plates, gears, circuits), so its block takes only the bus in
MALL_ITEMS = frozenset({
    "transport-belt", "underground-belt", "splitter", "fast-transport-belt", "fast-underground-belt",
    "inserter", "long-handed-inserter", "fast-inserter", "burner-inserter",
    "small-electric-pole", "medium-electric-pole", "pipe", "pipe-to-ground",
    "electric-mining-drill", "stone-furnace", "assembling-machine-1", "assembling-machine-2",
    "iron-chest", "steel-chest", "boiler", "steam-engine", "offshore-pump", "lab", "pump", "solar-panel",
})
CHESTS = ("iron-chest", "steel-chest", "wooden-chest")

HAND_WINDOW_MIN = 60.0     # the hand-craft book covers the last game hour
HAND_ITEMS = 150           # one item hand-crafted this many times in the window ...
HAND_SECONDS = 300.0       # ... or this many game seconds of crafting it: it wants a mall block
GRACE_MIN = 20.0           # over the threshold this long with no block before the rule floor proposes one (the
                           # deciders see hand_crafted in their reports and are expected to order it first)
ASK_MIN = 60.0             # the same item's mall goal is proposed again at most this often
RATE_MIN, RATE_MAX = 3.0, 10.0   # a proposed mall block makes a few a minute: what the last hour took, in range
EMPTY_RECHECK_MIN = 5.0    # a mall chest found empty is not walked to again for this long


# ------------------------------------------------------------------ the hand-craft book
def record_craft(crew, recipe: str, times: int, crafted: dict | None = None) -> None:
    """One hand-craft: `times` rounds of `recipe` (what the game said it crafted, when it said). Kept per item
    and game minute, pruned to the last HAND_WINDOW_MIN."""
    if times <= 0:
        return
    kn = getattr(crew, "kn", None)
    rec = (getattr(kn, "recipes", None) or {}).get(recipe) or {}
    seconds = float(rec.get("energy") or 0.5) * times
    items = {k: int(v) for k, v in (crafted or {}).items() if v}
    if not items:
        try:
            items = {k: int(round(v * times)) for k, v in kn.products(recipe).items()}
        except Exception:  # noqa: BLE001 - an unknown recipe: booked under its own name
            items = {recipe: times}
    now = _now(crew)
    log = crew.__dict__.setdefault("hand_log", [])
    share = seconds / max(1, len(items))
    for item, n in items.items():
        last = log[-1] if log else None
        if last is not None and last[1] == item and int(last[0]) == int(now):
            last[2] += n
            last[3] = round(last[3] + share, 2)
        else:
            log.append([round(now, 2), item, n, round(share, 2)])
    _prune(crew, now)


def _prune(crew, now: float) -> None:
    log = crew.__dict__.get("hand_log") or []
    if log and now - log[0][0] > HAND_WINDOW_MIN:
        crew.hand_log = [e for e in log if now - e[0] <= HAND_WINDOW_MIN]


def _now(crew) -> float:
    try:
        return float(crew._minute())
    except Exception:  # noqa: BLE001 - a stub crew without a clock
        return 0.0


def hand_crafted(crew, now: float | None = None) -> dict[str, dict]:
    """Per item, what the character hand-crafted in the last game hour: {"count", "seconds"}, most first."""
    now = _now(crew) if now is None else now
    out: dict[str, dict] = {}
    for minute, item, n, sec in crew.__dict__.get("hand_log") or []:
        if now - minute > HAND_WINDOW_MIN:
            continue
        r = out.setdefault(item, {"count": 0, "seconds": 0.0})
        r["count"] += int(n)
        r["seconds"] = round(r["seconds"] + float(sec), 1)
    return dict(sorted(out.items(), key=lambda kv: (-kv[1]["seconds"], -kv[1]["count"])))


def over_threshold(rec: dict) -> bool:
    return rec["count"] >= HAND_ITEMS or rec["seconds"] >= HAND_SECONDS


# ------------------------------------------------------------------ the mall's chests
def chests_of(crew, item: str) -> list[tuple[float, float, object]]:
    """Every output chest of ours that is filled with `item`: (x, y, site), sorted by nothing in particular. Any
    site whose chests are booked for the item (slot factories, free-form factories, workshop cells' sinks)."""
    out = []
    for s in getattr(getattr(crew, "base", None), "sites", []) or []:
        if s.kind in ("storage", "depot"):
            continue
        for x, y, what in s.chests:
            if what == item:
                out.append((x, y, s))
    return out


def mall_sites(crew) -> list:
    """The sites that make a construction item into an output chest (a mall block)."""
    return [s for s in getattr(getattr(crew, "base", None), "sites", []) or []
            if s.kind == "factory" and (s.params or {}).get("item") in MALL_ITEMS
            and any(what == s.params["item"] for *_, what in s.chests)]


def has_mall(crew, item: str) -> bool:
    return any(s.params.get("item") == item for s in mall_sites(crew))


def chest_key(x: float, y: float) -> tuple[int, int]:
    return (math.floor(x), math.floor(y))


def seen_stock(crew, x: float, y: float) -> dict | None:
    """What a chest held at the last look ({"n", "minute"}), or None: never looked at."""
    return (crew.__dict__.get("mall_seen") or {}).get(chest_key(x, y))


def note_stock(crew, x: float, y: float, n: int, now: float | None = None) -> None:
    crew.__dict__.setdefault("mall_seen", {})[chest_key(x, y)] = {
        "n": max(0, int(n)), "minute": round(_now(crew) if now is None else now, 1)}


def worth_a_walk(crew, x: float, y: float, now: float) -> bool:
    """False for a chest found empty less than EMPTY_RECHECK_MIN ago (walking there again finds it empty)."""
    st = seen_stock(crew, x, y)
    return st is None or st["n"] > 0 or now - st["minute"] >= EMPTY_RECHECK_MIN


def note_taken(crew, item: str, n: int) -> None:
    """Items the crew took from the mall instead of crafting them (the report shows it works)."""
    if n <= 0:
        return
    now = _now(crew)
    log = crew.__dict__.setdefault("mall_log", [])
    log.append([round(now, 2), item, int(n)])
    if log and now - log[0][0] > HAND_WINDOW_MIN:
        crew.mall_log = [e for e in log if now - e[0] <= HAND_WINDOW_MIN]


def taken(crew, now: float | None = None) -> dict[str, int]:
    now = _now(crew) if now is None else now
    out: dict[str, int] = {}
    for minute, item, n in crew.__dict__.get("mall_log") or []:
        if now - minute <= HAND_WINDOW_MIN:
            out[item] = out.get(item, 0) + int(n)
    return out


def patrol_look(crew, site, entities) -> None:
    """The patrol looked at a mall site: what its output chests hold now."""
    spots = {chest_key(x, y): what for x, y, what in site.chests}
    for e in entities or []:
        if e.get("name") not in CHESTS:
            continue
        k = chest_key(e["x"], e["y"])
        if k in spots:
            held = ((e.get("inventories") or {}).get("contents") or {}).get(spots[k], 0)
            note_stock(crew, e["x"], e["y"], held)


# ------------------------------------------------------------------ the deciders' view
def report(crew) -> dict:
    """For every decider: what the character hand-crafted in the last game hour (per item: count and game
    seconds, plus the total), what it took from the mall instead, and which mall blocks stand (item, site, slot,
    rate, what their chests held at the last look)."""
    now = _now(crew)
    hc = hand_crafted(crew, now)
    out: dict = {
        "hand_crafted": {k: v for k, v in list(hc.items())[:10]},
        "hand_craft_minutes_last_hour": round(sum(v["seconds"] for v in hc.values()) / 60, 1),
        "mall": [],
    }
    took = taken(crew, now)
    if took:
        out["taken_from_mall_last_hour"] = took
    for s in mall_sites(crew):
        stock, when = 0, None
        for x, y, what in s.chests:
            st = seen_stock(crew, x, y)
            if what == s.params["item"] and st is not None:
                stock += st["n"]
                when = st["minute"] if when is None else max(when, st["minute"])
        out["mall"].append({"item": s.params["item"], "site": s.id, "slot": s.params.get("slot") or "free-form",
                            "per_minute": s.params.get("per_minute"),
                            "chest_stock": stock if when is not None else "not looked at yet",
                            **({"stock_minute": when} if when is not None else {})})
    wants = [k for k, v in hc.items() if k in MALL_ITEMS and over_threshold(v) and not has_mall(crew, k)]
    if wants:
        out["mall_wanted"] = [
            f"{k}: {hc[k]['count']} hand-crafted ({hc[k]['seconds']:.0f} s) in the last hour and no mall block: "
            f'order {{"do": "build", "module": "factory", "item": "{k}", "per_minute": {size(hc[k])}}}'
            for k in wants[:4]]
    return out


def size(rec: dict) -> float:
    """A mall block's rate: what the last hour took by hand, a minute, between RATE_MIN and RATE_MAX."""
    return float(min(RATE_MAX, max(RATE_MIN, math.ceil(rec["count"] / HAND_WINDOW_MIN))))


# ------------------------------------------------------------------ the rule floor's backstop
def _makeable(crew, item: str) -> bool:
    kn = getattr(crew, "kn", None)
    try:
        if hasattr(kn, "recipe_for") and kn.recipe_for(item) is None:
            return False
        from .modules import MODULES
        return item in MODULES["factory"].can_make(kn)
    except Exception:  # noqa: BLE001 - a stub knowledge: the recipe check above is all there is
        return True


def _queued(crew, item: str) -> bool:
    cur = (getattr(crew, "current", None) or {}).get("goal") or {}
    goals = [cur] + list(getattr(crew, "urgent", []) or []) + list(getattr(crew, "plan_queue", []) or [])
    return any(g.get("do") == "build" and g.get("module") == "factory" and g.get("item") == item for g in goals)


def _propose(crew, goal: dict) -> bool:
    try:
        from .agenda import agenda_of
        ok, _ = agenda_of(crew).propose(crew, goal, who="mall")
        return bool(ok)
    except Exception:  # noqa: BLE001 - a crew without an agenda: queue it plainly
        urgent = getattr(crew, "urgent", None)
        if urgent is None:
            return False
        urgent.append(goal)
        return True


def check(crew, now: float | None = None) -> str:
    """The backstop: a construction item hand-crafted past HAND_ITEMS or HAND_SECONDS in the last game hour, with
    no mall block making it and no factory goal for it queued, gets one proposed: {"do": "build", "module":
    "factory", "item": ..., "per_minute": size} (Crew.build puts it into a zone slot: zones.add_extra). Only after
    GRACE_MIN over the threshold (the deciders' turn first) and at most once per ASK_MIN per item. Never removes
    or replaces anything. Returns a note."""
    now = _now(crew) if now is None else now
    # a mall block saves the crew a few hand-craft seconds an hour; while research waits on a short stage of the
    # science chain it waits too, as the close-out's outposts do (upkeep.hold_outposts). Eval green-d1de4b: an
    # underground-belt block for 89 game s of crafting an hour ran 61 game minutes while red and green stood dead
    try:
        from .upkeep import science_short
        short = science_short(crew)
    except Exception:  # noqa: BLE001 - stub crews: nothing known to be short
        short = None
    try:                                          # ... and until the first era's blocks stand (red, the labs, green):
        from . import build_order                 # eval steady-bus-3 laid 962 bus pieces for a belt block before green
        front = build_order.front(crew.zones, crew)
    except Exception:  # noqa: BLE001 - stub crews, no floorplan
        front = None
    if front is not None and front["era"] <= 1 and front["state"] == "next":
        return f"mall waits: the build order's {front['key']} comes first"
    st = crew.__dict__.setdefault("mall_watch", {"seen": {}, "asked": {}})
    seen, asked = st.setdefault("seen", {}), st.setdefault("asked", {})
    hc = hand_crafted(crew, now)
    # ... except belts: their factory stood in 1.6 game minutes on the stream, and gave 1,500 in two hours; in eval
    # purple-7 the bus to the next block took 14 minutes of hand-crafting
    waits = f"mall waits: science is short at {short[0]}" if short is not None else ""
    notes = []
    for item in list(seen):
        if item not in hc or not over_threshold(hc[item]) or has_mall(crew, item):
            seen.pop(item, None)
    for item, rec in hc.items():
        if item not in MALL_ITEMS or not over_threshold(rec) or has_mall(crew, item)                 or (waits and item != "transport-belt"):
            continue
        first = seen.setdefault(item, now)
        if now - first < GRACE_MIN or now - asked.get(item, -1e9) < ASK_MIN:
            continue
        if _queued(crew, item) or not _makeable(crew, item):
            continue
        goal = {"do": "build", "module": "factory", "item": item, "per_minute": size(rec),
                "reflex": f"mall: {rec['count']} {item} hand-crafted ({rec['seconds']:.0f} game s) in the last hour "
                          f"and no mall block makes it: a small block goes into a zone slot, output into a chest"}
        if _propose(crew, goal):
            asked[item] = now
            notes.append(f"mall: {item} block queued ({size(rec):g}/min)")
    return "; ".join(notes) or waits
