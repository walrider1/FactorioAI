"""Remote mining: find the next patch before the near ones run out, mine it, and belt it home.

There are no trains or cars in this game's API, so an outpost is what players build without trains: electric
drills on a far patch dropping onto one collector belt, a pole line home (crew.connect lays it, as it does for
oil), one long trunk belt, and at the base end a smelting column (or, for coal, a row of depot chests) whose
chests are sources like any mine's.

    outlook(crew)         per ore: how much is left on the patches we work, how fast it goes, whether there is
                          room for more drills, the next patch known, and what to do about it (think ahead)
    scout(w, ...)         walk out in rings until a patch of the ore that we do not work yet shows up
    Outpost               the far end: a row of electric drills on one side of a collector belt (so the ore rides
                          on one lane), poles over the drills, the trunk's first tile kept free
    SmelterColumn         the near end: the trunk runs down a column; an inserter per furnace takes ore from it,
                          a long-handed inserter takes coal from a coal belt of its own (a coal port the link step
                          feeds like any furnace row), plates go into a chest per furnace. For coal (and with
                          into: chest) inserters fill depot chests instead
    lay_trunk(crew, ...)  the long belt between them, routed in a corridor along the straight line (so a
                          400-tile route stays a small search) with undergrounds once logistics is in
"""

from __future__ import annotations

import math

from .modules import (DRILL_REACH, ELECTRIC_FURNACE, Module, Site, burner_furnace, coal_belts_ready, foreign_ore,
                      furnace_choice, line_record, lines_ready, mixes_ore, reserved, thin_ground)
from .world import BuildError, _same_patch

ORES = ("iron-ore", "copper-ore", "coal", "stone")
PRODUCT = {"iron-ore": "iron-plate", "copper-ore": "copper-plate", "stone": "stone-brick",
           "iron-plate": "steel-plate"}
# what one furnace takes in a minute (ore, or plates for steel: five a steel, 16 s at speed 1)
FURNACE_IN = {"stone-furnace": 18.75, "steel-furnace": 37.5, "electric-furnace": 37.5}
RUNWAY_MIN = 240.0              # game minutes of ore left on worked patches before the next patch is prepared
DRILL_PER_MIN = 30.0            # an electric drill's ore a minute
BELT_PER_MIN = 900.0            # what a yellow belt carries
POLE = "small-electric-pole"
# Smelting next to the ore (the plates ride the belt out, the base keeps its room) when the field is this close to
# the base; farther out the column stays at the base end, where its coal belt is short.
FIELD_SMELT_MAX = 130.0
FIELD_ORE_MIN = 8               # ore tiles of its 5x5 mining area a drill of a dense field needs
FIELD_DRILLS = 16               # a dense field's drills by default: ~480 ore a minute, one belt's worth and change
# An outpost is a long trip, a pole line and a trunk: worth it only for real output. Run 20261124-015025: iron
# outposts of 8 drills took 20 and 33 game minutes each and still left iron at 38/min against 207 wanted. A bulk
# ore outpost is at least this many drills (fewer only where the patch holds no more), on the biggest band found.
OUTPOST_MIN = {"iron-ore": 16, "copper-ore": 16, "coal": 10, "stone": 8}
OUTPOST_FLOOR = 10              # a band of fewer drills than this is passed over while another patch may hold more
BIG_PATCH_TILES = 150           # patches this big are tried first for a bulk outpost (nearest first among them)
# Dense fields near the base. Once electric drills run, iron, copper and coal are mined the way players do it: a
# dense field (drills on both sides of one belt) on the patch near the base, smelted in a column beside it, not
# rows of a few drills each dropping into its own furnace with its own coal belt. Run 20261124-120854: copper
# came from four mines of 1-5 drills (47 ore/min off a 356-tile patch next to the base), coal from three chest
# mines (139/min), and an iron outpost went up 360 tiles out while the iron patch at home still had room.
NEAR_FIELD_MAX = 200.0          # tiles from the base to a patch's nearest tile: a "near" patch
NEAR_FIELD_MIN = 4              # a near field of fewer drills than this is no better than a row: "no room"


