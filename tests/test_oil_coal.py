"""The oil block has no coal port: its plastic's coal comes off the bus. Stream 2026-12-12, minute 372-395: "relink
site 51 coal" failed 4x with "no input port" while the bus head's coal (a tap on a smelter's fuel belt) ran short and
blue science fell to 0. A coal relink or trunk for the oil block now goes to the bus head's coal port instead."""

import pytest

from tests.test_health_by_output import StubWorld  # noqa: F401  (same stub world as the patrol tests)

from brain.crew import Crew
from brain.modules import BuildError, Site


def _crew_with_oil():
    crew = Crew(StubWorld(), log=lambda *a: None)
    oil = crew.base.add(Site("oil_zone", {"items": ["plastic-bar", "sulfur"]}, (0, 0)))
    bus = crew.base.add(Site("bus", {"ports": [{"item": "coal", "end": [5, 5], "approach": [6, 5],
                                                 "fed": [9, 9], "per_minute": 56}]}, (5, 5)))
    return crew, oil, bus


@pytest.mark.parametrize("do", ["relink", "trunk"])
def test_coal_for_the_oil_block_goes_to_the_bus_head(do):
    crew, oil, bus = _crew_with_oil()
    asked = []
    crew._second_trunk = lambda site, item, only=None: asked.append((site.id, item)) or "a second trunk"
    out = getattr(crew, do)(oil.id, "coal")
    assert asked == [(bus.id, "coal")]
    assert "comes off the bus" in out


def test_says_why_when_no_second_source_reaches_the_head():
    crew, oil, bus = _crew_with_oil()
    crew._second_trunk = lambda site, item, only=None: None
    with pytest.raises(BuildError, match="head port"):
        crew.relink(oil.id, "coal")


def test_the_head_coal_port_counts_as_short_while_the_oil_block_lacks_coal():
    crew, oil, bus = _crew_with_oil()
    pt = bus.params["ports"][0]
    pt["bus_head"] = True
    crew._port_link = lambda p: {"item": "coal", "source": [9, 9]}
    crew._coal_root = lambda ln: None                 # booked: fed in full
    crew._budget = lambda item: {}
    assert crew.port_gets(pt) == 56
    oil.health = {"working": 100, "item_ingredient_shortage": 3}
    assert crew.port_gets(pt) == 28                   # measured: its plants wait for coal


def test_a_used_line_tail_gives_a_trunk_an_inserter_start_instead():
    crew, oil, bus = _crew_with_oil()
    taken = {(-55, 19)}                               # the line's tail runs on into another link
    crew.line_at = lambda key: {"source": key, "start": (-55, 19)}
    crew._belt_free = lambda t: tuple(t) not in taken
    crew.bad_tiles = lambda: set()
    starts = crew._trunk_starts((-54.5, 18.5), set())
    assert starts and all(ins is not None for _, ins, _ in starts)
    assert all((-55, 19) not in (s, ins) for s, ins, _ in starts)
    taken.clear()                                     # a free tail: the line runs on as before
    assert crew._trunk_starts((-54.5, 18.5), set()) == [((-55, 19), None, None)]
