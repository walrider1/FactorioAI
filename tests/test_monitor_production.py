"""The overlay's science graph: machine-made packs per minute, read from the end of the action log and then on."""

import json
import time

import arena.monitor as mon
from arena.monitor import Production, Runs, overlay_show

RED, GREEN, BLUE = "automation-science-pack", "logistic-science-pack", "chemical-science-pack"


def row(o):                                  # compact, like the server writes the log
    return json.dumps(o, separators=(",", ":")) + "\n"


def stats(minute, **items):
    data = {"tick": int(minute * 3600), "items": items}
    return row({"seq": 1, "action": {"type": "stats", "items": None}, "ok": True, "data": data})


def filler(n=3):
    return "".join(row({"seq": 0, "action": {"type": "move", "x": i}, "ok": True, "data": {"pad": "x" * 200}})
                   for i in range(n))


def log(minutes, red_per_min=30.0, hand=0):
    """Stats every minute: red at red_per_min (hand made counted in 'made' too), green listed only on even minutes."""
    out = ""
    for m in minutes:
        items = {RED: {"made": red_per_min * m + hand, "hand_made": hand}}
        if m % 2 == 0:
            items[GREEN] = {"made": 15 * m}
        out += filler() + stats(m, **items)
    return out


def test_rates_and_reading_only_new_bytes(tmp_path):
    f = tmp_path / "actions.jsonl"
    f.write_bytes(log(range(0, 41), hand=60).encode())
    p = Production(f).update(wall=0)
    v = p.view()
    sci = {s["key"]: s for s in v["sciences"]}
    assert v["minute"] == 40 and len(v["t"]) == 60 and v["t"][-1] == 40
    assert sci["red"]["now"] == 30.0 and sci["red"]["total"] == 1200          # hand-made packs left out
    assert sci["green"]["now"] == 15.0                                        # missing from a sample = unchanged
    assert sci["blue"]["now"] == 0 and sci["blue"]["max"] == 0
    assert sci["red"]["points"][-1] == 30.0 and sci["red"]["points"][0] is None   # nothing before minute 0
    assert sci["green"]["points"][-1] == 15.0                                 # smooth between samples, no 0/30 steps
    size = f.stat().st_size
    assert p.read_bytes == size and p.off == size

    # more lines, the last one half-written: read only the new bytes, keep the half line for later
    more = log(range(41, 51), red_per_min=30)
    half = stats(51, **{RED: {"made": 9999}})
    with open(f, "ab") as fh:
        fh.write((more + half[:40]).encode())
    p.update(wall=5)                                    # throttled: nothing read
    assert p.read_bytes == size
    p.update(wall=11)
    assert p.read_bytes == size + len(more) + 40 and p.off == size + len(more)
    assert p.view()["minute"] == 50
    with open(f, "ab") as fh:
        fh.write(half[40:].encode())
    p.update(wall=22)
    assert p.read_bytes == size + len(more) + 40 + len(half)    # only the half line again, whole this time
    assert p.view()["minute"] == 51


def test_first_load_reads_back_from_the_end_only_as_far_as_needed(tmp_path, monkeypatch):
    monkeypatch.setattr(mon, "PROD_CHUNK", 4000)
    monkeypatch.setattr(mon, "PROD_KEEP", 20.0)
    f = tmp_path / "actions.jsonl"
    f.write_bytes(log(range(0, 200)).encode())
    p = Production(f).update(wall=0)
    size = f.stat().st_size
    assert p.read_bytes < size / 3                      # not the whole file
    mins = [m for m, _ in p.samples]
    assert mins[-1] == 199 and mins[0] <= 179 + 1e-9    # covers the minutes kept, nothing older than needed
    assert all(b > a for a, b in zip(mins, mins[1:]))   # no line lost or doubled at a chunk boundary
    assert {s["key"]: s["now"] for s in p.view()["sciences"]}["red"] == 30.0