def belt_drills(unlocked, dense: bool = True) -> int:
    """Drills whose ore one trunk carries: what the fastest researched belt carries with room (a dense band fills
    both lanes, a row one), at DRILL_PER_MIN. A field asked to be bigger gets a second band with its own trunk
    (Crew._finish_outpost): two belts home, not one belt that caps the field's rate."""
    from . import belts
    t = belts.tier(unlocked, 1e12)
    return max(2, int(belts.TIER_ROOM * t["per_minute"] * (1.0 if dense else 0.5) // DRILL_PER_MIN))


def field_room(unlocked) -> int:
    """Drills a dense field may have in all when it grows: what one trunk carries (belt_drills), and never more
    than its collector does (the band's own belt is a yellow one, whatever its trunk is)."""
    return min(belt_drills(unlocked), belt_drills(set()))


# ------------------------------------------------------------------ the patches we work, and the next ones
def _box_near(box, pt, margin: float = 8.0) -> bool:
    return box[0] - margin <= pt[0] <= box[2] + margin and box[1] - margin <= pt[1] <= box[3] + margin


def worked(base, patch: dict) -> bool:
    """Do we mine this patch already (a mine of its ore stands on it)?"""
    return any(s.kind in ("electric_mine", "burner_mine", "outpost") and s.params.get("resource") == patch["name"]
               and _box_near(patch["box"], s.centre) for s in base.sites)


def spare_patches(w, base, resource: str, min_tiles: int = 40) -> list[dict]:
    """Patches of the ore nobody works yet, nearest the base first."""
    home = base.centre or w.pos
    out = [p for p in w.patches if p["name"] == resource and p.get("tiles", 0) >= min_tiles and not worked(base, p)]
    return sorted(out, key=lambda p: math.dist((p["centre"]["x"], p["centre"]["y"]) if p.get("centre")
                                               else (p["nearest"]["x"], p["nearest"]["y"]), home))


def column_into(p: dict) -> str:
    """How an outpost's ore ends at its column: "chest" (depot chests: coal, and any ore wanted raw, into: chest)
    or "furnace" (smelted)."""
    return "chest" if p.get("resource") == "coal" or p.get("into") == "chest" else "furnace"


def _patch_dist(p: dict, home) -> float:
    pts = [(p[k]["x"], p[k]["y"]) for k in ("nearest", "centre") if p.get(k)]
    return min((math.dist(q, home) for q in pts), default=1e9)


def near_patches(w, base, resource: str, min_tiles: int = 40) -> list[dict]:
    """Patches of the ore near the base, worked or not (a dense field goes on the free part of a worked one),
    nearest first."""
    home = base.centre or w.pos
    out = [p for p in w.patches if p["name"] == resource and p.get("tiles", 0) >= min_tiles
           and _patch_dist(p, home) <= NEAR_FIELD_MAX]
    return sorted(out, key=lambda p: _patch_dist(p, home))


def outlook(crew) -> dict:
    """Per ore: what is left where we mine, how fast it goes, room for more, the next patch, and the move."""
    w, base = crew.w, crew.base
    home = base.centre or w.pos
    out = {}
    for r in ORES:
        mine = [p for p in w.patches if p["name"] == r and worked(base, p)]
        if not mine and not any(s.params.get("resource") == r for s in base.sites):
            continue                                  # not mined at all yet: nothing to look ahead for
        amount = sum(int(p.get("amount") or 0) for p in mine)
        rate = w.rate(r) if hasattr(w, "rate") else 0.0
        left = amount / rate if rate > 0 and amount else None
        full = crew.patch_full(r) if hasattr(crew, "patch_full") else False
        spare = spare_patches(w, base, r)
        nxt = None
        if spare:
            p = spare[0]
            c = (p["centre"]["x"], p["centre"]["y"]) if p.get("centre") else (p["nearest"]["x"], p["nearest"]["y"])
            nxt = {"distance": round(math.dist(c, home)), "tiles": p.get("tiles"), "amount": p.get("amount")}
        grow = can_grow(crew, r)
        short = full or (left is not None and left < RUNWAY_MIN)
        fix = None
        if short and full and grow and (left is None or left >= RUNWAY_MIN):
            # no room for a new mine, but one that stands still grows where it is (run 20261130-103306)
            fix = {"do": "grow", "site": grow[0]["site"], "count": grow[0]["drills"]}
        elif short:
            fix = {"do": "build", "module": "outpost", "resource": r, "count": OUTPOST_MIN.get(r, 8)} if spare \
                else {"do": "scout", "resource": r}
        out[r] = {"worked_patches": len(mine), "amount_left": amount, "mined_per_min": round(rate, 1),
                  "minutes_left": round(left) if left is not None else None, "room_for_more": not full,
                  "can_grow": grow, "next_patch": nxt, "fix": fix}
    return out


def can_grow(crew, resource: str) -> list[dict]:
    """The mines of this ore near the base that can still grow where they stand, and by how many drills
    (Crew.grow_room, a dry look): what a {"do": "grow"} goal gets, most first."""
    room = getattr(crew, "grow_room", None)
    cands = getattr(crew, "grow_candidates", None)
    if not callable(room) or not callable(cands):
        return []
    out = []
    try:
        for s in cands(resource) + (cands(resource, True) if resource != "coal" else []):
            n = room(s)
            if n > 0:
                out.append({"site": s.id, "kind": "field" if s.kind == "outpost" else "row", "drills": n})
    except Exception:  # noqa: BLE001 - a report line is never worth a crash
        return out
    return sorted(out, key=lambda q: -q["drills"])


def plan_field(crew, resource: str, drills: int = FIELD_DRILLS) -> dict | None:
    """Set a clean patch aside for a big build ahead of time: the largest spare patch of the ore near the base
    (nobody works it, no other ore mixed in at its centre), reserved so ordinary mines keep off it until the
    field stands. Returns the build goal for it, or None (no such patch known: the ore outlook scouts)."""
    w, base = crew.w, crew.base
    home = base.centre or w.pos
    key = f"plan-{resource}"
    fields = w.__dict__.setdefault("ore_fields", {})
    spare = [q for q in spare_patches(w, base, resource, min_tiles=120) if q.get("box")]
    if not spare:
        fields.pop(key, None)
        return None

    def far(q):
        c = (q["centre"]["x"], q["centre"]["y"]) if q.get("centre") else (q["nearest"]["x"], q["nearest"]["y"])
        return math.dist(c, home)
    near = [q for q in spare if far(q) <= 2 * FIELD_SMELT_MAX] or spare
    q = max(near, key=lambda q: (int(q.get("amount") or 0) or q.get("tiles", 0)) / (1.0 + far(q) / 100.0))
    fields[key] = list(q["box"])
    return {"do": "build", "module": "outpost", "resource": resource, "count": drills, "dense": True,
            "field": True, "box": list(q["box"]), "field_key": key}


def scout(w, resource: str, worked_boxes: list, min_tiles: int = 60, max_rings: int = 2,
          home: tuple[float, float] | None = None) -> dict | None:
    """Walk out like a player leaving the start area (8 directions a ring, around `home`: the base) until a patch
    of the ore shows up that is none of `worked_boxes`. Returns it, or None. Crude oil never forms such a patch
    (single-tile wells): Crew.scout_oil handles it."""
    def new() -> dict | None:
        ps = [p for p in w.patches if p["name"] == resource and p.get("tiles", 0) >= min_tiles
              and not any(_same_patch(p["box"], b) for b in worked_boxes)]
        return min(ps, key=lambda p: p.get("distance", 1e9)) if ps else None
    found = new()
    if found is not None:
        return found
    home = tuple(home) if home else w.pos
    step = w.oil_step() if hasattr(w, "oil_step") else 150.0
    for ring in range(1, max_rings + 1):
        for a in range(8):
            ang = a * math.pi / 4
            w.doing(f"scouting for {resource} (ring {ring}, direction {a + 1}/8)")
            try:
                w.go(home[0] + ring * step * math.cos(ang), home[1] + ring * step * math.sin(ang))
            except BuildError:
                continue
            w.sleep_ticks(720)                         # the map is generated and charted around us every 10 s
            w.scan()
            found = new()
            if found is not None:
                return found
    return None


# ------------------------------------------------------------------ the far end
class Outpost(Module):
    name = "outpost"
    describe = ("mining a whole patch nobody works yet, for when the patches near the base are full or running "
                "low (see ore_outlook), and for big builds (purple and yellow science want hundreds of plates a "
                "minute): electric drills on BOTH sides of one collector belt (twice as dense as a mine row, "
                "every tile of the band mined), a pole line home, the ore smelted in a furnace column right beside "
                "the field when it is near the base (else at the base end of a trunk belt), its plates on one line "
                "out. The patch is set aside: ordinary mines keep off it. The crew builds it all in one goal. "
                "Scout first if no spare patch is known. With near_base: true it is a dense field on the "
                "patches near the base instead (worked or not, on their free ground), smelted beside it: the "
                "way iron and copper plates and coal are mined once electric drills run; the near patches are "
                "always tried first while they have room. args: {resource, count (drills, 4-30, default 16), "
                "near_base}")

    # Set by the crew around a build (Crew.outpost_probe): fn(params, head, start, taken, drills) -> (why or
    # None, the column's spot). The trunk's route into its column is planned BEFORE a drill is placed. Run
    # 20261122-133537: outpost 32 (9 drills, 30 poles) and column 33 stood dead from minute 163, "no trunk
    # route from outpost 32 to site 33 (229 tiles)", and the base counted their 270/min as supply.
    trunk_probe = None
    column_at = None

    def _probe(self, p: dict, head, start, taken: set, drills) -> str | None:
        self.column_at = None
        if self.trunk_probe is None:
            return None
        try:
            why, at = self.trunk_probe(p, tuple(head), tuple(start), set(taken), len(drills))
        except BuildError as exc:
            return str(exc)[:160]
        self.column_at = at
        return why

    @staticmethod
    def _n(p: dict, unlocked=None) -> int:
        top = 30 if p.get("dense", True) else 14
        if unlocked is not None:                       # never more than one trunk belt carries
            top = min(top, belt_drills(unlocked, p.get("dense", True)))
        # near the base no long trip has to pay off: sized to the gap like a mine row
        lo = NEAR_FIELD_MIN if p.get("near_base") else min(top, OUTPOST_MIN.get(p.get("resource"), 2))
        return max(lo, min(top, int(p.get("count") or FIELD_DRILLS)))

    def kit(self, w, base, p):
        n = self._n(p, getattr(getattr(w, "kn", None), "unlocked", None))
        if p.get("dense", True):
            return {"electric-mining-drill": n, "transport-belt": 2 * n + 6, POLE: n // 4 + 3}
        return {"electric-mining-drill": n, "transport-belt": 3 * n + 2, POLE: n // 2 + 2}

    # A dense band, seen from its collector belt at row y + 2 flowing toward the base: drills of the north row are
    # centred on row y and face south, drills of the south row on y + 4 and face north, so both drop onto the
    # belt (one lane each). Along the belt drills go in pairs, 3 tiles apart, then a free column for a pole
    # (x + 5 from a pair's first drill): pitch 7 per pair. The 5x5 mining areas overlap, so every ore tile of the
    # band (rows y - 2 .. y + 6) is mined. A pole in each free column, on row y + 1, powers both rows (its 5x5
    # supply area reaches the north drills and the top row of the south ones) and the next pole is 7 tiles on.
    @staticmethod
    def drill_x(sx: int, k: int) -> int:
        return sx + 7 * (k // 2) + 3 * (k % 2)

    @staticmethod
    def drill_tiles(cx: int, cy: int) -> set:
        return {(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}

    WIRE = 7.5                  # a small pole's wire reach
    SUPPLY = 2                  # a small pole's supply area: 5x5, two tiles each side

    def field_poles(self, w, drills, belt, row: int, chain=()) -> list | None:
        """Poles that power every drill of a band, each within wire reach of the one before (so the band is one
        net the power router joins at any pole): the free tile covering the most drills still dark, nearest the
        row between the drill rows (the free column of each pair), the band walked from one end. None when some
        drill cannot be reached. Run 20261125-164938: the fixed pole spots of a one-row field stood on an old
        burner mine and a furnace, the poles were skipped, and 3 of its 4 drills never got power.
        `chain`: the poles a growing field already has. Drills they power need none, and the walk starts beside
        them, each new pole within wire reach of one of them or of a new one (the field stays one net)."""
        taken = set(belt) | {t for cx, cy, _ in drills for t in self.drill_tiles(cx, cy)}
        reach = self.SUPPLY + 1                        # a 5x5 supply area touching a 3x3 drill
        chain = [tuple(q) for q in chain]
        lit = lambda d, ps: any(abs(q[0] - d[0]) <= reach and abs(q[1] - d[1]) <= reach for q in ps)
        dark = [(cx, cy) for cx, cy, _ in drills if not lit((cx, cy), chain)]
        if chain:
            dark.sort(key=lambda d: min(math.dist(d, q) for q in chain))
        else:
            dark.sort(key=lambda d: (d[0], d[1]))
        poles: list = []
        while dark:
            d = dark[0]
            cands = [(d[0] + dx, d[1] + dy) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)]
            cands = [q for q in cands if q not in taken and q not in poles and q not in chain and w.free({q})]
            if chain:
                cands = [q for q in cands if any(math.dist(q, e) <= self.WIRE for e in poles + chain)]
            elif poles:
                cands = [q for q in cands if math.dist(q, poles[-1]) <= self.WIRE]
            if not cands:
                return None
            best = max(cands, key=lambda q: (sum(abs(q[0] - e[0]) <= reach and abs(q[1] - e[1]) <= reach
                                                 for e in dark), q[0], -abs(q[1] - row)))
            poles.append(best)
            dark = [e for e in dark if not (abs(best[0] - e[0]) <= reach and abs(best[1] - e[1]) <= reach)]
        return poles

    def _dense_ok(self, w, ore: set, foreign: set, cx: int, cy: int, own) -> bool:
        area = sum((cx + dx, cy + dy) in ore for dx in range(-DRILL_REACH, DRILL_REACH + 1)
                   for dy in range(-DRILL_REACH, DRILL_REACH + 1))
        tiles = self.drill_tiles(cx, cy)
        return area >= FIELD_ORE_MIN and not mixes_ore(cx, cy, foreign) and not thin_ground(w, cx, cy) \
            and not reserved(w, tiles, own) and w.free(tiles)

    def _dense(self, w, resource: str, n: int, flow: int, box=None, own=None, home=None) -> dict | None:
        """The best dense band of up to n drills on the patch: {"y", "sx", "drills": [(cx, cy, facing)],
        "belt": [tiles in flow order], "poles": [tiles]} or None."""
        ore = w.resources.get(resource, set())
        if box is not None:
            ore = {t for t in ore if box[0] - 1 <= t[0] <= box[2] + 1 and box[1] - 1 <= t[1] <= box[3] + 1}
        if not ore:
            return None
        foreign = foreign_ore(w, resource)
        xs = sorted({t[0] for t in ore})
        ys = sorted({t[1] for t in ore})
        best, best_score = None, None
        starts = [(sx, sy) for sy in range(ys[0], ys[-1] - 2) for sx in range(xs[0] - 1, xs[-1] - 1)]
        if len(starts) > 6000:                         # a huge patch: every other start is plenty
            starts = starts[::max(2, len(starts) // 6000)]
        for sx, sy in starts:
            drills, belt = [], []
            k = 0
            while len(drills) < n:
                cx = self.drill_x(sx, k)
                span = [(cx + dx, sy + 2) for dx in (-1, 0, 1)]
                gap = [(cx + 2, sy + 2)] if k % 2 else []
                if not w.free(set(span + gap)):
                    break
                here = []
                if self._dense_ok(w, ore, foreign, cx, sy, own):
                    here.append((cx, sy, "south"))
                if len(drills) + len(here) < n and self._dense_ok(w, ore, foreign, cx, sy + 4, own):
                    here.append((cx, sy + 4, "north"))
                if not here:
                    break
                drills += here
                belt += span + gap
                k += 1
            if len(drills) < 2:
                continue
            x0, x1 = belt[0][0], belt[-1][0]
            head_x = x1 + 1 if flow > 0 else x0 - 1    # the trunk (or the column's short link) starts past the end
            if not w.free({(head_x, sy + 2)}):
                continue
            mid = ((x0 + x1) / 2, sy + 2)
            score = (-len(drills), math.dist(mid, home) if home else 0)
            if best_score is None or score < best_score:
                poles = self.field_poles(w, drills, belt, sy + 1)
                if poles is None:                      # a drill no pole can reach here: not this band
                    continue
                ordered = sorted(belt, key=lambda t: t[0] * flow)
                best, best_score = {"y": sy, "sx": sx, "drills": drills, "belt": ordered, "poles": poles,
                                    "k": k}, score
                if len(drills) >= n:
                    break
        return best

    def _build_dense(self, w, base, p, r: str, n: int, cands: list, home) -> Site:
        own = p.get("field_key")
        lay, c, q = None, None, None
        walled: list[str] = []
        floor = min(n, OUTPOST_FLOOR) if r in OUTPOST_MIN else 2
        least = NEAR_FIELD_MIN if p.get("near_base") else 2   # near the base: a band that beats a mine row
        small = None                                   # the best band under the floor: taken only if none is bigger
        for q in cands[:4]:
            c = (q["centre"]["x"], q["centre"]["y"]) if q.get("centre") else (q["nearest"]["x"], q["nearest"]["y"])
            flow = -1 if home[0] < c[0] else 1         # the collector runs toward the base
            w.survey_area(*c, half=min(48, max(16, int(math.sqrt(q.get("tiles", 100))))), step=32)
            lay = self._dense(w, r, n, flow, q.get("box"), own, home)
            if lay is not None:
                head = lay["belt"][-1]
                taken = set(lay["belt"]) | set(lay["poles"]) | {t for cx, cy, _ in lay["drills"]
                                                                 for t in self.drill_tiles(cx, cy)}
                why = self._probe(p, head, (head[0] + flow, head[1]), taken, lay["drills"])
                if why is None:
                    if len(lay["drills"]) >= floor:
                        break
                    if len(lay["drills"]) >= least and (small is None or len(lay["drills"]) > len(small[0]["drills"])):
                        small = (lay, c, q, flow, self.column_at)
                    walled.append(f"({c[0]:.0f}, {c[1]:.0f}): only {len(lay['drills'])} drills fit")
                else:
                    walled.append(f"({c[0]:.0f}, {c[1]:.0f}): {why}")
                lay = None
        if lay is None and small is not None:          # nothing bigger anywhere known: the best small band
            lay, c, q, flow, self.column_at = small
        if lay is None:
            if walled and not (p.get("near_base") and all("only" in x for x in walled)):
                raise BuildError(f"no {r} outpost whose trunk can reach a smelting column (nothing placed): "
                                 + "; ".join(walled)[:300])
            if p.get("near_base"):
                raise BuildError(f"no room for a dense {r} field of {NEAR_FIELD_MIN}+ drills on the patches near "
                                 "the base")
            raise BuildError(f"no room for a dense band of 2+ drills on the spare {r} patches known")
        d = "east" if flow > 0 else "west"
        site = Site(self.name, {"resource": r, "count": 0, "outpost": True, "dense": True,
                                **({"near_base": True} if p.get("near_base") else {}),
                                **({"into": "chest"} if p.get("into") == "chest" else {})}, c)
        for t in lay["belt"]:
            w.place("transport-belt", t[0] + 0.5, t[1] + 0.5, d, {t})
        for cx, cy, facing in lay["drills"]:
            w.place("electric-mining-drill", cx + 0.5, cy + 0.5, facing, self.drill_tiles(cx, cy))
            site.params["count"] += 1
        for t in lay["poles"]:                         # every one is needed: a refusal stops the build (and the
            w.place(POLE, t[0] + 0.5, t[1] + 0.5, "north", {t})   # half-built site is retried), never a dark drill
            site.poles.append(t)
        head = lay["belt"][-1]
        start = (head[0] + flow, head[1])
        xs = [t[0] for t in lay["belt"]]
        box = [min(xs) - 2, lay["y"] - 2, max(xs) + 2, lay["y"] + 6]
        site.params.update({"head": list(head), "head_dir": d, "trunk_to": None, "box": box,
                            "per_minute": DRILL_PER_MIN * site.params["count"],
                            # its drill columns, so it can grow in place (grow_plan)
                            "band": {"y": lay["y"], "sx": lay["sx"], "k0": 0, "k1": int(lay.get("k") or 1) - 1},
                            **({"field": True} if p.get("field") else {}),
                            **({"column_at": list(self.column_at)} if self.column_at else {})})
        site.centre = (sum(xs) / len(xs) + 0.5, lay["y"] + 2.5)
        w.keepout |= {start}
        fields = w.__dict__.setdefault("ore_fields", {})
        fields.pop(own, None)                          # the plan's reservation becomes the field's own ground
        fields[f"field-{r}-{head[0]},{head[1]}"] = box
        return site

    # ------------------------------------------------------------ growing a field where it stands
    # Run 20261130-103306: no mine ever got another drill once built. Each time more ore was wanted another mine
    # went up (a row, a field with a column of its own, at last an outpost 340 tiles out), each with its own
    # strip of patch ground under furnaces, belts and poles, and its own walks. A field grows at its upstream end
    # instead (away from the head, so its trunk and column stay as they are), as long as one belt carries it.
    @staticmethod
    def band(site) -> dict | None:
        """A dense field's drill columns: {"y", "sx", "k0", "k1"} (its drills stand at drill_x(sx, k) for k0 <= k
        <= k1, on rows y and y + 4, the collector on y + 2). Stored since fields grow; for a field built before
        that, read back from its box (_dense starts its belt at sx - 1). None: no dense band."""
        p = site.params
        if not p.get("dense") or p.get("head_dir") not in ("east", "west"):
            return None
        if p.get("band"):
            return dict(p["band"])
        box, head = p.get("box"), p.get("head")
        if not box or not head:
            return None
        sx, y = int(box[0]) + 3, int(box[1]) + 2
        d = int(box[2]) - 2 - sx
        if int(head[1]) != y + 2 or d < 1 or d % 7 not in (1, 5):
            return None
        return {"y": y, "sx": sx, "k0": 0, "k1": 2 * (d // 7) + (1 if d % 7 == 5 else 0)}

    @staticmethod
    def field_key(site) -> str:
        """Its ground in w.ore_fields (set aside when it was built, see _build_dense)."""
        head = site.params.get("head") or (0, 0)
        return f"field-{site.params.get('resource')}-{head[0]},{head[1]}"

    def grow_plan(self, w, site, add: int) -> dict | None:
        """Up to `add` more drills for a dense field where it stands: drill columns continuing its band at the
        upstream end, on ore that passes the same checks a new band's drills do (_dense_ok), the collector belt
        tiles that join them to its belt, and poles chained to the field's own. {"drills": [(cx, cy, facing)],
        "belt": [tiles, flow order], "poles": [tiles], "band"} or None when no drill fits there. Nothing placed."""
        b = self.band(site)
        r = site.params.get("resource")
        if b is None or add <= 0 or not r:
            return None
        flow = 1 if site.params["head_dir"] == "east" else -1
        ore = w.resources.get(r, set())
        foreign = foreign_ore(w, r)
        own = self.field_key(site)
        y, sx, k0, k1 = int(b["y"]), int(b["sx"]), int(b["k0"]), int(b["k1"])
        k = k0 if flow > 0 else k1
        drills: list = []
        belt: list = []
        # first the spots of its own columns that have no drill yet: a band laid on a strip only one side of its
        # belt fitted (the leftovers of rows, _mine_or_field) often has ore across the belt by now (a row taken
        # up, a building moved), and a drill there needs no belt at all. Run 20261130-103306, minutes 300-330:
        # every iron and copper field said "no free ore at its upstream end" and new mines went up instead.
        for kk in range(k0, k1 + 1):
            cx = self.drill_x(sx, kk)
            for cy, facing in ((y, "south"), (y + 4, "north")):
                if len(drills) < add and self._dense_ok(w, ore, foreign, cx, cy, own):
                    drills.append((cx, cy, facing))
        while len(drills) < add:
            k = k - 1 if flow > 0 else k + 1             # upstream: west of a field flowing east, and back
            cx = self.drill_x(sx, k)
            span = [(cx + dx, y + 2) for dx in (-1, 0, 1)]
            gap = [(cx + 2, y + 2)] if k % 2 else []
            if not w.free(set(span + gap)):
                break
            here = []
            if self._dense_ok(w, ore, foreign, cx, y, own):
                here.append((cx, y, "south"))
            if len(drills) + len(here) < add and self._dense_ok(w, ore, foreign, cx, y + 4, own):
                here.append((cx, y + 4, "north"))
            if not here:
                break
            drills += here
            belt += span + gap
            k0, k1 = min(k0, k), max(k1, k)
        if not drills:
            return None
        poles = self.field_poles(w, drills, belt, y + 1, chain=site.poles)
        if poles is None:
            return None
        return {"drills": drills, "belt": sorted(belt, key=lambda t: t[0] * flow), "poles": poles,
                "band": {"y": y, "sx": sx, "k0": k0, "k1": k1}}

    def grow_place(self, w, site, plan: dict) -> int:
        """Place a grow_plan and book it on the site (drills, rate, box, band, its ground): health, upkeep and
        the column's ore count see the new drills. A refused building stops it before anything is booked (the
        caller takes up what stands). Returns the drills added."""
        d = site.params["head_dir"]
        for t in plan["belt"]:
            w.place("transport-belt", t[0] + 0.5, t[1] + 0.5, d, {t})
        for cx, cy, facing in plan["drills"]:
            w.place("electric-mining-drill", cx + 0.5, cy + 0.5, facing, self.drill_tiles(cx, cy))
        for t in plan["poles"]:
            w.place(POLE, t[0] + 0.5, t[1] + 0.5, "north", {t})
        p = site.params
        site.poles += [tuple(t) for t in plan["poles"]]
        p["count"] = int(p.get("count") or 0) + len(plan["drills"])
        p["per_minute"] = DRILL_PER_MIN * p["count"]
        p["band"] = dict(plan["band"])
        xs = [t[0] for t in plan["belt"]] or [cx for cx, _, _ in plan["drills"]]   # an infill lays no belt
        y = int(plan["band"]["y"])
        box = list(p.get("box") or [min(xs) - 2, y - 2, max(xs) + 2, y + 6])
        box[0], box[2] = min(box[0], min(xs) - 2), max(box[2], max(xs) + 2)
        p["box"] = box
        site.centre = ((box[0] + box[2]) / 2 + 0.5, y + 2.5)
        fields = getattr(w, "ore_fields", None)
        if fields is not None:
            fields[self.field_key(site)] = list(box)
        return len(plan["drills"])

    @staticmethod
    def unit(cx: int, cy: int) -> dict:
        """A north-facing drill whose ore lands on the collector belt 2 rows up (on its south lane)."""
        return {"drill": {(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)},
                "belt": [(cx - 1, cy - 2), (cx, cy - 2), (cx + 1, cy - 2)], "pole": (cx + 1, cy + 2)}

    def _row(self, w, resource: str, n: int, flow: int, box=None) -> list[tuple[int, int]]:
        ore = w.resources.get(resource, set())
        if box is not None:                            # this patch only, not every tile of the ore we know
            ore = {t for t in ore if box[0] - 1 <= t[0] <= box[2] + 1 and box[1] - 1 <= t[1] <= box[3] + 1}
        foreign = foreign_ore(w, resource)
        best: list = []
        for sx, sy in sorted(ore)[:4000]:
            run, cx = [], sx
            while len(run) < n:
                u = self.unit(cx, sy)
                need = u["drill"] | set(u["belt"]) | ({u["pole"]} if len(run) % 2 == 0 else set())
                if sum(t in ore for t in u["drill"]) < 7 or mixes_ore(cx, sy, foreign) or not w.free(need):
                    break
                run.append((cx, sy))
                cx += 3
            if run:                                    # the trunk's first tile past the head must be free too
                head_x = run[-1][0] + 2 if flow > 0 else run[0][0] - 2
                if not w.free({(head_x, sy - 2)}):
                    run = run[:-1] if flow > 0 else run[1:]
            if len(run) > len(best):
                best = run
                if len(best) >= n:
                    break
        return best

    def build(self, w, base, p):
        site = self._build(w, base, p)
        # a field for the bus head: its column stands by the head (column_near), or it joins the trunk of the head
        # column already there (join_column, join_at: where its trunk runs into that trunk's side). The probe drops
        # them when neither fits (Crew.outpost_probe), so what is copied here is what was planned.
        for k in ("column_near", "for_head", "head_auto", "join_column", "join_at"):
            if p.get(k) is not None:
                site.params[k] = p[k]
        unlocked = getattr(getattr(w, "kn", None), "unlocked", None)
        cap = belt_drills(unlocked, p.get("dense", True)) if unlocked is not None else None
        wanted = int(p.get("count") or 0)
        if cap is not None and wanted > cap and not p.get("near_base"):
            # more than one belt carries: the rest is a band of its own with its own trunk home
            site.params["more_drills"] = wanted - int(site.params.get("count") or 0)
        return site

    def _build(self, w, base, p):
        r = p["resource"]
        n = self._n(p, getattr(getattr(w, "kn", None), "unlocked", None))
        if not base.powered_poles():
            raise BuildError("an outpost needs the power network to reach it: build steam_power first")
        cands = spare_patches(w, base, r)
        if p.get("near_base"):                         # a dense field near the base: near patches only
            cands = near_patches(w, base, r)
            p["field"] = True                          # smelted beside it (coal: depot chests at the base)
            if not cands:
                raise BuildError(f"no room for a dense {r} field near the base: no {r} patch within "
                                 f"{NEAR_FIELD_MAX:.0f} tiles")
        elif p.get("near_first") and r in OUTPOST_MIN and not p.get("box"):
            # a far trip only once the near patches are full: they are tried first
            near = near_patches(w, base, r)
            cands = near[:2] + [q for q in cands if q not in near[:2]]
        if p.get("box"):                               # the patch the plan set aside for it, if still known
            planned = [q for q in w.patches if q["name"] == r and q.get("box")
                       and _same_patch(q["box"], p["box"])]
            cands = planned + [q for q in cands if q not in planned]
        if not cands:
            raise BuildError(f"no {r} patch known that nobody works yet: scout first "
                             f'({{"do": "scout", "resource": "{r}"}})')
        home = base.centre or w.pos
        if r in OUTPOST_MIN and not p.get("box") and not p.get("near_base") and not p.get("near_first"):
            # big patches first: a far trip for a few drills is waste
            cands = [q for q in cands if q.get("tiles", 0) >= BIG_PATCH_TILES] + \
                [q for q in cands if q.get("tiles", 0) < BIG_PATCH_TILES]
        if p.get("dense", True):
            return self._build_dense(w, base, p, r, n, cands, home)
        walled: list[str] = []
        for q in cands[:3]:
            c = (q["centre"]["x"], q["centre"]["y"]) if q.get("centre") else (q["nearest"]["x"], q["nearest"]["y"])
            flow = -1 if home[0] < c[0] else 1         # the collector runs toward the base
            w.survey_area(*c, half=min(48, max(16, int(math.sqrt(q.get("tiles", 100))))), step=32)
            units = self._row(w, r, n, flow, q.get("box"))
            if len(units) >= 2:
                cy0 = units[0][1]
                head = (units[-1][0] + 1, cy0 - 2) if flow > 0 else (units[0][0] - 1, cy0 - 2)
                taken = set()
                for k, (cx, _) in enumerate(units):
                    u = self.unit(cx, cy0)
                    taken |= u["drill"] | set(u["belt"]) | ({u["pole"]} if k % 2 == 0 else set())
                why = self._probe(p, head, (head[0] + flow, head[1]), taken, units)
                if why is None:
                    break
                walled.append(f"({c[0]:.0f}, {c[1]:.0f}): {why}")
        else:
            if walled:
                raise BuildError(f"no {r} outpost whose trunk can reach a smelting column (nothing placed): "
                                 + "; ".join(walled)[:300])
            raise BuildError(f"no room for a row of 2+ drills on the spare {r} patches known")
        cy = units[0][1]
        site = Site(self.name, {"resource": r, "count": 0, "outpost": True}, c)
        d = "east" if flow > 0 else "west"
        for k, (cx, _) in enumerate(units):
            u = self.unit(cx, cy)
            for t in (u["belt"] if flow > 0 else reversed(u["belt"])):
                w.place("transport-belt", t[0] + 0.5, t[1] + 0.5, d, {t})
            w.place("electric-mining-drill", cx + 0.5, cy + 0.5, "north", u["drill"])
            if k % 2 == 0 and w.free({u["pole"]}):
                w.place(POLE, u["pole"][0] + 0.5, u["pole"][1] + 0.5, "north", {u["pole"]})
                site.poles.append(u["pole"])
            site.params["count"] += 1
        head = (units[-1][0] + 1, cy - 2) if flow > 0 else (units[0][0] - 1, cy - 2)
        start = (head[0] + flow, head[1])
        site.params.update({"head": list(head), "head_dir": d, "trunk_to": None,
                            "per_minute": DRILL_PER_MIN * site.params["count"],
                            **({"column_at": list(self.column_at)} if self.column_at else {})})
        site.centre = (sum(u[0] for u in units) / len(units) + 0.5, cy + 0.5)
        w.keepout |= {start}
        return site


# ------------------------------------------------------------------ the near end
POLE_SUPPLY = 2                 # a small pole's 5x5 supply area: tiles each side (Crew.POLE_SUPPLY)


def uncovered(tiles, poles, reach: int = POLE_SUPPLY) -> list:
    """The 1-tile electric buildings (inserters) at these tiles that no pole's supply area reaches."""
    ps = [tuple(p) for p in poles]
    return [tuple(t) for t in tiles
            if not any(abs(p[0] - t[0]) <= reach and abs(p[1] - t[1]) <= reach for p in ps)]


class SmelterColumn(Module):
    name = "smelter_column"
    describe = ("a column of furnaces fed from one belt, coal from a belt of their own, products into chests. "
                "With resource iron-plate it makes STEEL by belt (iron plates linked in like any input, steel "
                "into chests kits and links take from): the way to the silo's 1000 steel and purple science's "
                "rails. With an ore it is the base end of an outpost's trunk (the outpost goal builds that one). "
                "Once advanced-material-processing-2 is researched its furnaces are electric (no coal belt). "
                "args: {resource, count (furnaces), toward: [x, y]}")

    @staticmethod
    def _into(p: dict) -> str:
        return p.get("into") or ("chest" if p["resource"] == "coal" else "furnace")

    @staticmethod
    def furnace(w, p: dict | None = None, n: int | None = None) -> str:
        """Its furnaces: electric once unlocked and obtainable (modules.furnace_choice), else steel or stone."""
        p = p or {}
        if n is None:
            n = max(1, min(24, int(p.get("count", 8) or 8)))
        return furnace_choice(w, p, n)

    def electric(self, w, p: dict) -> bool:
        return self.layout(w, p) != "chest" and self.furnace(w, p) == ELECTRIC_FURNACE

    def layout(self, w, p: dict) -> str:
        """chest (depot chests off the trunk), furnace (a product chest per furnace) or line (every furnace's
        product onto one belt down the column): an ore column is always a line. Its chests would be boxed in
        (plate inserter east, coal belt west, the next chest north and south): no link's inserter and first belt
        fit beside any but the end ones. Run 20261125-164938: columns 30 and 32, built before logistics, held
        112 plates a minute each that no link could ever take, and the science factories were rebuilt next to
        them four times in vain."""
        into = self._into(p)
        # steel stays in chests: the crew takes it from them for its own crafting (a line would carry it away)
        if into == "furnace" and p["resource"] in ORES and p.get("line", True):
            return "line"
        return into

    def kit(self, w, base, p):
        n = max(1, min(24, int(p.get("count", 8))))
        lay = self.layout(w, p)
        if lay == "chest":
            return {"iron-chest": n, "inserter": n, "transport-belt": n + 2, POLE: n // 4 + 2}
        if self.furnace(w, p, n) == ELECTRIC_FURNACE:
            # three rows a furnace: the trunk and (a line column) the line run 3n tiles; no coal belt, no
            # long-handed inserters; a pole on each side of every second furnace
            out = {ELECTRIC_FURNACE: n, "inserter": 2 * n, "transport-belt": 3 * n + 4, POLE: 2 * (n // 2 + 1) + 2}
            if lay == "line":
                out["transport-belt"] += 3 * n + 3
            else:
                out["iron-chest"] = n
            return out
        out = {self.furnace(w, p, n): n, "inserter": 2 * n, "long-handed-inserter": n, "iron-chest": n,
               "transport-belt": 4 * n + 4, POLE: n + 2}
        if lay == "line":
            out.pop("iron-chest")
            out["transport-belt"] += 2 * n + 3 + 3 * ((n + 1) // 2)    # its pole rows: trunk, line and coal belt
        return out

    # A line column has no free tile beside its plate and coal inserters (the line belt runs at bx - 5, the coal
    # belt at bx - 6, the furnaces at bx - 3..bx - 2): a pole at (bx - 1, y + 1) does not reach the bx - 4
    # inserters, so half its inserters stood dark (run 20261122-133537: column 33, 30 machines no_power, no plate
    # ever came out). So a line column leaves a free row after the first furnace and then after every second one,
    # and a pole there at bx - 3 covers both inserter columns of the furnaces above and below it.
    @staticmethod
    def furnace_rows(n: int, into: str, electric: bool = False) -> tuple[list[int], list[int], int]:
        """(each furnace's first row, the pole rows between them, rows in all) from the column's top row 0. An
        electric column: three rows a furnace, its poles beside the inserters (no rows of their own)."""
        if into == "chest":
            return list(range(n)), [], n
        if electric:
            return [3 * k for k in range(n)], [], 3 * n
        if into != "line":
            return [2 * k for k in range(n)], [], 2 * n
        ys = [2 * k + (k + 1) // 2 for k in range(n)]
        gaps = [ys[k] + 2 for k in range(0, n, 2)]
        return ys, gaps, 2 * n + (n + 1) // 2

    def tiles(self, bx: int, by: int, n: int, into: str, electric: bool = False) -> set:
        electric = electric and into != "chest"
        rows = self.furnace_rows(n, into, electric)[2]
        xs = range(bx - 2, bx + 1) if into == "chest" else range(bx - 6, bx + 1)
        out = {(x, y) for x in xs for y in range(by, by + rows)}
        out |= {(bx, by - 1), (bx, by - 2)}
        if into != "chest" and not electric:     # its coal port
            out |= {(bx - 6, by - 1), (bx - 6, by - 2)}
        if into in ("line", "chest"):            # where the line's (a coal depot's trunk's) first link continues on
            lx = bx if into == "chest" else bx - 6 if electric else bx - 5
            out |= {(lx, by + rows), (lx, by + rows + 1)}
        return out

    def foot(self, w, p, bx: int, by: int, n: int) -> tuple[int, int]:
        """The tile a column at (bx, by) of n furnaces hands its plates on from: its line's start (the first tile a
        link lays), or for chests the middle of its foot."""
        into, elec = self.layout(w, p), self.electric(w, p)
        rows = self.furnace_rows(n, into, elec and into != "chest")[2]
        if into == "line":
            return (bx - 6 if elec else bx - 5), by + rows
        return bx - 3, by + rows

    @staticmethod
    def _ore_tiles(w) -> set:
        res = getattr(w, "resources", None) or {}
        return set().union(*[set(t) for k, t in res.items() if k != "crude-oil"]) if res else set()

    def spot_ok(self, w, p, bx: int, by: int, n: int, ore=None, avoid=()) -> bool:
        """May a column of n furnaces stand at (bx, by): its ground free, off ore, off fields set aside, and off
        `avoid` (a port's end and approach)?"""
        into, elec = self.layout(w, p), self.electric(w, p)
        area = self.tiles(bx, by, n, into, elec)
        if ore is None:
            ore = self._ore_tiles(w)
        return not (area & set(avoid)) and w.free(area) and not (area & ore) and not reserved(w, area)

    def spots_near(self, w, base, p, target, reach: int, limit: int = 4, avoid=()) -> list[tuple[int, int, int]]:
        """Spots (bx, by, n) whose foot (where the plates leave) is within `reach` tiles (Manhattan) of `target`,
        nearest first, at most `limit`: a column whose plate line is a few belts from a port (the bus head), where
        find_spot's 12-tile rings only look near the column's corner."""
        n = max(1, min(24, int(p.get("count", 8))))
        tx, ty = int(target[0]), int(target[1])
        fx0, fy0 = self.foot(w, p, 0, 0, n)            # the foot's offset from (bx, by)
        survey = getattr(w, "survey_area", None)
        if survey is not None:
            survey(tx, ty - fy0 // 2, half=max(16, fy0 // 2 + reach), step=32)
        ore = self._ore_tiles(w)
        cands = sorted(((tx + dx, ty + dy) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                        if 0 < abs(dx) + abs(dy) <= reach), key=lambda f: (abs(f[0] - tx) + abs(f[1] - ty), f))
        out = []
        for fx, fy in cands:
            bx, by = fx - fx0, fy - fy0
            if self.spot_ok(w, p, bx, by, n, ore=ore, avoid=avoid):
                out.append((bx, by, n))
                if len(out) >= limit:
                    break
        return out

    def find_spot(self, w, base, p, skip=()) -> tuple[int, int, int] | None:
        """Where the column goes, without placing anything: (bx, by, furnaces), or None. `skip`: spots (bx, by)
        a caller already ruled out (no trunk route into them, say)."""
        r, into = p["resource"], self.layout(w, p)
        n = max(1, min(24, int(p.get("count", 8))))
        elec = self.electric(w, p)
        home = tuple(p.get("near") or base.centre or w.pos)     # where its inputs are, when known
        toward = tuple(p.get("toward") or home)
        skip = {tuple(s) for s in skip}
        # never on ore: a column beside a field (or anywhere) would sit on the vein it is meant to serve
        ore = set().union(*[t for k, t in (getattr(w, "resources", {}) or {}).items() if k != "crude-oil"])             if getattr(w, "resources", None) else set()
        at = p.get("at")                                       # a spot checked before (Crew.outpost_probe)
        if at is not None:
            bx, by = int(at[0]), int(at[1])
            if self.spot_ok(w, p, bx, by, n, ore=ore):
                return bx, by, n
        for size in range(n, 0, -1):
            for ring in range(1, 9):
                rr = 12 * ring
                cands = [(int(home[0] + dx), int(home[1] + dy)) for dx in range(-rr, rr + 1, 12)
                         for dy in range(-rr, rr + 1, 12) if max(abs(dx), abs(dy)) == rr]
                for bx, by in sorted(cands, key=lambda q: (math.dist(q, home) * 0.6 + math.dist(q, toward) * 0.4)):
                    if (bx, by) in skip:
                        continue
                    area = self.tiles(bx, by, size, into, elec)
                    w.survey_area(bx - 3, by + size, half=max(12, size + 6), step=32)
                    if w.free(area) and not (area & ore) and not reserved(w, area):
                        return bx, by, size
        return None

    def build(self, w, base, p):
        r, into = p["resource"], self.layout(w, p)
        if not base.powered_poles():
            raise BuildError("a smelting column needs power: build steam_power first")
        trunk = bool(p.get("trunk", r in ORES))               # fed by an outpost, not by the link step
        found = self.find_spot(w, base, p)
        if found is None:
            raise BuildError(f"no clear ground near the base for a smelting column of "
                             f"{max(1, min(24, int(p.get('count', 8))))}")
        bx, by, n = found
        if self.electric(w, p):
            return self._build_electric(w, base, p, bx, by, n, trunk)
        fys, gaps, rows = self.furnace_rows(n, into)
        site = Site(self.name, {"resource": r, "count": n, "into": into}, (bx - 2.5, by + rows / 2))
        for t in range(rows):                          # the trunk's last stretch: down the column
            w.place("transport-belt", bx + 0.5, by + t + 0.5, "south", {(bx, by + t)})
        product = PRODUCT.get(r, r) if into != "chest" else r
        fur = self.furnace(w, p)
        if fur == ELECTRIC_FURNACE:                    # (fewer than asked would be obtainable: burners all the same)
            fur = burner_furnace(getattr(w, "kn", None), w, n)
        for k in range(n):
            self._burner_unit(w, site, bx, by, k, fys, into, fur, product)
        for g in gaps:                              # a line column's pole rows: its belts run on through them
            self._pole_row(w, site, bx, by + g)
        self._fill_poles(w, site, self._burner_elec(bx, by, range(n), fys, into),
                         "the smelting column's layout leaves {n} machine(s) outside every pole's supply area")
        if into == "line":
            tiles = [(bx - 5, by + t) for t in range(rows)]
            start = (bx - 5, by + rows)
            lanes = getattr(w, "lanes", None)
            if lanes is not None:
                lanes |= {(bx - 5, by + rows + k) for k in range(3)}
            each = (FURNACE_IN.get(fur, 18.75) / 5) if r == "iron-plate" else FURNACE_IN.get(fur, 18.75)
            site.params["line"] = line_record(product, tiles, "south", start, each * n)
        elif r == "coal" and p.get("line", True) and lines_ready(getattr(w, "kn", None)):
            self.coal_line(w, site, bx, by, rows)
        per_in = 0.0 if trunk else round(FURNACE_IN.get(fur, 18.75) * n, 1)
        ports = [{"item": r, "end": [bx, by - 1], "approach": [bx, by - 2], "fed": None, "per_minute": per_in,
                  **({"trunk": True} if trunk else {})}]
        if into != "chest":
            ports.append({"item": "coal", "end": [bx - 6, by - 1], "approach": [bx - 6, by - 2], "fuel": True,
                          "per_minute": round(1.4 * n, 1), "fed": None})
            site.params["fuel"] = "belt" if coal_belts_ready(getattr(w, "kn", None)) else "hand"
        if p.get("outpost") is not None:            # a rebuild of an outpost's column: the same outpost feeds it
            site.params["outpost"] = p["outpost"]
        site.params["ports"] = ports
        for pt in ports:
            w.keepout |= {tuple(pt["end"]), tuple(pt["approach"])}
        return site

    @staticmethod
    def coal_line(w, site, bx: int, by: int, rows: int) -> None:
        """A coal depot's trunk is a line: its coal runs on past the crew's chests. Each chest was a source of its
        own, an inserter's worth a belt, so an outpost of 10 drills fed one or two ports."""
        lanes = getattr(w, "lanes", None)
        if lanes is not None:
            lanes |= {(bx, by + rows + k) for k in range(3)}
        site.params["line"] = line_record("coal", [(bx, by + t) for t in range(rows)], "south", (bx, by + rows),
                                          45.0 * rows)     # until its mine is known (Crew.line_rate)

    # ---------------------------------------------------------------- one furnace of a column (build and grow)
    @staticmethod
    def _burner_unit(w, site, bx: int, by: int, k: int, fys: list, into: str, fur: str | None, product: str) -> None:
        """Furnace k of a burner column (or depot chest k of a chest column): its inserters, its stretch of line
        and coal belt, and the poles of its pattern."""
        if into == "chest":
            y = by + k
            w.place("inserter", bx - 0.5, y + 0.5, "east", {(bx - 1, y)})         # picks from the belt
            w.place("iron-chest", bx - 1.5, y + 0.5, "north", {(bx - 2, y)})
            site.chests.append((bx - 1.5, y + 0.5, product))
            if k % 4 == 0 and w.free({(bx - 3, y)}):
                w.place(POLE, bx - 2.5, y + 0.5, "north", {(bx - 3, y)})
                site.poles.append((bx - 3, y))
            return
        y = by + fys[k]
        ftiles = {(bx - 3, y), (bx - 2, y), (bx - 3, y + 1), (bx - 2, y + 1)}
        w.place(fur, bx - 2.0, y + 1.0, "north", ftiles)
        site.burners.append((bx - 2.0, y + 1.0))
        site.plate_furnaces.append((bx - 2.0, y + 1.0, product))
        w.fuel(bx - 2.0, y + 1.0, 5)
        w.place("inserter", bx - 0.5, y + 0.5, "east", {(bx - 1, y)})             # ore off the trunk
        w.place("inserter", bx - 3.5, y + 0.5, "east", {(bx - 4, y)})             # plates out of the furnace
        if into == "line":                      # onto the column's line, two tiles per furnace
            for t in ((bx - 5, y), (bx - 5, y + 1)):
                w.place("transport-belt", t[0] + 0.5, t[1] + 0.5, "south", {t})
        else:
            w.place("iron-chest", bx - 4.5, y + 0.5, "north", {(bx - 5, y)})
            site.chests.append((bx - 4.5, y + 0.5, product))
        w.place("long-handed-inserter", bx - 3.5, y + 1.5, "west", {(bx - 4, y + 1)})   # coal from 2 west
        for t in ((bx - 6, y), (bx - 6, y + 1)):
            w.place("transport-belt", t[0] + 0.5, t[1] + 0.5, "south", {t})
        if k % 2 == 0 and into != "line":
            for q in ((bx - 1, y + 1), (bx - 5, y + 1)):
                if w.free({q}):
                    w.place(POLE, q[0] + 0.5, q[1] + 0.5, "north", {q})
                    site.poles.append(q)

    @staticmethod
    def _pole_row(w, site, bx: int, y: int) -> None:
        """A line column's pole row: its line and coal belt run on through it, a pole between the furnaces."""
        for t in ((bx - 5, y), (bx - 6, y)):
            w.place("transport-belt", t[0] + 0.5, t[1] + 0.5, "south", {t})
        q = (bx - 3, y)
        w.place(POLE, q[0] + 0.5, q[1] + 0.5, "north", {q})
        site.poles.append(q)

    @staticmethod
    def _electric_unit(w, site, bx: int, by: int, k: int, fys: list, into: str, product: str) -> None:
        """Electric furnace k of an electric column: its two inserters, its line stretch or chest, its poles."""
        y = by + fys[k]
        ftiles = {(bx + dx, y + dy) for dx in (-4, -3, -2) for dy in (0, 1, 2)}
        w.place(ELECTRIC_FURNACE, bx - 2.5, y + 1.5, "north", ftiles)
        site.plate_furnaces.append((bx - 2.5, y + 1.5, product))
        w.place("inserter", bx - 0.5, y + 1.5, "east", {(bx - 1, y + 1)})             # ore off the trunk
        w.place("inserter", bx - 4.5, y + 1.5, "east", {(bx - 5, y + 1)})             # plates out of the furnace
        if into == "line":
            for dy in (0, 1, 2):
                w.place("transport-belt", bx - 5.5, y + dy + 0.5, "south", {(bx - 6, y + dy)})
        else:
            w.place("iron-chest", bx - 5.5, y + 1.5, "north", {(bx - 6, y + 1)})
            site.chests.append((bx - 5.5, y + 1.5, product))
        if k % 2 == 0:
            for q in ((bx - 1, y + 2), (bx - 5, y + 2)):
                if w.free({q}):
                    w.place(POLE, q[0] + 0.5, q[1] + 0.5, "north", {q})
                    site.poles.append(q)

    @staticmethod
    def _burner_elec(bx: int, by: int, ks, fys: list, into: str) -> list:
        """The inserter tiles of these furnaces (depot chests) of a burner column: what its poles must reach."""
        if into == "chest":
            return [(bx - 1, by + k) for k in ks]
        return [(bx - 1, by + fys[k]) for k in ks] + [(bx - 4, by + fys[k] + dy) for k in ks for dy in (0, 1)]

    @staticmethod
    def _electric_elec(bx: int, by: int, ks, fys: list) -> list:
        return [(bx - 1, by + fys[k] + 1) for k in ks] + [(bx - 5, by + fys[k] + 1) for k in ks]

    @staticmethod
    def _fill_poles(w, site, elec: list, refusal: str) -> None:
        """A pole for each inserter the layout's poles do not reach (taken ground): any free spot near it."""
        for t in uncovered(elec, site.poles):
            if not uncovered([t], site.poles):
                continue
            q = next((q for q in sorted(((t[0] + dx, t[1] + dy) for dx in range(-2, 3) for dy in range(-2, 3)),
                                        key=lambda q: abs(q[0] - t[0]) + abs(q[1] - t[1]))
                      if w.free({q})), None)
            if q is not None:
                w.place(POLE, q[0] + 0.5, q[1] + 0.5, "north", {q})
                site.poles.append(q)
        dark = uncovered(elec, site.poles)
        if dark:
            raise BuildError(refusal.format(n=len(dark)) + f" (first at {dark[0]})")

    # ---------------------------------------------------------------- growing a column at its foot
    # A field that grows (Outpost.grow_plan) must not mine ore nobody smelts. Its column's top is where the trunk
    # and the coal belt come in, so it grows at the foot: the trunk runs on down it, and the coal belt and the
    # line with it. A line column's foot is where its plates leave: once a belt takes them from there (or a
    # consumer taps the line) the foot is that belt's, and the column stays as it is (a field of its own, with a
    # column of its own, is the way to more then).
    COLUMN_MAX = 24             # furnaces of a column at most (as built: find_spot, kit)

    @staticmethod
    def frame(col) -> tuple[int, int] | None:
        """(bx, by) of a built column: its ore port's belt end is (bx, by - 1). None: no ore port."""
        port = next((pt for pt in col.params.get("ports", []) if pt.get("item") and not pt.get("fuel")), None)
        if port is None:
            return None
        return int(port["end"][0]), int(port["end"][1]) + 1

    @staticmethod
    def furnace_of(col) -> str | None:
        """The kind of furnace a column's new furnaces get: what it has (None: a depot chest column)."""
        if (col.params.get("into") or "") == "chest":
            return None
        return next((e[0] for e in col.entities if e[0] in FURNACE_IN),
                    col.params.get("furnace") or "stone-furnace")

    def ore_in(self, col, add: int | None = None) -> float:
        """Ore a minute the column takes in (two stone a brick; a depot chest's inserter 45, as
        Crew._finish_outpost_once sizes them), or what `add` more furnaces of its kind would take."""
        fur = self.furnace_of(col)
        stone = 2.0 if col.params.get("resource") == "stone" else 1.0
        if add is not None:
            return 45.0 * add if fur is None else FURNACE_IN.get(fur, 18.75) * add * stone
        if fur is None and col.params.get("line"):     # its trunk runs on through it: all it carries
            return BELT_PER_MIN
        if fur is None:
            return 45.0 * int(col.params.get("count") or 0)
        have = [FURNACE_IN[e[0]] for e in col.entities if e[0] in FURNACE_IN]
        if not have:
            have = [FURNACE_IN.get(fur, 18.75)] * int(col.params.get("count") or 0)
        return sum(have) * stone

    def grow_why(self, w, col, add: int, linked: bool = False, ignore=()) -> str | None:
        """Why the column cannot get `add` more furnaces at its foot (None: it can). `linked`: a belt takes its
        line on from its foot, or a consumer taps the line. `ignore`: tiles that count as free (the belt from its
        foot into the bus head, which is taken up and laid again around the grown column: Crew._grow_head_column)."""
        ignore = {tuple(t) for t in ignore}
        fr = self.frame(col)
        into = col.params.get("into") or self._into(col.params)
        n = int(col.params.get("count") or 0)
        if fr is None or n <= 0:
            return "its ore port is not known"
        if n + add > self.COLUMN_MAX:
            return f"it has {n} furnaces, {self.COLUMN_MAX} at most"
        if into == "chest" and col.params.get("line"):
            return "its trunk runs on at its foot: nothing to grow"
        if into == "line" and linked:
            return "its plate line is belted on from its foot"
        bx, by = fr
        elec = self.furnace_of(col) == ELECTRIC_FURNACE
        old, new = self.tiles(bx, by, n, into, elec), self.tiles(bx, by, n + add, into, elec)
        foot: set = set()
        if into == "line":                             # its line's way on: the column's own lane until now
            lx, rows = (bx - 6 if elec else bx - 5), self.furnace_rows(n, into, elec)[2]
            foot = {(lx, by + rows), (lx, by + rows + 1), (lx, by + rows + 2)}
        need = ((new - old) | foot) - ignore
        res = getattr(w, "resources", None) or {}
        ore = set().union(*[set(t) for k, t in res.items() if k != "crude-oil"]) if res else set()
        if need & ore:
            return "the ground below its foot is ore"
        if reserved(w, need):
            return "the ground below its foot is set aside for an ore field"
        lane_ok = getattr(w, "free_belt", None) or (lambda t: w.free({t}))
        for t in sorted(need, key=lambda q: (q[1], q[0])):
            if not (lane_ok(t) if t in foot else w.free({t})):
                return f"the ground below its foot is taken (at {t})"
        return None

    def grow_kit(self, col, add: int) -> dict:
        """What `add` more furnaces at the column's foot take."""
        into = col.params.get("into") or self._into(col.params)
        n = int(col.params.get("count") or 0)
        fur = self.furnace_of(col)
        elec = fur == ELECTRIC_FURNACE
        rows = self.furnace_rows(n + add, into, elec)[2] - self.furnace_rows(n, into, elec)[2]
        if fur is None:
            return {"iron-chest": add, "inserter": add, "transport-belt": rows, POLE: add // 4 + 2}
        line = into == "line"
        if elec:
            out = {ELECTRIC_FURNACE: add, "inserter": 2 * add, "transport-belt": rows * (2 if line else 1),
                   POLE: 2 * (add // 2 + 1) + 2}
        else:
            out = {fur: add, "inserter": 2 * add, "long-handed-inserter": add,
                   "transport-belt": rows * (3 if line else 2), POLE: add + 2}
        if not line:
            out["iron-chest"] = add
        return out

    def grow_place(self, w, col, add: int) -> int:
        """`add` more furnaces (depot chests) at the column's foot, in its own pattern, booked on the site (its
        count, line, coal port): what grow_why allowed. Returns the furnaces added."""
        bx, by = self.frame(col)
        into = col.params.get("into") or self._into(col.params)
        n = int(col.params.get("count") or 0)
        fur = self.furnace_of(col)
        elec = fur == ELECTRIC_FURNACE
        fys, gaps, rows = self.furnace_rows(n + add, into, elec)
        _, gaps0, rows0 = self.furnace_rows(n, into, elec)
        r = col.params.get("resource")
        product = PRODUCT.get(r, r) if into != "chest" else r
        for t in range(rows0, rows):                   # the trunk runs on down the column
            w.place("transport-belt", bx + 0.5, by + t + 0.5, "south", {(bx, by + t)})
        ks = range(n, n + add)
        if elec:
            for k in ks:
                self._electric_unit(w, col, bx, by, k, fys, into, product)
            self._fill_poles(w, col, self._electric_elec(bx, by, ks, fys),
                             "the column's new furnaces leave {n} inserter(s) outside every pole's supply area")
        else:
            for k in ks:
                self._burner_unit(w, col, bx, by, k, fys, into, fur, product)
            for g in gaps:
                if g not in gaps0:
                    self._pole_row(w, col, bx, by + g)
            self._fill_poles(w, col, self._burner_elec(bx, by, ks, fys, into),
                             "the column's new furnaces leave {n} machine(s) outside every pole's supply area")
        p = col.params
        p["count"] = n + add
        col.centre = (bx - 2.5, by + rows / 2)
        if into == "line" and p.get("line"):
            lx = bx - 6 if elec else bx - 5
            taps = p["line"].get("taps", 0)
            p["line"].update(line_record(product, [(lx, by + t) for t in range(rows)], "south", (lx, by + rows),
                                         FURNACE_IN.get(fur, 18.75) * (n + add)))
            p["line"]["taps"] = taps
            lanes = getattr(w, "lanes", None)
            if lanes is not None:
                lanes |= {(lx, by + rows + k) for k in range(3)}
        for pt in p.get("ports", []):
            if pt.get("fuel"):
                pt["per_minute"] = round(1.4 * (n + add), 1)
        return add

    def _build_electric(self, w, base, p, bx: int, by: int, n: int, trunk: bool) -> Site:
        """An electric column: the trunk (or the ore link) down column bx, an inserter at bx - 1 lifts ore into a
        3x3 electric furnace (bx - 4..bx - 2, three rows each), an inserter at bx - 5 lifts its plates onto the line
        (or into a chest) at bx - 6. Poles at bx - 1 and bx - 5 beside every second furnace's inserters reach both
        furnaces' inserters and the furnaces (6 rows apart: within a small pole's wire). No coal port, no fuel."""
        r, into = p["resource"], self.layout(w, p)
        fys, _, rows = self.furnace_rows(n, into, electric=True)
        site = Site(self.name, {"resource": r, "count": n, "into": into, "furnace": ELECTRIC_FURNACE,
                                "fuel": "electric"}, (bx - 2.5, by + rows / 2))
        for t in range(rows):
            w.place("transport-belt", bx + 0.5, by + t + 0.5, "south", {(bx, by + t)})
        product = PRODUCT.get(r, r)
        for k in range(n):
            self._electric_unit(w, site, bx, by, k, fys, into, product)
        self._fill_poles(w, site, self._electric_elec(bx, by, range(n), fys),
                         "the electric smelting column's layout leaves {n} inserter(s) outside every pole's supply "
                         "area")
        if into == "line":
            tiles = [(bx - 6, by + t) for t in range(rows)]
            start = (bx - 6, by + rows)
            lanes = getattr(w, "lanes", None)
            if lanes is not None:
                lanes |= {(bx - 6, by + rows + k) for k in range(3)}
            each = (FURNACE_IN[ELECTRIC_FURNACE] / 5) if r == "iron-plate" else FURNACE_IN[ELECTRIC_FURNACE]
            site.params["line"] = line_record(product, tiles, "south", start, each * n)
        per_in = 0.0 if trunk else round(FURNACE_IN[ELECTRIC_FURNACE] * n, 1)
        ports = [{"item": r, "end": [bx, by - 1], "approach": [bx, by - 2], "fed": None, "per_minute": per_in,
                  **({"trunk": True} if trunk else {})}]
        site.params["ports"] = ports
        if p.get("outpost") is not None:            # an electric swap of an outpost's column: the same outpost
            site.params["outpost"] = p["outpost"]
        for pt in ports:
            w.keepout |= {tuple(pt["end"]), tuple(pt["approach"])}
        return site


# ------------------------------------------------------------------ the long belt between them
def _near_line(t, a, b, width: float) -> bool:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((t[0] - ax) * dx + (t[1] - ay) * dy) / L2))
    return math.dist(t, (ax + u * dx, ay + u * dy)) <= width


# The corridor's half-width along the straight line, tried first. Wider ones (28, 56) reached into ground no look
# had seen (a look covers 32 tiles each side of the line) and cost 97 s of search for one failed outpost.
TRUNK_WIDTH = 12
# What no straight corridor gets past is gone round on a coarse map first: cells of COARSE x COARSE tiles, as far as
# COARSE_MARGIN tiles outside the box of the two ends, then the belt is routed inside COARSE_SPAN cells each side of
# that way (tried in turn). Eval runs of 2026-12-05: the floorplan's slots (no belt crosses one) walled the base off
# from far coal and ore, "no trunk route ... to any of 3 column spots" and "no route inside a corridor along the way".
COARSE = 4
COARSE_MARGIN = 160
COARSE_SPAN = (3, 6)
COARSE_LOOKS = 3                # times the ground along a coarse way is looked at before the belt is routed


def coarse_route(free, start: tuple, goal: tuple, margin: int = COARSE_MARGIN, cell: int = COARSE,
                 under: bool = True) -> list | None:
    """The cells (cx, cy) a long belt passes from `start` to `goal`, or None: an A* over cells, open when any tile
    of it takes a belt (free(t)) and cheaper the more do; with `under`, one closed cell in a straight line is
    crossed as an underground pair would cross it."""
    import heapq
    c0, c1 = (start[0] // cell, start[1] // cell), (goal[0] // cell, goal[1] // cell)
    m = margin // cell
    x0, x1 = min(c0[0], c1[0]) - m, max(c0[0], c1[0]) + m
    y0, y1 = min(c0[1], c1[1]) - m, max(c0[1], c1[1]) + m
    share: dict = {c0: 1.0, c1: 1.0}

    def open_(c) -> float:
        if c not in share:
            share[c] = sum(free((c[0] * cell + i, c[1] * cell + j)) for i in range(cell) for j in range(cell)) \
                / (cell * cell) if x0 <= c[0] <= x1 and y0 <= c[1] <= y1 else 0.0
        return share[c]

    h = lambda c: abs(c[0] - c1[0]) + abs(c[1] - c1[1])
    best, parent, heap = {c0: 0.0}, {c0: None}, [(h(c0), 0.0, c0)]
    while heap:
        _, g, c = heapq.heappop(heap)
        if c == c1:
            out = []
            while c is not None:
                out.append(c)
                c = parent[c]
            return out[::-1]
        if g > best[c]:
            continue
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n, cost = (c[0] + dx, c[1] + dy), 0.0
            if open_(n) <= 0.0:
                n, cost = (n[0] + dx, n[1] + dy), 3.0      # under one closed cell
                if not under or open_(n) <= 0.0:
                    continue
            ng = g + cost + 1.0 + 3.0 * (1.0 - open_(n))
            if ng < best.get(n, 1e18):
                best[n], parent[n] = ng, c
                heapq.heappush(heap, (ng + h(n), ng, n))
    return None


def plan_trunk(crew, start: tuple, port: dict, block: set = frozenset(), ug_reach: int | None = None) -> list | None:
    """The trunk's route: belts from `start` into the port, never over `block` (the inserter that loads it, say):
    inside a corridor along the straight line, else along a coarse way round what blocks that (coarse_route). A
    port with "facing" gets its last belt turned that way (it joins a line from behind: Crew._sideload_ports)."""
    steps = _plan_trunk(crew, start, port, block, ug_reach)
    if steps and port.get("facing"):
        steps[-1] = ("belt", steps[-1][1], port["facing"])
    return steps


def _plan_trunk(crew, start: tuple, port: dict, block: set, ug_reach: int | None) -> list | None:
    from . import belts
    end, appr = tuple(port["end"]), tuple(port["approach"])
    others = {tuple(t) for s, pt in crew.all_ports() if pt is not port for t in (pt["end"], pt["approach"])}
    mine = {start, end, appr}
    ug = "underground-belt" in crew.kn.unlocked
    bad = crew.bad_tiles() if hasattr(crew, "bad_tiles") else crew._bad_belt
    seen: dict = {}

    def ok(t) -> bool:
        if t not in seen:
            seen[t] = (t in mine or (crew._belt_free(t) and t not in others)) and t not in bad and t not in block
        return seen[t]

    def route(free, margin):
        return belts.route_belt(free, start, appr, end, avoid=others - mine, underground=ug, margin=margin,
                                limit=600_000, ug_block=crew.ug_cover() if ug and hasattr(crew, "ug_cover") else None,
                                ug_reach=ug_reach or belts.UG_REACH,
                                ground=belts.ore_ground(crew.w) if hasattr(crew, "w") else None)
    steps = route(lambda t: ok(t) and _near_line(t, start, appr, TRUNK_WIDTH), TRUNK_WIDTH)
    if steps:
        return steps
    w = getattr(crew, "w", None)
    known = getattr(w, "seen", None) if callable(getattr(w, "look", None)) else None
    for rounds in range(COARSE_LOOKS, -1, -1):
        # ground no look has seen yet counts as half open: the way may lead through it, and it is looked at first
        cells = coarse_route(lambda t: ok(t) or 0.5 * (known is not None and t not in known), start, appr,
                             under=ug)
        if not cells:
            break
        dark = [] if known is None else [(cx * COARSE + 2, cy * COARSE + 2) for cx, cy in cells
                                         if any((cx * COARSE + i, cy * COARSE + j) not in known
                                                for i in (0, COARSE - 1) for j in (0, COARSE - 1))]
        if dark and rounds:
            looked: list = []
            for q in dark:
                if all(math.dist(q, e) > 24 for e in looked):
                    looked.append(q)
                    try:
                        w.look(*q, radius=32)
                    except BuildError:
                        pass
            seen.clear()
            continue
        for span in COARSE_SPAN:
            near = {(cx + i, cy + j) for cx, cy in cells for i in range(-span, span + 1) for j in range(-span, span + 1)}
            xs, ys = [c[0] for c in near], [c[1] for c in near]
            margin = COARSE + max(min(start[0], appr[0]) - COARSE * min(xs), COARSE * max(xs) - max(start[0], appr[0]),
                                  min(start[1], appr[1]) - COARSE * min(ys), COARSE * max(ys) - max(start[1], appr[1]))
            steps = route(lambda t: ok(t) and (t[0] // COARSE, t[1] // COARSE) in near, margin)
            if steps:
                return steps
        break
    return None


def lay_trunk(crew, outpost: Site, column: Site, target: dict | None = None, joins: dict | None = None) -> dict:
    """Survey along the line, route the trunk, lay it (taken up again if the game refuses a tile), and record
    it as a link of kind trunk into the column's ore port. With `target` (a side-join spot of `joins`, the
    column's own trunk: Crew._sideload_ports) the trunk runs into that trunk's side instead: a second field
    feeding the same column at the bus head, one ore belt home, not a column of its own (run 20261130-103306:
    5 iron-ore trunks into 5 columns)."""
    from . import belts
    head, d = tuple(outpost.params["head"]), outpost.params["head_dir"]
    vx, vy = belts.VEC[d]
    start = (head[0] + vx, head[1] + vy)
    port = target or next(pt for pt in column.params.get("ports", []) if pt.get("trunk"))
    appr = tuple(port["approach"])
    n = max(1, int(math.dist(start, appr) // 40))
    crew.w.doing(f"surveying a trunk belt from outpost {outpost.id} to site {column.id}")
    for k in range(n + 1):
        x, y = start[0] + (appr[0] - start[0]) * k / n, start[1] + (appr[1] - start[1]) * k / n
        try:
            crew.w.look(x, y, radius=32)
        except BuildError:
            pass
    # the belt tier its flow needs: yellow carries 900 a minute; a bigger field's trunk gets a faster belt (whose
    # undergrounds also reach farther) once researched
    bt = belts.tier(getattr(crew.kn, "unlocked", None), float(outpost.params.get("per_minute") or 0))
    steps = plan_trunk(crew, start, port, ug_reach=bt["ug_reach"])
    if not steps:
        raise BuildError(f"no trunk route from outpost {outpost.id} to site {column.id} "
                         f"({round(math.dist(start, appr))} tiles"
                         + ("" if "underground-belt" in crew.kn.unlocked else "; research logistics for undergrounds")
                         + ")")
    need = belts.count(steps, bt)
    crew.unlock_items([k for k, v in need.items() if v])
    make_for = getattr(crew, "make_for", None)        # what is on hand counts (no kit on top of a hoard)
    (make_for or (lambda k: crew.make(k, extra=True)))({k: v for k, v in need.items() if v})
    ents: list = []
    crew.w.recorder = ents
    try:
        with belts.job_for(crew.w, [port.get("item") or outpost.params.get("resource")], belts.tiles_of(steps),
                           belts.link_joins(steps, from_belt=True, tail=head)):   # it runs on from the head
            belts.lay_belt(crew.w, steps, bt)
    except BuildError as exc:
        crew.w.recorder = None
        bad = getattr(exc, "tile", None)
        if bad is not None:
            (getattr(crew, "ban_tile", None) or (lambda t: crew._bad_belt.add(tuple(t))))(bad)
        crew._undo(ents)
        raise
    finally:
        crew.w.recorder = None
    rec = {"source": head, "to_site": column.id, "item": port["item"], "belts": len(steps), "kind": "trunk",
           "port": port, "steps": steps, "ins": None, "entities": ents, "from": f"outpost site {outpost.id}",
           "minute": crew._minute(), "outpost": outpost.id, "belt_tier": bt["belt"],
           **({"joins": list(joins["source"])} if joins is not None else {})}
    crew._register(rec)
    outpost.params["trunk_to"] = column.id
    if joins is None:                                  # a joined field leaves the column its first outpost
        column.params["outpost"] = outpost.id
    tiles = set(belts.tiles_of(steps))
    side = {(tx + dx, ty + dy) for tx, ty in tiles for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))} - tiles
    if hasattr(crew, "_reserve_margin"):
        crew._reserve_margin(outpost, side | set(getattr(crew, "site_lanes", {}).get(outpost.id, [])))
    return rec


def _register() -> None:
    from .modules import MODULES
    for m in (Outpost(), SmelterColumn()):
        MODULES.setdefault(m.name, m)


_register()
