"""The solar field: its layout, where it goes, how power_status counts it, and when the power rules pick it."""

import math
import types

from brain import solar
from brain.assess import power_headroom_alerts
from brain.modules import Base, Site


def _touches(t, pole, half=2):
    return any(abs(x - pole[0]) <= half and abs(y - pole[1]) <= half for x, y in t)


def test_every_panel_and_accumulator_touches_a_pole_and_nothing_overlaps():
    for n, a in ((10, 0), (20, 17), (40, 34)):
        parts = solar.layout(5, -7, n, a)
        poles = [(x, y) for name, x, y in parts if name == solar.POLE]
        assert sum(name == solar.PANEL for name, *_ in parts) == n
        assert sum(name == solar.ACC for name, *_ in parts) == a
        seen = set()
        for name, x, y in parts:
            t = solar.footprint(name, x, y)
            assert not t & seen
            seen |= t
            if name != solar.POLE:
                assert any(_touches(t, p) for p in poles)
        wd, ht = solar.size(n, a)
        assert all(5 <= x < 5 + wd and -7 <= y < -7 + ht for x, y in seen)
        for p in poles:                     # every pole has a neighbour in wire reach: one network
            assert len(poles) == 1 or any(0 < math.dist(p, q) <= 7.5 for q in poles)


class _World:
    def __init__(self, taken=()):
        self.taken, self.resources, self.pos, self.placed = set(taken), {"iron-ore": {(30, 0)}}, (0, 0), []

    def free(self, tiles, need_seen=True):
        return not any(t in self.taken for t in tiles)

    def look(self, x, y, radius=32):
        return {}

    def place(self, name, x, y, direction="north", tiles=()):
        assert not set(tiles) & self.taken
        self.taken |= set(tiles)
        self.placed.append(name)


def test_the_field_goes_on_free_ground_off_ore_and_lists_its_poles():
    base = Base()
    base.add(Site("steam_power", {"engines": 2}, (0, 0), poles=[(0, 0)], powered=True))
    base.power_pole = (0, 0)
    w = _World(taken={(x, y) for x in range(-60, 0) for y in range(-60, 60)})   # the west is built up
    site = solar.SolarField().build(w, base, {"panels": 12})
    x0, y0, x1, y1 = site.params["box"]
    assert x0 > 0 and not (x0 <= 30 <= x1 and y0 <= 0 <= y1)
    assert w.placed.count(solar.PANEL) == 12 and len(site.poles) == w.placed.count(solar.POLE)
    assert solar.SolarField().kit(w, base, {"panels": 12})[solar.PANEL] == 12


def test_only_panels_the_accumulators_carry_count_as_capacity_and_only_on_the_grid():
    base = Base()
    base.add(Site(solar.NAME, {"panels": 20, "accumulators": 17}, (0, 0), powered=True))
    base.add(Site(solar.NAME, {"panels": 10}, (50, 0), powered=False))
    assert solar.solar_kw(base) == {"solar_kw": 840, "solar_day_kw": 0, "solar_peak_kw": 1200, "solar_panels": 20,
                                    "accumulators": 17}
    base.add(Site(solar.NAME, {"panels": 10}, (90, 0), powered=True))      # no accumulators: day power only
    got = solar.solar_kw(base)
    assert got["solar_kw"] == 850 and got["solar_day_kw"] == 410        # 17 accumulators carry 20.2 panels


def _crew(researched=(), coal=(100.0, 90.0), failed=None, cap=9000, demand=8000):
    kn = types.SimpleNamespace(researched=set(researched))
    base = Base()
    base.add(Site("steam_power", {"engines": 10}, (0, 0), powered=True))
    crew = types.SimpleNamespace(kn=kn, base=base, urgent=[], plan_queue=[], can_obtain=lambda i, n=1: False,
                                 _minute=lambda: 100.0,
                                 coal_budget=lambda: {"mined_per_min": coal[0], "burned_per_min": coal[1],
                                                      "net_per_min": coal[0] - coal[1]},
                                 power_status=lambda: {"capacity_kw": cap, "demand_kw": demand, "expected_kw": 0,
                                                       "booked_kw": 0})
    if failed is not None:
        crew._steam_failed = failed
    return crew


def test_steam_stays_the_default_and_panels_alone_only_when_steam_cannot_grow():
    green = ("logistic-science-pack",)
    assert solar.power_fix(_crew())["module"] == "steam_power"
    assert solar.power_fix(_crew((solar.SOLAR_TECH,)))["module"] == "steam_power"     # no accumulators to be had
    assert solar.power_fix(_crew(coal=(90.0, 100.0)))["module"] == "steam_power"      # no green science yet
    fix = solar.power_fix(_crew(green, coal=(90.0, 100.0)), 1000)                       # coal short
    assert fix == {"do": "build", "module": solar.NAME, "panels": 24, "accumulators": 0}
    assert solar.power_fix(_crew(green, failed=(80.0, "no shore")))["module"] == solar.NAME
    assert solar.power_fix(_crew(green, failed=(10.0, "no shore")))["module"] == "steam_power"   # long ago


def test_panels_without_accumulators_stay_under_half_of_what_the_base_draws():
    crew = _crew(("logistic-science-pack",), coal=(90.0, 100.0), demand=3000)
    assert solar.power_fix(crew, 3000)["panels"] == 35                     # 1.5 MW of day power at most
    crew.power_status = lambda: {"capacity_kw": 3000, "demand_kw": 2900, "solar_day_kw": 1260}
    assert solar.power_fix(crew, 1000)["module"] == "steam_power"          # under 10 more panels fit


def test_with_accumulators_to_hand_the_field_is_the_fix_and_carries_the_night():
    crew = _crew((solar.SOLAR_TECH, solar.ACC_TECH))
    assert solar.power_fix(crew, 840)["module"] == "steam_power"           # no batteries yet
    crew.can_obtain = lambda item, n=1: True
    assert solar.power_fix(crew, 840) == {"do": "build", "module": solar.NAME, "panels": 20, "accumulators": 17}


def test_the_headroom_alert_asks_for_the_solar_field_and_says_why():
    [a] = power_headroom_alerts(_crew(("logistic-science-pack",), failed=(95.0, "no free shore")))
    assert a["fix"]["module"] == solar.NAME and "a solar field now" in a["what"] and "no free shore" in a["what"]
    [a] = power_headroom_alerts(_crew())
    assert a["fix"]["module"] == "steam_power" and "more steam power now" in a["what"]
