"""Jams inside a site (purity.cell_check / purge_cell) and the gap audit that caused one (gaps.holes).

Layout: site 22 of run 20261127-101219 (circuits slot), as the game showed it at minute 281. The iron line runs
south down x=-41 and ends turning west at y=-107 into the cable line, which runs north up x=-43 (the cable
inserters drop at y=-112 and y=-109), turns east at y=-113 and south down x=-42 to a dead end at y=-110.
"""

from bots.brain import purity
from bots.brain.modules import Site

T = "transport-belt"


def belt(x, y, d, lanes=(), fed_by=(), feeds=()):
    return {"name": T, "x": x + 0.5, "y": y + 0.5, "direction": d, "lanes": [dict(), dict(lanes)],
            "fed_by": [[a + 0.5, b + 0.5] for a, b in fed_by], "feeds": [[a + 0.5, b + 0.5] for a, b in feeds]}


def site22_entities():
    I, C = "iron-plate", "copper-cable"
    b = [
        # iron line down x=-41, then west at y=-107 into the cable line
        belt(-41, -110, "south", {I: 4}, [(-41, -111)], [(-41, -109)]),
        belt(-41, -109, "south", {I: 4}, [(-41, -110)], [(-41, -108)]),
        belt(-41, -108, "south", {I: 4}, [(-41, -109)], [(-41, -107)]),
        belt(-41, -107, "west", {I: 2}, [(-41, -108)], [(-42, -107)]),
        belt(-42, -107, "west", {I: 4}, [(-41, -107)], [(-43, -107)]),
        # the cable line: north up x=-43, east at y=-113, south down x=-42 to a dead end
        belt(-43, -107, "north", {I: 1}, [(-42, -107)], [(-43, -108)]),
        belt(-43, -108, "north", {I: 4}, [(-43, -107)], [(-43, -109)]),
        belt(-43, -109, "north", {I: 2, C: 2}, [(-43, -108)], [(-43, -110)]),
        belt(-43, -110, "north", {I: 1, C: 3}, [(-43, -109)], [(-43, -111)]),
        belt(-43, -111, "north", {I: 2, C: 2}, [(-43, -110)], [(-43, -112)]),
        belt(-43, -112, "north", {I: 2, C: 2}, [(-43, -111)], [(-43, -113)]),
        belt(-43, -113, "east", {C: 2}, [(-43, -112)], [(-42, -113)]),
        belt(-42, -113, "south", {I: 1, C: 1}, [(-43, -113)], [(-42, -112)]),
        belt(-42, -112, "south", {I: 1, C: 3}, [(-42, -113)], [(-42, -111)]),
        belt(-42, -111, "south", {I: 4}, [(-42, -112)], [(-42, -110)]),
        belt(-42, -110, "south", {C: 4}, [(-42, -111)], []),
    ]
    ins = [
        {"name": "inserter", "x": -43.5, "y": -111.5, "direction": "east", "status": "waiting_for_space_in_destination",
         "pickup": [-44.5, -111.5], "drop": [-42.5, -111.5]},
        {"name": "inserter", "x": -43.5, "y": -108.5, "direction": "east", "status": "waiting_for_space_in_destination",
         "pickup": [-44.5, -108.5], "drop": [-42.5, -108.5]},
        {"name": "long-handed-inserter", "x": -39.5, "y": -110.5, "direction": "east",
         "status": "waiting_for_source_items", "pickup": [-41.5, -110.5], "drop": [-37.5, -110.5]},
    ]
    return b + ins


