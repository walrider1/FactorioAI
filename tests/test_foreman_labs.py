"""The foreman's sweep looks at labs that stand without packs. Stream 2026-12-12: `_research_packs` was handed the
Foreman instead of the crew, so every sweep that met such a lab crashed ("'Foreman' object has no attribute 'kn'")
and the sites after the labs went unlooked-at and unfuelled."""

from tests.test_health_by_output import StubWorld, _crew  # noqa: F401  (same stub world as the patrol tests)

from brain.modules import Site


class LabWorld(StubWorld):
    def observe(self, radius, x=None, y=None, include=None, names=None):
        return {"entities": [{"name": "lab", "x": 30.5, "y": 0.5, "status": "missing_science_packs",
                              "inventories": {"input": {"automation-science-pack": 10}}}]}


def test_the_sweep_notes_what_labs_lack_instead_of_crashing():
    from brain.crew import Crew
    crew = Crew(LabWorld(), log=lambda *a: None)
    labs = crew.base.add(Site("labs", {"count": 1}, (30, 0), entities=[("lab", 30.5, 0.5)], labs=[(30.5, 0.5)]))
    crew.foreman._sites()                     # raised AttributeError before
    assert labs.health.get("missing_science_packs") == 1
