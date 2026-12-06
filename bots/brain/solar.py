"""Solar power: a field of solar panels (and accumulators once they can be had) on free land, wired to the grid.

Steam is the default; a solar field is the fix once accumulators can be had (solar-energy and
electric-energy-accumulators researched, batteries to hand), or when steam cannot grow (a steam station failed
lately: no shore, no room, no path; or coal is short), see power_fix. A panel gives 60 kW at noon and 42 kW over a
whole day; ACC_PER_PANEL accumulators per panel carry the night. Only panels that accumulators back count as
capacity (solar_kw); the rest (solar_day_kw) cover the day and save coal, while at night steam carries the base.

The field is a grid of 3 x 3 cells, two cells either side of a column of small poles (one pole per row of cells):
every panel and accumulator touches a pole's 5 x 5 supply area, and the poles are 7 tiles apart across and 3 down,
inside a small pole's wire reach. It goes on free land (World.free keeps it off the floorplan's slots and spine),
off ore, out of the band ahead of the spine's end (where the spine grows), as near the grid's poles as fits; the
crew's connect step wires it in. Its parts come from the crew's kit (Crew.make: the mall, storage, hand-crafting).
"""

from __future__ import annotations

import math

from .modules import Module, Site, reserved
from .world import BuildError

NAME = "solar_field"
PANEL, ACC, POLE = "solar-panel", "accumulator", "small-electric-pole"
PANEL_KW = 42.0               # a panel's average over a day (60 kW peak, nothing at night)
PANEL_PEAK_KW = 60.0
ACC_PER_PANEL = 0.84          # accumulators per panel for steady power through the night
SOLAR_TECH, ACC_TECH = "solar-energy", "electric-energy-accumulators"
MIN_PANELS, MAX_PANELS = 10, 40   # one field: 420 kW to 1.7 MW on average
CELL, COLS = 3, 7             # a cell is 3 x 3; a pole column with a cell either side is 7 wide
STEAM_FAIL_MIN = 60.0         # a steam station that failed this recently: steam cannot grow for now
DAY_SHARE = 0.5               # panels with no accumulators behind them: at most this share of what the base draws
AHEAD_CELLS = 4               # spine cells ahead of its end kept free for its growth
WINDOW = 40                   # tiles each side of a candidate place searched for room


def shape(n: int) -> tuple[int, int]:
    """(pole columns, rows) of a field holding n cells, about square."""
    b = max(1, math.ceil(math.sqrt(3 * n / 14)))
    return b, max(1, math.ceil(n / (2 * b)))


def layout(x0: int, y0: int, panels: int, accs: int) -> list[tuple[str, int, int]]:
    """Every building of a field with its top-left tile at (x0, y0): (name, left, top). Poles first, then the
    cells row by row, panels before accumulators; an accumulator sits on the side of its cell by the pole."""
    b, r = shape(panels + accs)
    out = [(POLE, x0 + COLS * i + CELL, y0 + CELL * j + 1) for j in range(r) for i in range(b)]
    left = [PANEL] * panels + [ACC] * accs
    for j in range(r):
        for i in range(b):
            for side in (0, 1):
                if not left:
                    return out
                what = left.pop(0)
                cx, cy = x0 + COLS * i + side * (CELL + 1), y0 + CELL * j
                if what == ACC:
                    cx += 1 - side            # the 2 x 2 accumulator touches the pole column
                out.append((what, cx, cy))
    return out


def footprint(name: str, x: int, y: int) -> set[tuple[int, int]]:
    n = {PANEL: 3, ACC: 2}.get(name, 1)
    return {(x + dx, y + dy) for dx in range(n) for dy in range(n)}


def size(panels: int, accs: int) -> tuple[int, int]:
    b, r = shape(panels + accs)
    return COLS * b, CELL * r


def _spine_ahead(w) -> list[tuple[int, int, int, int]]:
    """Boxes ahead of the spine's end, with the slots either side: where the floorplan grows next."""
    try:
        from atlas.layout.floorplan import SLOT_D, SPINE_W
    except Exception:  # noqa: BLE001 - atlas absent: its sizes
        SLOT_D, SPINE_W = 34, 40
    sp = (getattr(w.__dict__.get("zones"), "corridors", None) or {}).get("spine")
    if sp is None or not getattr(sp, "cells", None) or not getattr(sp, "cell_dirs", None):
        return []
    (cx, cy), (dx, dy) = sp.cells[-1], sp.cell_dirs[-1]
    m = SLOT_D + 4
    return [(cx + dx * SPINE_W * k - m, cy + dy * SPINE_W * k - m, cx + dx * SPINE_W * k + SPINE_W + m,
             cy + dy * SPINE_W * k + SPINE_W + m) for k in range(1, AHEAD_CELLS + 1)]


