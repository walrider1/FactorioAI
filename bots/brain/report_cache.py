"""A decider's report as a cached base plus what changed since it (Claude clients only).

A strategist or overseer report is 40-140k characters, and most of it is the same as last time: on the 12-04 stream,
70-74% of two reports 28 game minutes apart was identical, though every top-level section had changed somewhere.
Sent whole, it is all fresh input on every call (the system prompt was the only cached part). Here the first call
sends the whole report behind its own cache breakpoint; the next calls send that same text again (read from the
cache at a twentieth of the price on Opus and Sonnet 5.5) and only the changes after it. The base is sent again whole,
and cached anew, after REFRESH_CALLS calls, after MAX_AGE_S (the cache lives an hour), or when the changes grow past
MAX_DELTA_SHARE of the whole report.

    cache = CachedReport()
    content = cache.content(report)      # a list of text parts for the user message
"""

from __future__ import annotations

import json
import time

REFRESH_CALLS = 6           # calls on one base before it is sent whole again
MAX_DELTA_SHARE = 0.45      # changes bigger than this share of the whole report: send it whole
MAX_AGE_S = 50 * 60         # the cache breakpoint's ttl is an hour
CACHE = {"type": "ephemeral", "ttl": "1h"}
LIST_KEYS = (("id",), ("site", "item"), ("site",), ("item",), ("key",))
SAME = object()

CHANGES_HEAD = ("Changes since the report above (that report still holds wherever these do not say otherwise). "
                "Objects give only their changed keys; \"_removed\" lists keys that are gone. A list of records with "
                "ids (sites by \"id\", machines by \"site\", ...) becomes {\"_changed\": [records with their id and "
                "changed keys], \"_new\": [whole new records], \"_gone\": [ids]}; any other list becomes {\"_added\": "
                "[new entries], \"_dropped\": [positions, from 0, in the list above]}, or is given whole when that "
                "is shorter.\n")


def _j(x) -> str:
    return json.dumps(x, separators=(",", ":"), default=str)


def _key(items: list) -> tuple | None:
    """The fields that tell a list's records apart, if every record has them and no two share them."""
    if not items or not all(isinstance(x, dict) for x in items):
        return None
    for k in LIST_KEYS:
        ids = [tuple(x.get(f) for f in k) for x in items]
        if all(None not in i for i in ids) and len(set(map(_j, ids))) == len(ids):
            return k
    return None


def diff(a, b):
    """What b changed against a, or SAME."""
    if _j(a) == _j(b):
        return SAME
    if isinstance(a, dict) and isinstance(b, dict):
        out = {}
        for k, v in b.items():
            d = diff(a.get(k, SAME), v) if k in a else v
            if d is not SAME:
                out[k] = d
        gone = [k for k in a if k not in b]
        if gone:
            out["_removed"] = gone
        return out
    if isinstance(a, list) and isinstance(b, list):
        k = _key(a)
        if k and k == _key(b):
            def ident(x):
                return _j([x.get(f) for f in k])
            old = {ident(x): x for x in a}
            new_ids = {ident(x) for x in b}
            changed, new = [], []
            for x in b:
                i = ident(x)
                if i not in old:
                    new.append(x)
                    continue
                d = diff(old[i], x)
                if d is not SAME:
                    changed.append({**{f: x.get(f) for f in k}, **d})
            gone = [old[i].get(k[0]) if len(k) == 1 else [old[i].get(f) for f in k] for i in old if i not in new_ids]
            out = {}
            if changed:
                out["_changed"] = changed
            if new:
                out["_new"] = new
            if gone:
                out["_gone"] = gone
            return out
        olds, news = [_j(x) for x in a], [_j(x) for x in b]
        so, sn = set(olds), set(news)
        alt = {"_added": [x for x, t in zip(b, news) if t not in so],
               "_dropped": [i for i, t in enumerate(olds) if t not in sn]}
        alt = {k: v for k, v in alt.items() if v}
        if len(_j(alt)) < len(_j(b)):
            return alt
    return b


class CachedReport:
    def __init__(self, refresh_calls: int = REFRESH_CALLS):
        self.refresh_calls = refresh_calls
        self.base: dict | None = None
        self.base_text = ""
        self.calls = 0
        self.t = 0.0

    def content(self, rep: dict, now: float | None = None) -> list[dict]:
        now = time.time() if now is None else now
        full = _j(rep)
        if self.base is not None and self.calls < self.refresh_calls and now - self.t < MAX_AGE_S:
            d = diff(self.base, json.loads(full))
            delta = _j({} if d is SAME else d)
            if len(delta) <= MAX_DELTA_SHARE * len(full):
                self.calls += 1
                return [{"type": "text", "text": self.base_text, "cache_control": CACHE},
                        {"type": "text", "text": CHANGES_HEAD + delta}]
        self.base, self.base_text, self.calls, self.t = json.loads(full), full, 0, now
        return [{"type": "text", "text": self.base_text, "cache_control": CACHE}]
