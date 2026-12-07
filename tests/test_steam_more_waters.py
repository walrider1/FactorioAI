"""Stream 1204: the steam build tried only the 2 nearest waters, so once their shores were used up no station was
ever built again ("no spot fits a power station") although other lakes lay further out. It now tries up to 5
distinct waters, nearest first, within 300 tiles of the base."""

from types import SimpleNamespace

from brain.modules import Base, SteamPower
from brain.world import BuildError

NEAR, NEXT, THIRD, FAR = (50.0, 0.0), (0.0, 100.0), (-200.0, 0.0), (0.0, -400.0)


def _build(monkeypatch, fits):
    surveyed = []
    w = SimpleNamespace(water_hints=[FAR, THIRD, NEXT, NEAR], pos=(0.0, 0.0), inventory={"coal": 50},
                        doing=lambda *a: None, log=lambda *a: None,
                        survey_area=lambda x, y, **k: surveyed.append((x, y)))
    layout = {"engines": 1, "centre": (0.0, 0.0), "poles": [(2, -4)],
              "parts": [(0.0, 0.0, "north", "boiler"), (3.0, -0.5, "north", "iron-chest")]}
    sp = SteamPower()
    monkeypatch.setattr(sp, "find_layout", lambda w_, water, *a: layout if tuple(water) == fits else None)
    monkeypatch.setattr(sp, "place_layout", lambda *a: (2, -4))
    monkeypatch.setattr(sp, "diagnose", lambda w_, b, water, t, e, tried=1: f"{tried} water(s) tried")
    try:
        return sp.build(w, Base(), {"engines": 1}), surveyed
    except BuildError as exc:
        return str(exc), surveyed


def test_a_third_water_is_tried_when_the_two_nearest_fit_nothing(monkeypatch):
    site, surveyed = _build(monkeypatch, THIRD)
    assert surveyed == [NEAR, NEXT, THIRD]
    assert site.kind == "steam_power"


def test_a_water_beyond_300_tiles_is_never_used(monkeypatch):
    msg, surveyed = _build(monkeypatch, FAR)
    assert FAR not in surveyed and surveyed == [NEAR, NEXT, THIRD]
    assert "no spot fits a power station" in msg and "3 water(s) tried" in msg