class SolarField(Module):
    name = NAME
    describe = ("a solar field: solar panels (42 kW each over a day, 60 kW at noon) and accumulators (0.84 a "
                "panel for the night, once electric-energy-accumulators is researched and batteries can be had) on "
                "free land off the floorplan, wired to the grid. No fuel, no water: the power fix once solar-energy "
                "is researched, or when steam cannot grow (no shore, no room, coal short). args: {panels: "
                f"{MIN_PANELS}-{MAX_PANELS}, accumulators: 0-{round(MAX_PANELS * ACC_PER_PANEL)}}}")

    @staticmethod
    def counts(p: dict) -> tuple[int, int]:
        n = max(MIN_PANELS, min(MAX_PANELS, int(p.get("panels") or 20)))
        return n, max(0, min(round(MAX_PANELS * ACC_PER_PANEL), int(p.get("accumulators") or 0)))

    def kit(self, w, base, p):
        n, a = self.counts(p)
        b, r = shape(n + a)
        kit = {PANEL: n, POLE: b * r + 2}       # two spare poles for the bridge's first hop
        if a:
            kit[ACC] = a
        return kit

    def build(self, w, base, p):
        n, a = self.counts(p)
        anchors = base.powered_poles()
        if not anchors:
            raise BuildError("a solar field joins the grid: build steam_power first")
        wd, ht = size(n, a)
        spot = self.find_spot(w, base, wd, ht, anchors)
        if spot is None:
            raise BuildError(f"no free {wd}x{ht} ground for a solar field near the grid (off ore, the floorplan and "
                             "the spine's way ahead)")
        x0, y0 = spot
        site = Site(NAME, {"panels": n, "accumulators": a, "box": [x0, y0, x0 + wd - 1, y0 + ht - 1]},
                    (x0 + wd / 2, y0 + ht / 2))
        for name, x, y in layout(x0, y0, n, a):
            t = footprint(name, x, y)
            k = {PANEL: 1.5, ACC: 1.0}.get(name, 0.5)
            w.place(name, x + k, y + k, "north", t)
            if name == POLE:
                site.poles.append((x, y))
        return site

    def find_spot(self, w, base, wd: int, ht: int, anchors) -> tuple[int, int] | None:
        """The top-left tile of free ground for a wd x ht field (a tile of margin around it), nearest the grid's
        poles, among the most open places around the base."""
        ahead = _spine_ahead(w)
        ore = set().union(*(set(v) for v in w.resources.values())) if getattr(w, "resources", None) else set()
        home = base.centre or w.pos

        def bad(t, seen: bool = True) -> bool:
            return (not w.free((t,), need_seen=seen) or t in ore or reserved(w, (t,))
                    or any(b[0] <= t[0] <= b[2] and b[1] <= t[1] <= b[3] for b in ahead))

        def near_grid(c) -> float:
            return min(math.dist(c, q) for q in anchors)

        cands = []                                   # (rough openness, distance to the grid, centre)
        for r in (30, 50, 70, 95, 120, 150):
            k = max(8, int(2 * math.pi * r / 25))
            for i in range(k):
                c = (int(home[0] + r * math.cos(2 * math.pi * i / k)), int(home[1] + r * math.sin(2 * math.pi * i / k)))
                pts = [(c[0] + dx, c[1] + dy) for dx in range(-wd // 2 - 1, wd // 2 + 2, 3)
                       for dy in range(-ht // 2 - 1, ht // 2 + 2, 3)]
                open_ = sum(not bad(t, seen=False) for t in pts) / len(pts)
                if open_ >= 0.85:
                    cands.append((near_grid(c), c))
        for _, c in sorted(cands)[:6]:
            try:
                w.look(c[0], c[1], radius=32)
            except BuildError:
                continue
            got = self._fit(c, wd, ht, bad)
            if got is not None:
                return got
        return None

    @staticmethod
    def _fit(c, wd: int, ht: int, bad) -> tuple[int, int] | None:
        """The free origin nearest `c` in a window around it whose field and margin are all good ground."""
        x0, y0, n = c[0] - WINDOW, c[1] - WINDOW, 2 * WINDOW + 1
        acc = [[0] * (n + 1) for _ in range(n + 1)]     # prefix sums of bad tiles
        for j in range(n):
            row = 0
            for i in range(n):
                row += bad((x0 + i, y0 + j))
                acc[j + 1][i + 1] = acc[j][i + 1] + row
        best = None
        for j in range(n - ht - 1):
            for i in range(n - wd - 1):
                if acc[j + ht + 2][i + wd + 2] - acc[j][i + wd + 2] - acc[j + ht + 2][i] + acc[j][i]:
                    continue
                o = (x0 + i + 1, y0 + j + 1)
                d = math.dist((o[0] + wd / 2, o[1] + ht / 2), c)
                if best is None or d < best[0]:
                    best = (d, o)
        return best[1] if best else None


# ------------------------------------------------------------------ what the power rules and reports use
def solar_kw(base) -> dict:
    """Panels and accumulators of the fields on the grid. solar_kw: the firm part, panels the accumulators carry
    through the night, at their day's average; solar_day_kw: the other panels' average, day power only (no
    capacity: at night steam carries the base alone)."""
    sites = [s for s in base.of(NAME) if s.powered is not False]
    n = sum(int(s.params.get("panels") or 0) for s in sites)
    a = sum(int(s.params.get("accumulators") or 0) for s in sites)
    firm = min(n, a / ACC_PER_PANEL)
    return {"solar_kw": round(PANEL_KW * firm), "solar_day_kw": round(PANEL_KW * (n - firm)),
            "solar_peak_kw": round(PANEL_PEAK_KW * n), "solar_panels": n, "accumulators": a}


def steam_stuck(crew) -> str:
    """Why steam power cannot grow now ("": it can): a steam station failed lately, or coal is short."""
    try:
        now = float(crew._minute())
    except Exception:  # noqa: BLE001 - stub crews
        now = 0.0
    f = crew.__dict__.get("_steam_failed")
    if f and now - f[0] <= STEAM_FAIL_MIN:
        return f"a steam station failed {now - f[0]:.0f} min ago ({str(f[1])[:80]})"
    try:
        b = crew.coal_budget()
    except Exception:  # noqa: BLE001
        return ""
    if b["burned_per_min"] > 0 and b["net_per_min"] < 0:
        return f"coal is short (mined {b['mined_per_min']}/min, burned {b['burned_per_min']}/min)"
    return ""


def power_fix(crew, short_kw: float = 0.0) -> dict:
    """The build that adds power: a solar field with its accumulators once they can be had; panels alone when steam
    cannot grow (the build researches solar-energy first, once green science is in), while the panels with no
    accumulators stay under DAY_SHARE of what the base draws (they carry nothing at night, and more would only idle
    the engines by day); a steam station otherwise."""
    steam = {"do": "build", "module": "steam_power", "engines": 2}
    kn = getattr(crew, "kn", None)
    done = set(getattr(kn, "researched", None) or ())
    n = max(MIN_PANELS, min(MAX_PANELS, math.ceil(max(0.0, float(short_kw)) / PANEL_KW)))
    a = round(n * ACC_PER_PANEL)
    can = getattr(crew, "can_obtain", None)
    if {SOLAR_TECH, ACC_TECH} <= done and callable(can) and can(ACC, a):
        return {"do": "build", "module": NAME, "panels": n, "accumulators": a}
    if (SOLAR_TECH not in done and "logistic-science-pack" not in done) or not steam_stuck(crew):
        return steam                              # batteries come from a chemical plant: none to be had yet
    try:
        ps = crew.power_status()
        day, draw = ps.get("solar_day_kw", 0), max(ps["demand_kw"], ps.get("expected_kw", 0))
    except Exception:  # noqa: BLE001 - stub crews: no panels yet
        day, draw = 0, 0
    if draw:
        n = min(n, int((DAY_SHARE * draw - day) // PANEL_KW))
    if n < MIN_PANELS:
        return steam                              # day power enough: more panels would not carry the night
    return {"do": "build", "module": NAME, "panels": n, "accumulators": 0}


def what(fix: dict) -> str:
    """A power fix in words, for an alert."""
    return "a solar field" if fix.get("module") == NAME else "more steam power"


def _register() -> None:
    from .modules import MODULES
    MODULES.setdefault(NAME, SolarField())


_register()
