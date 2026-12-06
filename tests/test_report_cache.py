"""Decider reports as a cached base plus what changed (brain/report_cache.py)."""

from brain.report_cache import MAX_AGE_S, SAME, CachedReport, diff


LONG = tuple(f"alert {i}: something long enough to matter " * 3 for i in range(8))


def _rep(working=3, minute=10, alerts=LONG):
    return {"minute": minute, "sites": [{"id": 1, "kind": "mine", "health": {"working": working}},
                                        {"id": 2, "kind": "labs", "health": {"working": 8}}],
            "alerts": [{"what": w} for w in alerts], "zones": {"slots": list(range(40))}}


def test_only_what_changed_is_sent_after_the_cached_base():
    c = CachedReport(refresh_calls=2)
    first = c.content(_rep(), now=0)
    assert len(first) == 1 and first[0]["cache_control"]
    second = c.content(_rep(working=5, minute=20, alerts=LONG[:1] + ("new",) + LONG[2:]), now=60)
    assert second[0] == first[0]                                   # the same cached text again
    head, delta = second[1]["text"].split("\n", 1)
    assert "Changes since the report above" in head
    import json
    d = json.loads(delta)
    assert d["minute"] == 20 and d["sites"] == {"_changed": [{"id": 1, "health": {"working": 5}}]}
    assert d["alerts"] == {"_added": [{"what": "new"}], "_dropped": [1]} and "zones" not in d
    c.content(_rep(minute=30), now=120)
    assert len(c.content(_rep(minute=40), now=180)) == 1           # refresh_calls reached: the whole report again


def test_the_whole_report_again_when_the_cache_is_old_or_the_changes_big():
    c = CachedReport()
    c.content(_rep(), now=0)
    assert len(c.content(_rep(minute=11), now=MAX_AGE_S + 1)) == 1
    c.content(_rep(), now=0)
    big = {"other": "x" * 5000}
    assert len(c.content(big, now=10)) == 1


def test_records_new_and_gone_by_id():
    a = {"s": [{"id": 1, "v": 1}, {"id": 2, "v": 2}]}
    b = {"s": [{"id": 2, "v": 2}, {"id": 3, "v": 3}]}
    assert diff(a, b) == {"s": {"_new": [{"id": 3, "v": 3}], "_gone": [1]}}
    assert diff(a, a) is SAME
    assert diff({"x": 1, "y": 2}, {"x": 1}) == {"_removed": ["y"]}