def test_a_loaded_save_rewinds_the_graph(tmp_path):
    p = Production(tmp_path / "none.jsonl")
    for m in range(0, 21):
        p.add(m * 3600, {RED: {"made": 30 * m}})
    p.add(10 * 3600, {RED: {"made": 300}})             # back to minute 10
    assert p.samples[-1][0] == 10 and len(p.samples) == 11
    p.add(20 * 3600, {RED: {"made": 400}})
    assert p.rate(RED, 10, 20) == 10.0


def test_runs_serves_the_graph_and_the_on_demand_card(tmp_path):
    d = tmp_path / "local" / "20261118-120000-abcdef"
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps({"task": "t"}))
    (d / "actions.jsonl").write_bytes(log(range(0, 12)).encode())
    v = Runs(tmp_path).production(d)
    assert v["id"] == d.name and v["samples"] == 12
    watch = tmp_path / "watch"
    watch.mkdir()
    assert overlay_show(watch) is None
    (watch / "overlay_show.json").write_text(json.dumps({"panel": "production", "until": time.time() + 30}))
    assert overlay_show(watch)["panel"] == "production"
    assert Runs(tmp_path).stream_counters(d)["show"]["panel"] == "production"
    (watch / "overlay_show.json").write_text(json.dumps({"panel": "production", "until": time.time() - 1}))
    assert overlay_show(watch) is None


def test_the_factory_page_has_mined_smelted_parts_and_oil_and_power(tmp_path):
    p = Production(tmp_path / "a.jsonl")
    for m in range(0, 21):
        p.add(m * 3600, {"iron-ore": {"made": 400 * m}, "iron-gear-wheel": {"made": 60 * m + 50, "hand_made": 50},
                         "stone": {"made": 0}},
              {"crude-oil": {"made": 1200.5 * m}}, {"production_kw": 3527.1})
    v = p.view()
    rows = {r["item"]: r for r in v["factory"]}
    assert set(rows) == {"iron-ore", "iron-gear-wheel", "crude-oil"}      # nothing made yet: no row
    assert rows["iron-ore"]["now"] == 400 and rows["iron-ore"]["group"] == "mining"
    assert rows["iron-gear-wheel"]["now"] == 60                           # hand-made gears don't count
    assert round(rows["crude-oil"]["now"]) == 1200
    assert [r["group"] for r in v["factory"]] == ["mining", "parts", "oil"]
    assert v["power_mw"] == 3.5

def test_time_split_caps_and_groups(tmp_path):
    """Each action owns the time to the next one (at most 30 s), grouped by kind, over the last 30 real minutes."""
    def act(t, kind):
        return row({"seq": 1, "t": t, "request_id": "ab12", "action": {"type": kind, "x": 1}, "ok": True})
    f = tmp_path / "actions.jsonl"
    old = act(0.0, "craft")                              # older than 30 min before the newest action: left out
    f.write_bytes((old + act(3000.0, "move") + act(3020.0, "craft") + act(3100.0, "place") + act(3105.0, "rotate")
                   + act(3110.0, "observe") + act(3115.0, "research")).encode())
    p = Production(f).update(wall=0)
    # move 20 s, craft 80 s capped to 30, place + rotate 10 building, observe 5; the newest (research) has no end yet
    assert p.view()["time_split"] == [{"what": "handcrafting", "share": 0.462}, {"what": "walking", "share": 0.308},
                                      {"what": "building", "share": 0.154}, {"what": "looking", "share": 0.077}]
    with open(f, "ab") as fh:                            # read on: research gets its 5 s, take is moving items
        fh.write((act(3120.0, "take") + act(3125.0, "stats")).encode())
    split = {r["what"]: r["share"] for r in p.update(wall=100).view()["time_split"]}
    assert split == {"handcrafting": 0.4, "walking": 0.267, "building": 0.133, "looking": 0.067, "other": 0.067,
                     "moving items": 0.067}
