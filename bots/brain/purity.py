"""Belt purity: every belt carries what it was laid for, and a belt that does not is cleaned and its leak stopped.

Run 20261120-211555: three coal fuel strips were laid with their last belt pointing into the side of iron belts
laid earlier. From minute 108 their spare coal ran onto the iron feeds of two gear factories and red science. One
lane of each feed filled with coal that no assembler takes, and the sites ran on half their iron for the rest of
the run. Nobody noticed: the bot could not see belt contents, and relinks only cleared the coal until it came back.

Prevention is in world.belt_job (belts laid isolated: the game refuses joins nobody planned). This is the cure,
for what slipped through and for belts laid before the guard:

    check(crew)              every CHECK_EVERY_MIN: the last belts of each link, by observe {belts: true}; a link
                             whose belts hold MIN_FOREIGN+ items of another kind is an urgent "belt-foreign" alert,
                             fixed by the rule floor with {"do": "purge", "site", "item"}
    purge(crew, site, item)  find every belt outside the link that feeds into it (not its declared joins), turn
                             it away or take it up, then take up and lay again each belt of the link that holds
                             foreign items (picking a belt up returns what is on it), upstream first
"""

from __future__ import annotations

import math

from .belts import VEC, job_for, lay_belt, link_joins, tier_of
from .world import BuildError

CHECK_EVERY_MIN = 5.0       # game minutes between looks
MIN_FOREIGN = 3             # foreign items on a link's last belts before it counts (one stray plate is noise)
END_TILES = 4               # a link's last belts: where foreign items pile up, since nothing takes them
EMPTY_MIN = 20.0            # game minutes a link's last belts may go without its item while its site starves
STARVING = ("item_ingredient_shortage", "no_ingredients", "waiting_for_source_items")
CHUNK = 40                  # tiles across one observe covers when a whole link is looked at
BELTS = ["transport-belt", "underground-belt", "fast-transport-belt", "fast-underground-belt",
         "express-transport-belt", "express-underground-belt"]           # every tier (belts.TIERS)


def _tile(p) -> tuple[int, int]:
    return math.floor(p[0]), math.floor(p[1])


def lane_items(e: dict) -> dict[str, int]:
    """What is on a belt, both lanes together (observe {belts: true})."""
    lanes = e.get("lanes") or []
    if isinstance(lanes, dict):                  # an empty Lua table can come back as {} or []
        lanes = list(lanes.values())
    out: dict[str, int] = {}
    for lane in lanes:
        if isinstance(lane, dict):
            for k, v in lane.items():
                out[k] = out.get(k, 0) + int(v or 0)
    return out