class W:
    def __init__(self, ents):
        self.ents = ents
        self.picked, self.placed, self.acts = [], [], []
        self.keepout = set()

    def observe(self, r, x=0, y=0, include=None, names=None, belts=False):
        return {"entities": [e for e in self.ents if names is None or e["name"] in names]}

    def footprint(self, name, x, y, d):
        return {(int(x // 1), int(y // 1))}

    def pickup(self, name, x, y, d):
        self.picked.append((x, y))
        return True

    def place(self, name, x, y, d, fp):
        self.placed.append((x, y, d))

    def near(self, x, y):
        pass

    def act(self, a):
        self.acts.append(a)
        return {"ok": True, "data": {"merges": []}}


class Base:
    def __init__(self, sites):
        self.sites = sites

    def get(self, i):
        return next((s for s in self.sites if s.id == i), None)


class Crew:
    def __init__(self, site, ents):
        self.w = W(ents)
        self.base = Base([site])
        self.links = []

    def _minute(self):
        return 100.0


def site22():
    ents = site22_entities()
    s = Site("factory", {"item": "electronic-circuit", "segment_block": "1/make-0"}, (-37, -101))
    s.id = 22
    s.entities = [(e["name"], e["x"], e["y"], e["direction"]) for e in ents if e["name"] == T]
    s.health = {"waiting_for_space_in_destination": 4, "item_ingredient_shortage": 1}
    return s, ents


def test_jam_found_with_iron_as_the_intruder():
    s, ents = site22()
    j = purity.jams(Crew(s, ents), s)
    assert j and j[0]["intruder"] == "iron-plate"


def test_cell_check_alerts_and_purge_cuts_the_iron_turn():
    s, ents = site22()
    crew = Crew(s, ents)
    alerts = purity.cell_check(crew)
    assert alerts and alerts[0]["key"] == "cell-jam-22"
    assert alerts[0]["fix"] == {"do": "purge", "site": 22, "item": "iron-plate", "cell": True}
    note = purity.purge_cell(crew, 22, "iron-plate")
    # the leak is the first turn upstream of every drop that carries iron: (-42, -107) heading west
    rotated = [a for a in crew.w.acts if a.get("type") == "rotate"]
    assert rotated and (rotated[0]["x"], rotated[0]["y"]) == (-41.5, -106.5), note
    assert len(crew.w.placed) >= 5          # the cable line's iron-holding belts taken up and laid again


def test_no_jam_on_a_clean_line():
    s, ents = site22()
    for e in ents:
        if e["name"] == T:
            e["lanes"] = [{}, {"copper-cable": 2}]
    assert purity.jams(Crew(s, ents), s) == []


def test_output_line_leaving_the_site_is_not_a_jam():
    s, ents = site22()
    for e in ents:
        if e["name"] == T and (e["x"], e["y"]) == (-41.5, -109.5):
            e["feeds"] = [[-41.5, -108.5]]
    assert purity.jams(Crew(s, ents), s) == []


def test_gap_audit_never_bridges_into_an_output_line_tail():
    """The original cause: the cable line's first belts (behind the cable drops) were read as orphans."""
    from bots.brain import gaps
    s, ents = site22()
    # as built from the design: the iron line ends at (-41, -108) heading south; no turn into the cable line
    keep = [e for e in ents if e["name"] != T or (e["x"], e["y"]) not in
            {(-40.5, -106.5), (-41.5, -106.5), (-40.5, -107.5)}]
    for e in keep:
        if (e.get("x"), e.get("y")) == (-42.5, -106.5):
            e["fed_by"] = []
        if (e.get("x"), e.get("y")) == (-40.5, -108.5):
            e["feeds"] = []
    s.params.pop("segment_block")
    s.entities = [(e["name"], e["x"], e["y"], e["direction"]) for e in keep if e["name"] == T]

    class GW:
        water, cliffs = (), ()

        def footprint(self, name, x, y, d):
            return {(int(x // 1), int(y // 1))}

    assert gaps.holes(GW(), s, keep) == []


def test_a_bus_tap_clogged_by_other_items_is_found_and_cleaned(monkeypatch):
    """Stream 1204: gears and stone on a circuit tap, an advanced-circuit factory idle beside a full bus."""
    from types import SimpleNamespace as NS

    from brain import gaps, purity
    belts = {(0, y): {"name": "transport-belt", "x": 0.5, "y": y + 0.5, "direction": "north",
                      "lanes": [{"stone": 4} if y < 5 else {"electronic-circuit": 4}, {}]} for y in range(8)}
    port = {"item": "electronic-circuit", "end": [0, 5], "bus_tap": True}
    site = NS(id=88, params={"item": "advanced-circuit", "ports": [port]}, health={"item_ingredient_shortage": 5})
    tags = {(0, y): ("branch", "L1", ("electronic-circuit", "sink", (0, 5))) for y in (5, 6, 7)}
    done = []
    w = NS(pickup=lambda *a: done.append(a) or True, place=lambda *a: None, footprint=lambda *a: set())
    crew = NS(zones=NS(steady_bus=NS(tags=tags)), w=w, base=NS(of=lambda k: [site], get=lambda i: site),
              kn=NS(recipes={"advanced-circuit": {"ingredients": [{"name": "copper-cable"}]}},
                    recipe_for=lambda i: i))
    monkeypatch.setattr(purity, "look_belts", lambda c, tiles: {t: belts[t] for t in tiles})
    monkeypatch.setattr(gaps, "_site_belts", lambda s: [((0, y), None) for y in range(5)])
    assert [(a["fix"]["item"], a["fix"]["tap"]) for a in purity.tap_check(crew)] == [("electronic-circuit", True)]
    assert purity.purge_taps(crew, 88, "electronic-circuit") and len(done) == 5
    for y in range(5):
        belts[(0, y)]["lanes"] = [{"electronic-circuit": 4}, {"copper-cable": 4}]
    assert purity.tap_check(crew) == []


def test_a_tap_alerts_purge_cleans_the_tap_and_never_answers_no_belt_link(monkeypatch):
    """Stream 1204: "purge site 88 electronic-circuit -> no belt link of electronic-circuit into site 88", again and
    again: the tap alert's purge went down the link path."""
    from types import SimpleNamespace as NS

    import pytest

    from brain import purity
    from brain.world import BuildError
    crew = NS(links=[{"to_site": 88, "item": "electronic-circuit", "steps": [("belt", (9, 9), "north")]}])
    cleaned = []

    def taps(c, site, item):
        cleaned.append((site, item))
        return "tap cleaned" if site == 88 else ""
    monkeypatch.setattr(purity, "purge_taps", taps)
    assert purity.purge(crew, 88, "electronic-circuit", tap=True) == "tap cleaned"   # not the belt link beside it
    with pytest.raises(BuildError, match="no dirty belt on the electronic-circuit tap into site 77"):
        purity.purge(crew, 77, "electronic-circuit", tap=True)
    assert cleaned == [(88, "electronic-circuit"), (77, "electronic-circuit")]


def test_a_tap_line_that_dives_under_a_belt_is_followed_past_the_underground(monkeypatch):
    """Stream 1204, minute 640 on: the productivity-module factory's circuit line went under another belt, stone sat
    past the underground, and the check stopped at it: purple science stood for 300 game minutes."""
    from types import SimpleNamespace as NS

    from brain import gaps, purity
    belts = {(0, y): {"name": "transport-belt", "x": 0.5, "y": y + 0.5, "direction": "north",
                      "lanes": [{"electronic-circuit": 4}, {}]} for y in range(5, 8)}
    belts[(0, 4)] = {"name": "underground-belt", "x": 0.5, "y": 4.5, "direction": "north", "belt_type": "input",
                     "pairs_with": [0.5, 1.5], "lanes": [{}, {}]}
    belts[(0, 1)] = {"name": "underground-belt", "x": 0.5, "y": 1.5, "direction": "north", "belt_type": "output",
                     "lanes": [{}, {}]}
    belts[(0, 0)] = {"name": "transport-belt", "x": 0.5, "y": 0.5, "direction": "north",
                     "lanes": [{"stone": 4}, {"electronic-circuit": 2}]}
    belts[(0, -1)] = {"name": "transport-belt", "x": 0.5, "y": -0.5, "direction": "north",
                      "lanes": [{"stone": 3}, {}]}
    port = {"item": "electronic-circuit", "end": [0, 5], "bus_tap": True}
    site = NS(id=79, params={"item": "productivity-module", "ports": [port]}, health={"item_ingredient_shortage": 2},
              entities=[("underground-belt", 0.5, 4.5, "north"), ("underground-belt", 0.5, 1.5, "north"),
                        ("transport-belt", 0.5, 0.5, "north"), ("transport-belt", 0.5, -0.5, "north")])
    tags = {(0, y): ("branch", "L1", ("electronic-circuit", "sink", (0, 5))) for y in (5, 6, 7)}
    crew = NS(zones=NS(steady_bus=NS(tags=tags)), w=NS(), base=NS(of=lambda k: [site], get=lambda i: site),
              kn=NS(recipes={}, recipe_for=lambda i: None))
    monkeypatch.setattr(purity, "look_belts", lambda c, tiles: {t: belts[t] for t in tiles if t in belts})
    assert [a["fix"]["item"] for a in purity.tap_check(crew)] == ["electronic-circuit"]


def test_a_link_whose_belt_stays_empty_while_its_site_starves_is_relinked(monkeypatch):
    """Stream 1204: the bus's stone belt carried nothing for hundreds of minutes while the books said it was fed."""
    from types import SimpleNamespace as NS

    from brain import purity
    lanes = {"now": [{}, {}]}
    tail = [(0, y) for y in range(4)]
    monkeypatch.setattr(purity, "look_belts", lambda c, tiles: {
        tuple(t): {"name": "transport-belt", "x": t[0] + 0.5, "y": t[1] + 0.5, "lanes": lanes["now"]} for t in tiles})
    monkeypatch.setattr(purity, "cell_check", lambda c: [])
    monkeypatch.setattr(purity, "tap_check", lambda c: [])
    bus = NS(id=15, kind="bus", health={})
    ln = {"source": (9.5, 9.5), "to_site": 15, "item": "stone", "minute": 0.0,
          "steps": [("belt", t, "north") for t in tail]}
    minute = {"now": 100.0}
    crew = NS(links=[ln], base=NS(get=lambda i: bus), _minute=lambda: minute["now"])
    keys = lambda: [a["key"] for a in purity.check(crew)]
    assert "belt-empty-15-stone" not in keys()                     # first empty look: the clock starts
    minute["now"] += purity.EMPTY_MIN + 1
    alert = [a for a in purity.check(crew) if a["key"] == "belt-empty-15-stone"]
    assert alert and alert[0]["fix"] == {"do": "relink", "site": 15, "item": "stone"}
    lanes["now"] = [{"stone": 4}, {}]                               # stone on it again: no alert, the clock resets
    minute["now"] += purity.CHECK_EVERY_MIN
    assert "belt-empty-15-stone" not in keys()
    lanes["now"] = [{}, {}]
    factory = NS(id=15, kind="factory", health={"working": 4})     # an empty belt into a site that is not starving
    crew.base = NS(get=lambda i: factory)
    minute["now"] += purity.EMPTY_MIN + purity.CHECK_EVERY_MIN
    assert "belt-empty-15-stone" not in keys()