def _chunks(tiles: list[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    out, cur = [], []
    for t in tiles:
        if cur and (max(abs(t[0] - c[0]) for c in cur) > CHUNK or max(abs(t[1] - c[1]) for c in cur) > CHUNK):
            out.append(cur)
            cur = []
        cur.append(t)
    return out + ([cur] if cur else [])


def look_belts(crew, tiles) -> dict[tuple[int, int], dict]:
    """The belts on these tiles with their lanes and neighbours: tile -> entity."""
    seen: dict[tuple[int, int], dict] = {}
    for part in _chunks([tuple(t) for t in tiles]):
        xs, ys = [t[0] for t in part], [t[1] for t in part]
        cx, cy = (min(xs) + max(xs)) / 2 + 0.5, (min(ys) + max(ys)) / 2 + 0.5
        r = int(max(max(xs) - min(xs), max(ys) - min(ys)) / 2) + 2
        d = crew.w.observe(min(64, r), x=cx, y=cy, include=["entities"], names=BELTS, belts=True)
        want = set(part)
        for e in d.get("entities") or []:
            t = _tile((e["x"], e["y"]))
            if t in want:
                seen[t] = e
    return seen


def _foreign(ln: dict, seen: dict, tiles) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in tiles:
        e = seen.get(tuple(t))
        for k, v in (lane_items(e) if e else {}).items():
            if k != ln["item"]:
                out[k] = out.get(k, 0) + v
    return out


def check(crew) -> list[dict]:
    """Alerts for links whose belts carry something else (cached between looks)."""
    now = crew._minute()
    if now - crew.__dict__.get("_purity_at", -1e9) < CHECK_EVERY_MIN:
        return list(crew.__dict__.get("_purity_alerts", []))
    crew._purity_at = now
    alerts = []
    for ln in getattr(crew, "links", []) or []:
        steps = ln.get("steps") or []
        if not steps or not ln.get("item") or ln.get("to_site") is None:
            continue
        tail = [tuple(s[1]) for s in steps[-END_TILES:]]
        try:
            seen = look_belts(crew, tail)
        except Exception:  # noqa: BLE001 - out of observe range, a stub world: no verdict
            continue
        empty = _empty_alert(crew, ln, seen, tail, now)
        if empty:
            alerts.append(empty)
        bad = _foreign(ln, seen, tail)
        if sum(bad.values()) >= MIN_FOREIGN:
            what = ", ".join(f"{n} {k}" for k, n in sorted(bad.items(), key=lambda kv: -kv[1]))
            alerts.append({"level": "urgent", "key": f"belt-foreign-{ln['to_site']}-{ln['item']}",
                           "what": f"the {ln['item']} belt into site {ln['to_site']} carries {what}: another belt "
                                   "joins it, and the foreign items block a lane the site never empties",
                           "fix": {"do": "purge", "site": ln["to_site"], "item": ln["item"]}})
    try:
        alerts.extend(cell_check(crew))
        alerts.extend(tap_check(crew))
    except Exception:  # noqa: BLE001 - a stub crew: no verdict inside sites
        pass
    crew._purity_alerts = alerts
    return list(alerts)


def _stop_leak(crew, q: tuple[int, int], own: set, item: str | None = None) -> str:
    """A belt outside the link feeds into it at q: turn it toward an empty tile, or take it up. Not one that
    carries only the link's own item (or nothing): that join feeds it. Eval green-3682a2: a purge for iron ore on
    the bus head's plate belt turned four side joins dead, one of them the iron-plate feed of that very belt."""
    w = crew.w
    d = w.observe(3, x=q[0] + 0.5, y=q[1] + 0.5, include=["entities"], belts=True)
    ents = d.get("entities") or []
    here = next((e for e in ents if _tile((e["x"], e["y"])) == q and e["name"] in BELTS), None)
    if here is None:
        return f"the belt at {q} is gone"
    if item is not None and not any(k != item for k in lane_items(here)):
        return f"left the belt at {q}: it carries only {item}"
    taken = {_tile((e["x"], e["y"])) for e in ents}
    if here["name"].endswith("transport-belt"):
        cur = here.get("direction", "north")
        for side in [k for k in VEC if k != cur and VEC[k] != (-VEC[cur][0], -VEC[cur][1])]:
            ahead = (q[0] + VEC[side][0], q[1] + VEC[side][1])
            if ahead in own or ahead in taken:
                continue
            w.near(q[0] + 0.5, q[1] + 0.5)
            r = w.act({"type": "rotate", "x": q[0] + 0.5, "y": q[1] + 0.5, "direction": side})
            merges = (r.get("data") or {}).get("merges") or []
            if r.get("ok") and not any(m.get("way") == "into" for m in merges if isinstance(m, dict)):
                w.keepout |= {ahead}                  # nothing is routed in front of its new dead end
                return f"turned the belt at {q} {side}: it ends dead now"
            if r.get("ok"):                           # it found another belt: back as it was, then take it up
                w.act({"type": "rotate", "x": q[0] + 0.5, "y": q[1] + 0.5, "direction": cur})
            break
    w.pickup(here["name"], here["x"], here["y"], here.get("direction", "north"))
    return f"took up the {here['name']} at {q} that fed into it"


# the game's own inserters (data/factorio-base.json): an observe naming one the game does not have is refused
# whole. Run 20261127-101219: "filter-inserter" and "stack-inserter" (gone since Factorio 2.0) made every purge
# fail ("unknown entity name"), so a research station's polluted green belt stayed and all four labs idled.
INSERTERS = ["burner-inserter", "inserter", "long-handed-inserter", "fast-inserter", "bulk-inserter"]


def inserters_onto(crew, tiles) -> list[dict]:
    """Every inserter that drops onto one of these tiles (observe gives each inserter's drop position)."""
    want = {tuple(t) for t in tiles}
    out, seen = [], set()
    for part in _chunks(sorted(want)):
        xs, ys = [t[0] for t in part], [t[1] for t in part]
        cx, cy = (min(xs) + max(xs)) / 2 + 0.5, (min(ys) + max(ys)) / 2 + 0.5
        r = int(max(max(xs) - min(xs), max(ys) - min(ys)) / 2) + 4
        d = crew.w.observe(min(64, r), x=cx, y=cy, include=["entities"], names=INSERTERS)
        for e in d.get("entities") or []:
            drop = e.get("drop")
            key = (e.get("x"), e.get("y"))
            if drop and _tile(drop) in want and key not in seen:
                seen.add(key)
                out.append(e)
    return out


def _source_foreign(crew, ln: dict) -> dict[str, int]:
    """What other than the link's item its own inserter picks up: the belt it taps or the chest it empties."""
    ins = ln.get("ins")
    if not ins:
        return {}
    tile, facing, _ = ins
    vx, vy = VEC[facing]
    src = (tile[0] + vx, tile[1] + vy)              # an inserter faces the tile it picks up from
    d = crew.w.observe(2, x=src[0] + 0.5, y=src[1] + 0.5, include=["entities"], belts=True)
    e = next((q for q in d.get("entities") or [] if _tile((q["x"], q["y"])) == src), None)
    if e is None:
        return {}
    held = lane_items(e) if e.get("name") in BELTS else {
        k: v for inv in (e.get("inventories") or {}).values() if isinstance(inv, dict) for k, v in inv.items()}
    return {k: int(v) for k, v in held.items() if k != ln["item"] and v}


def purge(crew, site_id, item: str | None = None, tap: bool = False) -> str:
    """Find what feeds foreign items into the site's link(s) of this item, stop it, and clean their belts.
    Three ways in: a belt that joins it from the side, another inserter that drops onto it, and the link's own
    source (the belt it taps or the chest it empties holds other items). Cleaning without stopping the cause
    only buys minutes (run 20261121-140755: six purges of site 83's coal belt in an hour; its inserter was
    lifting copper plates off the line beside the coal belt it was meant to tap). tap: the alert was for a bus tap
    (tap_check), which is no belt link: only its tap belts are cleaned."""
    lns = [ln for ln in getattr(crew, "links", []) or [] if not tap
           and ln.get("to_site") == site_id and (item is None or ln.get("item") == item) and ln.get("steps")]
    if not lns:
        done = purge_taps(crew, site_id, item)
        if done:
            return done
        raise BuildError(f"no dirty belt on the {item or ''} tap into site {site_id} now" if tap else
                         f"no belt link{' of ' + item if item else ''} into site {site_id}")
    notes = []
    for ln in lns:
        steps = ln["steps"]
        own = {tuple(s[1]) for s in steps}
        bad_src = _source_foreign(crew, ln)
        if bad_src:                                  # the source itself is wrong: lay the link again elsewhere
            what = ", ".join(f"{n} {k}" for k, n in sorted(bad_src.items(), key=lambda kv: -kv[1]))
            src = tuple(ln["source"])
            taps = getattr(crew, "_bad_taps", None)
            if taps is None:
                taps = crew._bad_taps = set()
            taps.add((math.floor(src[0]), math.floor(src[1])))
            crew._unlink(ln)
            crew._link_fails.pop(tuple(ln["port"]["end"]), None)
            notes.append(f"{ln['item']} into site {site_id}: its inserter picked up {what} from its source at "
                         f"{src}: the link was taken up (with what was on it) and that source is not used again; "
                         "the link step lays it from a clean one")
            continue
        tail = crew.link_tail(ln) if ln.get("ins") is None and hasattr(crew, "link_tail") else None
        joins = {tuple(t) for t in link_joins(steps, from_belt=ln.get("ins") is None, tail=tail)}
        seen = look_belts(crew, [s[1] for s in steps])
        leaks = sorted({_tile(p) for t in own for p in (seen.get(t) or {}).get("fed_by") or []} - own - joins)
        done = [_stop_leak(crew, q, own, ln["item"]) for q in leaks]
        same = {tuple(q["ins"][0]) for q in getattr(crew, "links", []) or []    # its own, and boosts of its item
                if q.get("ins") and q.get("item") == ln["item"]}
        for e in inserters_onto(crew, own):         # another site's inserter dropping onto this belt
            at = _tile((e["x"], e["y"]))
            if at in same:
                continue
            crew.w.pickup(e["name"], e["x"], e["y"], e.get("direction", "north"))
            done.append(f"took up the {e['name']} at {at} that dropped onto it")
        dirty = [s for s in steps if any(k != ln["item"] for k in lane_items(seen.get(tuple(s[1])) or {}))]
        with job_for(crew.w, [ln["item"]], list(own), list(joins)):
            for s in dirty:                          # upstream first: clean belts carry clean items on
                t = s[1]
                bt = tier_of(ln.get("belt_tier"))     # the tier the line was laid in (yellow if unsaid)
                name = bt["ug"] if s[0] == "ug" else bt["belt"]
                if crew.w.pickup(name, t[0] + 0.5, t[1] + 0.5, s[2]):
                    lay_belt(crew.w, [s], bt)
        cause = "" if done else "; no cause found (no side join, no other inserter, a clean source)"
        notes.append(f"{ln['item']} into site {site_id}: " + "; ".join(
            done + [f"{len(dirty)} belt(s) cleaned" if dirty else "no foreign items left on it"]) + (
            cause if dirty else ""))
    crew._purity_at = -1e9                           # look again soon: did it hold?
    return " | ".join(notes)


# ------------------------------------------------------------------ the bus's taps
def _tap_dirt(crew, site) -> list[tuple[dict, list]]:
    """Each port of the site a bus tap feeds whose belt, from the tap on into the site, holds what the site never takes:
    (port, its dirty belts, upstream first). Stream 1204: the second bus lay left gears, engine units and stone on an
    advanced-circuit factory's circuit tap, and it stood idle beside a full bus."""
    from .gaps import _site_belts
    tags = (getattr(getattr(crew, "zones", None), "__dict__", {}).get("steady_bus") or _NONE).__dict__.get("tags") or {}
    ports = [pt for pt in site.params.get("ports") or [] if pt.get("bus_tap") and pt.get("item")]
    if not tags or not ports:
        return []
    ends = {(pt["item"], "sink", tuple(pt["end"])) for pt in ports}
    branch: dict = {}
    for t, tag in tags.items():
        if tag[0] == "branch" and tag[2] in ends:
            branch.setdefault(tag[2], []).append(t)
    # its underground belts too: a line that dives under another belt goes on past them (stream 1204, minute 640 on:
    # stone, sulfur and engine units clogged the productivity-module factory's input past two undergrounds, the
    # check stopped at the first one, and purple science stood for 300 game minutes)
    ugs = [_tile((x, y)) for name, x, y, _d in getattr(site, "entities", ()) if name.endswith("underground-belt")]
    seen = look_belts(crew, [t for ts in branch.values() for t in ts] + [t for t, _ in _site_belts(site)] + ugs)
    takes, todo = {pt["item"] for pt in ports}, [site.params.get("item")]
    while todo:                                        # what its machines make on the way to its product
        it = todo.pop()
        if it and (it not in takes or it == site.params.get("item")):
            takes.add(it)
            rec = crew.kn.recipes.get(crew.kn.recipe_for(it) or "") or {}
            todo += [i["name"] for i in rec.get("ingredients", []) if i["name"] not in takes]
    out = []
    for pt in ports:
        own = branch.get((pt["item"], "sink", tuple(pt["end"])), [])
        line = max((_line(seen, t) for t in own if t in seen), key=len, default=[])
        dirty = [seen[t] for t in line
                 if any(k != pt["item"] if t in own else k not in takes for k in lane_items(seen[t]))]
        if sum(n for e in dirty for k, n in lane_items(e).items() if k != pt["item"]) >= MIN_FOREIGN:
            out.append((pt, dirty))
    return out


class _NONE:
    """No bus."""


def _empty_alert(crew, ln: dict, seen: dict, tail, now: float) -> dict | None:
    """A link whose last belts have carried none of its item for EMPTY_MIN while its site starves (or feeds the bus):
    its source gives nothing, whatever the books say. Stream 1204: the bus's stone belt stood empty for hundreds of
    minutes, its feeds gone with an old mine but still counted, and rails, then all science, stopped. The relink goes
    through triage, which sends it to the real cause when the source itself stands still."""
    if ln.get("boost_into") is not None:
        return None                                   # a side feed: the belt it joins is the one judged
    key = (ln["to_site"], ln["item"], tuple(ln.get("source") or ()))
    last = crew.__dict__.setdefault("_belt_seen", {})
    if any(ln["item"] in lane_items(seen[t]) for t in map(tuple, tail) if t in seen):
        last[key] = now
        return None
    if not any(t in seen for t in map(tuple, tail)):
        return None                                   # no belt seen at all: out of view, not empty
    since = last.setdefault(key, max(now, float(ln.get("minute") or 0.0)))
    site = crew.base.get(ln["to_site"]) if hasattr(crew.base, "get") else None
    if site is None or now - since < EMPTY_MIN:
        return None
    if site.kind != "bus" and not any((site.health or {}).get(k) for k in STARVING):
        return None
    return {"level": "urgent", "key": f"belt-empty-{ln['to_site']}-{ln['item']}", "site": ln["to_site"],
            "what": f"the {ln['item']} belt into site {ln['to_site']} has carried no {ln['item']} for "
                    f"{now - since:.0f} min: its source gives nothing",
            "fix": {"do": "relink", "site": ln["to_site"], "item": ln["item"]}}


def tap_check(crew) -> list[dict]:
    """Urgent alerts for starving factories whose bus tap is clogged."""
    alerts = []
    for site in crew.base.of("factory"):
        if not any(site.health.get(k) for k in ("item_ingredient_shortage", "no_ingredients")):
            continue
        for pt, dirty in _tap_dirt(crew, site):
            alerts.append({"level": "urgent", "key": f"tap-foreign-{site.id}-{pt['item']}", "site": site.id,
                           "what": f"site {site.id} ({site.params.get('item')}) starves beside a full bus: {len(dirty)} "
                                   f"belts of its {pt['item']} tap hold other items, which nothing there takes",
                           "fix": {"do": "purge", "site": site.id, "item": pt["item"], "tap": True}})
    return alerts


def purge_taps(crew, site_id, item: str | None = None) -> str:
    """Take up and lay again the dirty belts of a site's bus taps (what is on a belt comes along)."""
    site, notes = crew.base.get(site_id), []
    for pt, dirty in _tap_dirt(crew, site) if site is not None else []:
        if item is not None and pt["item"] != item:
            continue
        n = 0
        for e in dirty:
            if not e["name"].endswith("transport-belt"):
                continue
            d = e.get("direction", "north")
            if crew.w.pickup(e["name"], e["x"], e["y"], d):
                crew.w.place(e["name"], e["x"], e["y"], d, crew.w.footprint(e["name"], e["x"], e["y"], d))
                n += 1
        notes.append(f"{pt['item']} tap into site {site_id}: {n} belt(s) cleaned")
    crew._purity_at = -1e9                             # look again soon: did it hold?
    return " | ".join(notes)


# ------------------------------------------------------------------ jams inside a site (cells)
# check() looks only at links between sites. Run 20261127-101219 site 22 (circuits): a gap repair joined the iron
# line's dead end into the start of the cable line, behind where the cable inserters drop. Iron filled the cable
# lane, the cable inserters stood "waiting for space", the circuit assembler got no cable, and green science made
# nothing for 150 game minutes while the planners relinked iron and built labs. Nothing looked inside the site.
CELL_WAIT = ("waiting_for_source_items", "item_ingredient_shortage", "waiting_for_ingredients", "no_ingredients",
             "waiting_for_space_in_destination", "full_output")


def _lanes(e: dict) -> list[dict]:
    lanes = e.get("lanes") or []
    if isinstance(lanes, dict):
        lanes = list(lanes.values())
    return [{k: int(v or 0) for k, v in ln.items() if v} if isinstance(ln, dict) else {} for ln in lanes]


def _ahead(t, d):
    v = VEC.get(d or "north", (0, -1))
    return t[0] + v[0], t[1] + v[1]


def _site_look(crew, site):
    """(the site's belt tiles, tile -> belt entity with lanes, inserters) from one look, or None."""
    from .gaps import _look, _site_belts
    tiles = [t for t, _ in _site_belts(site)]
    if not tiles:
        return None
    ents = _look(crew, tiles)
    belts = {_tile((e["x"], e["y"])): e for e in ents if e["name"] in BELTS}
    return set(tiles), belts, [e for e in ents if e["name"] in INSERTERS]


def _line(belts, start, limit=200) -> list:
    """The belt tiles items dropped at `start` pass, in order."""
    out, t = [], start
    while t in belts and t not in out and len(out) < limit:
        out.append(t)
        e = belts[t]
        if e["name"].endswith("underground-belt"):
            if e.get("belt_type") == "input" and e.get("pairs_with"):
                t = _tile(e["pairs_with"])
                continue
        t = _ahead(t, e.get("direction"))
    return out


def _tail(belts, first, limit=40) -> list:
    """The belts upstream of `first`, nearest first (following one feeder at a time)."""
    out, t = [], first
    while len(out) < limit:
        fb = [_tile(p) for p in (belts.get(t) or {}).get("fed_by") or []]
        fb = [q for q in fb if q in belts and q not in out and q != first]
        if not fb:
            break
        t = fb[0]
        out.append(t)
    return out


def _beyond(belts, drop, dropped) -> list:
    """The belts upstream of every inserter drop on this line: what comes down them came from somewhere else."""
    tail = _tail(belts, drop)
    last = max([i for i, t in enumerate(tail) if t in dropped], default=-1)
    return tail[last + 1:]


def _held(ins: dict) -> str:
    h = ins.get("held") or ins.get("hand") or ""
    return h.get("name", "") if isinstance(h, dict) else str(h)


def jams(crew, site) -> list[dict]:
    """Lines inside the site that an inserter cannot drop onto because a lane is clogged with another item:
    [{"item": blocked product, "intruder": item, "line": [tiles], "drop": tile}]."""
    look = _site_look(crew, site)
    if look is None:
        return []
    own, belts, inserters = look
    dropped = {_tile(i["drop"]) for i in inserters if i.get("drop")}
    out, seen = [], set()
    for ins in inserters:
        if ins.get("status") != "waiting_for_space_in_destination" or not ins.get("drop"):
            continue
        d = _tile(ins["drop"])
        if d not in own or d not in belts:
            continue
        line = _line(belts, d)
        if not line or belts[line[-1]].get("feeds") or line[-1] not in own:
            continue                                  # it leaves the site: an output line backing up, not a jam
        mixed: dict[str, int] = {}
        for t in line:
            for lane in _lanes(belts[t]):
                if len(lane) >= 2:                    # two kinds on one lane of a dead-end line: a clog
                    for k, v in lane.items():
                        mixed[k] = mixed.get(k, 0) + v
        if len(mixed) < 2 or sum(mixed.values()) < MIN_FOREIGN:
            continue
        held = _held(ins)
        beyond = _beyond(belts, d, dropped)
        upstream = {k for t in beyond for lane in _lanes(belts[t]) for k in lane}
        pick = ((set(mixed) - {held}) & upstream) or (set(mixed) - {held}) or set(mixed)
        intruder = max(sorted(pick), key=lambda k: mixed[k])
        key = (line[-1], intruder)
        if key in seen:
            continue
        seen.add(key)
        out.append({"item": held or None, "intruder": intruder, "line": line, "drop": d})
    return out


def cell_check(crew) -> list[dict]:
    """Urgent alerts for sites whose inner belts jam (only sites the foreman saw waiting are looked at)."""
    alerts = []
    for site in list(getattr(crew.base, "sites", []) or []):
        h = site.health or {}
        if not any(h.get(k) for k in CELL_WAIT):
            continue
        try:
            found = jams(crew, site)
        except Exception:  # noqa: BLE001 - too big for one look, a stub world: no verdict
            continue
        if found:
            j = found[0]
            what = site.params.get("item") or site.kind
            alerts.append({"level": "urgent", "key": f"cell-jam-{site.id}", "site": site.id,
                           "what": f"site {site.id} ({what}) is jammed inside: {j['intruder']} clogs a lane of its "
                                   f"{j['item'] or 'output'} line at {j['drop']}, its inserters cannot drop and the "
                                   "machines after it starve (and everything that needs its product). Purge it",
                           "fix": {"do": "purge", "site": site.id, "item": j["intruder"], "cell": True}})
    return alerts


def purge_cell(crew, site_id, item: str | None = None) -> str:
    """Unjam a site's inner line: stop the belt that runs into the tail of the output line (the belts upstream of
    where its inserters drop, which nothing should feed), then take up and lay again each belt holding the intruder."""
    site = crew.base.get(site_id)
    if site is None:
        raise BuildError(f"there is no site {site_id}")
    found = [j for j in jams(crew, site) if item is None or j["intruder"] == item]
    if not found:
        return f"site {site_id}: no jammed line inside it now"
    own, belts, inserters = _site_look(crew, site)
    dropped = {_tile(i["drop"]) for i in inserters if i.get("drop")}
    notes = []
    for j in found:
        line = j["line"]
        tail = _tail(belts, j["drop"])
        beyond = _beyond(belts, j["drop"], dropped)
        leak = None
        for i, t in enumerate(beyond):                # a turn into the line, carrying the intruder: the leak
            prev = beyond[i - 1] if i else tail[len(tail) - len(beyond) - 1] if len(tail) > len(beyond) else j["drop"]
            if belts[t].get("direction") != belts[prev].get("direction") and                     any(j["intruder"] in lane for lane in _lanes(belts[t])):
                leak = t
                break
        done = [_stop_leak(crew, leak, set(line) | set(tail[:tail.index(leak)]))] if leak else []
        keep = tail[:tail.index(leak)] if leak else tail
        cleaned = 0
        for t in list(reversed(keep)) + line:         # upstream first
            e = belts.get(t)
            if t not in own or e is None or not e["name"].endswith("transport-belt"):
                continue
            if not any(j["intruder"] in lane for lane in _lanes(e)):
                continue
            d = e.get("direction", "north")
            if crew.w.pickup(e["name"], e["x"], e["y"], d):
                crew.w.place(e["name"], e["x"], e["y"], d, crew.w.footprint(e["name"], e["x"], e["y"], d))
                cleaned += 1
        if leak and "took up" in done[0]:
            site.entities = [en for en in site.entities if _tile((en[1], en[2])) != leak]
        notes.append(f"site {site_id}'s {j['item'] or 'output'} line: " + "; ".join(
            done + [f"{cleaned} belt(s) cleaned of {j['intruder']}"]) + ("" if leak else "; no leak found"))
    crew._purity_at = -1e9                           # look again soon: did it hold?
    return " | ".join(notes)
