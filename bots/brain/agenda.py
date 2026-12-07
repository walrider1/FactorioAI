"""One agenda every decider reads and writes (docs/hybrid-plan.md, section 3).

The deciders (strategist, overseer, rule floor, assessor, triage, fixer, foreman, close-out) used to push goals
into the crew's queues on their own, and they fought: run 20261125-214645 dropped 74 queued goals, triage
queued an iron outpost four times that the overseer had refused, and a paused fix came back as a protected
plan goal. The queues stay (the plan, the urgent fixes, the close-out), but every write goes through here:

- a goal for a target that is already running or queued is merged (its asker is noted), not queued twice;
- an overseer veto (a forbid) holds for everyone but the rule floor's fuel and power fixes;
- a goal the overseer dropped or paused is not queued again by another decider for HOLD_DROPPED_MIN;
- a job that just finished is not queued again for DONE_HOLD_MIN;
- a goal that failed FAIL_HOLD_N times with the same reason is held, whoever asks, until a site is built or
  removed within FAIL_NEAR tiles of it, or FAIL_HOLD_MIN game minutes pass (note_failed, stuck_hold);
- a goal that failed BACKOFF_N times in a row with one reason is not asked for again by the automatic askers (the
  rule floor, the floorplan) for BACKOFF_MIN, doubling with each failure more; the AI deciders still see it and may
  ask (backoff);
- a relink that found no measurable cause UNKNOWN_RELINKS times for one port is not done again: that port gets
  a second trunk instead (unknown_relink);
- every decision is recorded with who made it, and every decider sees the same summary (who asked for what,
  what was vetoed, what was dropped and why);
- every refusal, whichever guard said no (the agenda's holds, an overseer forbid, the floorplan guard, the
  consumer gate), is counted per (asker, goal, reason): the summary's "refused" lists the ones that repeat
  within REFUSE_WINDOW_MIN, and "dropped_by_new_plan" the goals a new plan took out of the queue. Information
  only: nothing is held back for having been refused (run 4f7178: 17 and 44 refusals of one trunk nobody saw).
"""
from __future__ import annotations

import math
import re
from collections import deque

HOLD_DROPPED_MIN = 20.0        # game minutes a goal the overseer dropped stays out (unless the overseer orders it)
DONE_HOLD_MIN = 3.0            # a job just done is not queued again this soon (its copies are dropped as done)
SAFETY = ("rules",)            # the rule floor's fuel and power fixes: never held back by a decider
CHIEF = ("overseer",)          # the one decider whose word holds over the others

FAIL_HOLD_N = 3                # the same goal failing with the same reason this often is held...
FAIL_NEAR = 40.0               # ...until a site is built or removed within these tiles of its site or spot...
FAIL_HOLD_MIN = 60.0           # ...or these game minutes pass; then it gets one more try
NEVER_HELD = ("wait", "feed", "act", None)   # fuel by hand changes minute to minute; "act" goals all share one target
BACKOFF_N = 2                  # failed this often in a row with one reason: the automatic askers stop asking...
BACKOFF_MIN = 30.0             # ...for these game minutes after its last failure, doubled with each failure more...
BACKOFF_MAX_MIN = 240.0        # ...up to this; it works, fails another way or its alert reads otherwise: asked again
AUTO = ("rules", "zones")      # the automatic askers (the AI deciders are not held back: they read the failures)
REASON_CHARS = 120             # a reason is compared on its first characters (the rest lists alternatives tried)
UNKNOWN_RELINKS = 2            # relinks of one port that found "no measurable cause" before it gets a second trunk
REFUSE_WINDOW_MIN = 30.0       # refusals counted over these game minutes...
REFUSE_SHOW_N = 2              # ...and shown to the deciders once one (asker, goal, reason) repeats this often
REFUSE_LIST_MAX = 6            # entries in the summary's "refused" and "dropped_by_new_plan" lists
REFUSE_BOOK_MAX = 120          # (asker, goal, reason) entries remembered at most (the oldest go first)
PLAN_DROPS_KEPT = 12           # goals a new plan took out of the queue, remembered at most


def reason_key(msg) -> str:
    """A failure reason with its numbers taken out (coordinates, site ids, counts, minutes, belt lengths), so the
    same fault at the same place reads the same: "no route from (12, -40)" and "no route from (13, -41)" match."""
    s = re.sub(r"-?\d+(?:\.\d+)?", "#", str(msg or "").lower())
    s = re.sub(r"#(?:[\s,;:/.()\[\]-]*#)+", "#", s)       # a coordinate pair or a list of ids is one number
    return re.sub(r"\s+", " ", s).strip()[:REASON_CHARS]


def now_of(crew) -> float:
    """Game minutes now (0 for a stub crew with no clock)."""
    try:
        return float(crew._minute())
    except Exception:  # noqa: BLE001
        try:
            return float(crew.w.now_tick()) / 3600
        except Exception:  # noqa: BLE001
            return 0.0


def who_of(goal: dict, default: str = "plan") -> str:
    """The decider behind a goal: the tag before the colon of its reflex ("triage: ..." -> triage)."""
    r = str((goal or {}).get("reflex") or "")
    return (r.split(":", 1)[0].strip() or default) if ":" in r else default


def _target(goal: dict):
    from .overseer import same_target
    try:
        return repr(same_target({k: v for k, v in (goal or {}).items() if k != "reflex"}))
    except Exception:  # noqa: BLE001 - an odd goal still gets a key
        return repr(sorted((k, str(v)) for k, v in (goal or {}).items() if k != "reflex"))


def _short(goal: dict) -> str:
    rest = {k: v for k, v in (goal or {}).items() if k not in ("do", "module", "reflex")}
    return f"{goal.get('do')} {goal.get('module', '')} {rest}".replace("  ", " ")[:120]


def _say(crew, text: str) -> None:
    fn = getattr(crew, "log", None)
    if callable(fn):
        try:
            fn(text)
        except Exception:  # noqa: BLE001 - a log line never stops the run
            pass


def _anchor(crew, goal: dict) -> tuple[float, float] | None:
    """Where a goal acts: its site's centre, else its "at" spot (None: nowhere in particular)."""
    if goal.get("site") is not None:
        try:
            s = crew.base.get(goal["site"])
        except Exception:  # noqa: BLE001 - stub crews
            s = None
        if s is not None:
            return float(s.centre[0]), float(s.centre[1])
    at = goal.get("at")
    if isinstance(at, (list, tuple)) and len(at) >= 2:
        try:
            return float(at[0]), float(at[1])
        except (TypeError, ValueError):
            return None
    return None


def _near(crew, anchor) -> frozenset:
    """The sites standing within FAIL_NEAR tiles of a spot (every site when there is no spot): one built or
    removed there changes this set."""
    try:
        sites = list(crew.base.sites)
    except Exception:  # noqa: BLE001 - stub crews
        return frozenset()
    return frozenset(s.id for s in sites if anchor is None or math.dist(tuple(s.centre[:2]), anchor) <= FAIL_NEAR)


def _backoff_left(s: dict, now: float) -> float:
    """Game minutes the automatic askers still wait on a failure streak (0 or less: they may ask)."""
    if s["n"] < BACKOFF_N:
        return 0.0
    return min(BACKOFF_MAX_MIN, BACKOFF_MIN * 2 ** (s["n"] - BACKOFF_N)) - (now - s["minute"])


class Agenda:
    def __init__(self):
        self.history: deque = deque(maxlen=80)    # decisions: minute, who, action, goal, why
        self.dropped: dict[str, tuple] = {}       # target -> (minute, who, why)
        self.done: dict[str, float] = {}          # target -> minute
        self.asked: dict[str, list[str]] = {}     # target -> deciders that asked for it
        self.fails: dict[str, dict] = {}          # target -> {reason key: failures since it last worked}
        self.stuck: dict[str, dict] = {}          # target -> its failure hold (minute, why, anchor, near sites)
        self.unknown: dict[tuple, int] = {}       # (site, item) -> relinks that found no measurable cause

    def _book(self, name: str) -> dict:
        """One of the books above (an agenda saved before it existed gets it empty)."""
        return self.__dict__.setdefault(name, {})

    # ------------------------------------------------------------------ records
    def record(self, minute: float, who: str, action: str, goal: dict | None, why: str = "") -> None:
        self.history.append({"minute": round(float(minute), 1), "who": who, "action": action,
                             "goal": _short(goal) if goal else "", "why": str(why)[:160]})

    def note_dropped(self, minute: float, goal: dict, who: str, why: str = "") -> None:
        self.dropped[_target(goal)] = (float(minute), who, str(why)[:160])
        self.record(minute, who, "drop", goal, why)

    # ------------------------------------------------------------------ refusals and plan drops (information only)
    def note_refused(self, minute: float, who: str, goal: dict, why: str) -> None:
        """Count a refusal of this decider's goal under its reason (numbers taken out, reason_key), and record it.
        Every refusal path calls this; summary() shows the ones that repeat. It never holds anything back."""
        if not isinstance(goal, dict):
            return
        minute = float(minute)
        book = self._book("refusals")
        key = (str(who), _target(goal), reason_key(why))
        e = book.get(key)
        if e is None:
            e = book[key] = {"who": str(who), "goal": _short(goal), "minutes": []}
        e["why"] = str(why)[:160]
        e["minutes"] = [m for m in e["minutes"] if minute - m < REFUSE_WINDOW_MIN][-20:] + [round(minute, 1)]
        if len(book) > REFUSE_BOOK_MAX:            # the entries refused longest ago go first
            for k in sorted(book, key=lambda k: book[k]["minutes"][-1])[:len(book) - REFUSE_BOOK_MAX]:
                book.pop(k, None)
        self.record(minute, who, "refused", goal, why)

    def refused(self, now: float, who: str | None = None) -> list[str]:
        """The refusals that repeat (REFUSE_SHOW_N+ times in the last REFUSE_WINDOW_MIN game minutes), most first:
        "<goal> (<who>, <n>x in 30 min): <reason>". who: only that decider's."""
        rows = []
        for e in self._book("refusals").values():
            n = sum(1 for m in e["minutes"] if now - m < REFUSE_WINDOW_MIN)
            if n >= REFUSE_SHOW_N and (who is None or e["who"] == who):
                rows.append((n, e["minutes"][-1], e))
        rows.sort(key=lambda r: (-r[0], -r[1]))
        return [f"{e['goal'][:80]} ({e['who']}, {n}x in {REFUSE_WINDOW_MIN:.0f} min): {e['why'][:100]}"
                for n, _, e in rows[:REFUSE_LIST_MAX]]

    def note_plan_drop(self, minute: float, goal: dict, where: str, why: str) -> None:
        """A goal a new plan (strategist, overseer, close-out) took out of the queue: remembered for the deciders
        (it used to be a telemetry event only: 83 drops in one run that no decider ever saw)."""
        if not isinstance(goal, dict):
            return
        drops = self.__dict__.setdefault("plan_drops", deque(maxlen=PLAN_DROPS_KEPT))
        drops.append({"minute": round(float(minute), 1), "goal": _short(goal), "where": str(where),
                      "why": str(why)[:120]})

    def note_done(self, minute: float, goal: dict) -> None:
        t = _target(goal)
        self.done[t] = float(minute)
        self.asked.pop(t, None)
        self._book("fails").pop(t, None)          # it works now: its old failures say nothing any more
        self._book("stuck").pop(t, None)
        self._book("streak").pop(t, None)
        self.record(minute, who_of(goal), "done", goal)

    # ------------------------------------------------------------------ failures that repeat
    def note_failed(self, crew, goal: dict, msg) -> str | None:
        """Count a failed goal under its reason (numbers taken out, reason_key). The FAIL_HOLD_N-th failure with one
        reason holds the goal (stuck_hold) whoever asks, and says why once. Returns that reason when this failure
        started a hold, else None. Run 4f7178: the coal trunk into steam site 21 failed 10-12 times with one reason
        over 100 game minutes; nodes.futile_block let it try again after every site built anywhere in the base and
        after each 30-minute window, so it never stopped."""
        if not isinstance(goal, dict) or goal.get("do") in NEVER_HELD:
            return None
        t = _target(goal)
        key = reason_key(msg)
        by = self._book("fails").setdefault(t, {})
        by[key] = by.get(key, 0) + 1
        s = self._book("streak").get(t)              # failures in a row with this reason (backoff)
        self._book("streak")[t] = {"reason": key, "n": s["n"] + 1 if s and s["reason"] == key else 1,
                                   "minute": now_of(crew), "goal": _short(goal), "why": str(msg)[:120]}
        if by[key] < FAIL_HOLD_N or t in self._book("stuck"):
            return None
        now = now_of(crew)
        anchor = _anchor(crew, goal)
        if anchor is None:
            until = "a site is built or removed anywhere"
        else:
            where = f"site {goal['site']}" if goal.get("site") is not None else f"({anchor[0]:.0f}, {anchor[1]:.0f})"
            until = f"a site is built or removed within {FAIL_NEAR:.0f} tiles of {where}"
        why = (f"failed {by[key]}x with the same reason ({str(msg)[:100]}); held until {until}, or for "
               f"{FAIL_HOLD_MIN:.0f} game min")
        self._book("stuck")[t] = {"minute": now, "why": why, "reason": key, "anchor": anchor,
                                  "near": _near(crew, anchor), "goal": _short(goal)}
        self.record(now, "agenda", "held", goal, why)
        _say(crew, f"[agenda] {_short(goal)}: {why}")
        return why

    def stuck_hold(self, crew, goal: dict) -> str | None:
        """Why a goal that keeps failing the same way may not run now (None: it may). The hold ends when a site is
        built or removed near it (what it depends on changed) or FAIL_HOLD_MIN game minutes pass; then it gets one
        more try, and one more failure with that reason holds it again."""
        if not isinstance(goal, dict):
            return None
        t = _target(goal)
        h = self._book("stuck").get(t)
        if h is None:
            return None
        now = now_of(crew)
        changed = _near(crew, h["anchor"]) != h["near"]
        if changed or now - h["minute"] >= FAIL_HOLD_MIN:
            self._book("stuck").pop(t, None)
            by = self._book("fails").get(t) or {}
            if h["reason"] in by:
                by[h["reason"]] = FAIL_HOLD_N - 1
            why = "a site was built or removed near it" if changed else f"held {FAIL_HOLD_MIN:.0f} game min"
            self.record(now, "agenda", "released", goal, why)
            _say(crew, f"[agenda] {h['goal']} may run again: {why}")
            return None
        return f"{h['why']} ({max(1.0, FAIL_HOLD_MIN - (now - h['minute'])):.0f} game min left)"

    def backoff(self, crew, goal: dict, what=None) -> str | None:
        """Why the automatic askers (AUTO) do not ask for this goal now (None: they may). It failed BACKOFF_N+ times in
        a row with one reason: they wait BACKOFF_MIN game minutes after its last failure, doubled with each failure
        more, up to BACKOFF_MAX_MIN. It ends when the goal works (note_done), fails another way, or the alert asking
        for it reads otherwise (what: its text, numbers taken out). Stream 1204: purges, trunks, a swap and an upgrade
        that could not work came back every few game minutes for hours, each taking a goal slot."""
        if not isinstance(goal, dict):
            return None
        t = _target(goal)
        s = self._book("streak").get(t)
        if s is None or s["n"] < BACKOFF_N:
            return None
        if what is not None and s.setdefault("what", reason_key(what)) != reason_key(what):
            self._book("streak").pop(t, None)        # its situation changed: asked again
            return None
        left = _backoff_left(s, now_of(crew))
        if left <= 0:
            return None
        return f"failed {s['n']}x in a row ({s['why'][:100]}): not asked again for {left:.0f} game min"

    # ------------------------------------------------------------------ relinks that find nothing wrong
    @staticmethod
    def _port(goal: dict) -> tuple:
        return str(goal.get("site")), str(goal.get("item") or "")

    def unknown_relink(self, crew, goal: dict, note: str) -> str | None:
        """A relink whose diagnosis found no measurable cause (triage: belt there, source running, not overdrawn):
        the first UNKNOWN_RELINKS of them on one port run; after that the port gets a second trunk from another
        source (Crew.trunk -> _second_trunk) instead, and the relink is not done. Returns what was done instead,
        or None when the relink should run. Run 4f7178: 43 relinks, many "diagnosed: unknown cause, relinked
        once", the same ports again and again, and each relink took up a belt that was there and laid it again."""
        if not str(note or "").startswith("diagnosed (unknown)"):
            return None
        port = self._port(goal)
        book = self._book("unknown")
        n = book.get(port, 0)
        book[port] = n + 1
        if n < UNKNOWN_RELINKS:
            return None
        trunk = {"do": "trunk", "site": goal.get("site"),
                 **({"item": goal["item"]} if goal.get("item") else {}),
                 "reflex": f"triage: relinked {UNKNOWN_RELINKS}x with no measurable cause: a second trunk instead"}
        queued, why = self.propose(crew, trunk, "triage", front=True)
        if queued or why.startswith("already"):
            then = "a second trunk into it goes first instead"
        else:
            then = f"its second trunk is {why[len('not queued: '):] if why.startswith('not queued: ') else why}"
        out = (f"{note}; relinked {UNKNOWN_RELINKS}x before with no measurable cause, so no more relinks of it: "
               f"{then}")
        if n == UNKNOWN_RELINKS:                  # said once; later relinks of it are held by the agenda
            _say(crew, f"[agenda] relink site {port[0]} {port[1]}: no more relinks, {then}")
            self.record(now_of(crew), "agenda", "held", goal, f"no more relinks: {then}")
        return out

    def relink_capped(self, goal: dict) -> str | None:
        """Why a relink of this port is not queued: it already went to the second-trunk path (unknown_relink)."""
        if not isinstance(goal, dict) or goal.get("do") != "relink" or goal.get("merge"):
            return None                           # a merge is no repair: it is not counted against the port
        port = self._port(goal)
        if self._book("unknown").get(port, 0) <= UNKNOWN_RELINKS:
            return None
        trunk = {"do": "trunk", "site": goal.get("site"), **({"item": goal["item"]} if goal.get("item") else {})}
        return (f"relinked {UNKNOWN_RELINKS}x with no measurable cause: no more relinks of site {port[0]} "
                f"{port[1]}; more supply comes by a second trunk instead ({trunk})")

    # ------------------------------------------------------------------ checks
    def holds(self, crew, goal: dict, who: str) -> str | None:
        """Why this decider may not queue this goal now (None: it may)."""
        why = self.stuck_hold(crew, goal) or self.relink_capped(goal)   # facts about the goal: they hold for all
        if why is None and who in AUTO:
            why = self.backoff(crew, goal)
        if why is not None:
            return why
        if who in SAFETY:
            return None
        now = now_of(crew)
        t = _target(goal)
        if who not in CHIEF:
            try:
                from .overseer import forbidden
                f = forbidden(crew, {k: v for k, v in goal.items() if k != "reflex"})
            except Exception:  # noqa: BLE001 - stub crews in tests
                f = None
            if f is not None:
                return f"vetoed by the overseer: {str(f.get('why') or '')[:100]}"
            d = self.dropped.get(t)
            if d is not None and now - d[0] < HOLD_DROPPED_MIN:
                return f"the {d[1]} dropped it {now - d[0]:.0f} min ago ({d[2][:80]})"
        m = self.done.get(t)
        if m is not None and now - m < DONE_HOLD_MIN and goal.get("do") not in ("feed", "wait"):
            return f"just done ({now - m:.0f} min ago)"
        return None

    def where_is(self, crew, goal: dict) -> str | None:
        """Where a goal for this target already is: "current", "urgent", "plan" or "close-out" (None: nowhere)."""
        t = _target(goal)
        cur = (getattr(crew, "current", None) or {}).get("goal")
        if cur and _target(cur) == t:
            return "current"
        for name, q in (("urgent", getattr(crew, "urgent", [])), ("plan", getattr(crew, "plan_queue", [])),
                        ("close-out", getattr(crew, "closeout_queue", []))):
            if any(_target(g) == t for g in q):
                return name
        return None

    # ------------------------------------------------------------------ writes
    def propose(self, crew, goal: dict, who: str | None = None, front: bool = False, why: str = "") -> tuple[bool, str]:
        """Queue a fix (crew.urgent) for a decider, through the checks. Returns (queued, what happened)."""
        who = who or who_of(goal, "plan")
        now = now_of(crew)
        t = _target(goal)
        hold = self.holds(crew, goal, who)
        if hold is not None:
            self.note_refused(now, who, goal, hold)
            return False, f"not queued: {hold}"
        at = self.where_is(crew, goal)
        if at is not None:
            asked = self.asked.setdefault(t, [])
            if who not in asked:
                asked.append(who)
            self.record(now, who, "merged", goal, f"already {at}")
            return False, f"already {'running' if at == 'current' else 'queued (' + at + ')'}"
        if front:
            from .overseer import rules_end
            at_i = 0 if who in SAFETY else rules_end(crew.urgent)
            crew.urgent.insert(at_i, goal)
        else:
            crew.urgent.append(goal)
        self.asked.setdefault(t, [])
        if who not in self.asked[t]:
            self.asked[t].append(who)
        self.record(now, who, "propose", goal, why or str(goal.get("reflex") or "")[len(who) + 1:])
        return True, "queued"

    # ------------------------------------------------------------------ the shared picture
    def summary(self, crew, n: int = 14) -> dict:
        """What every decider sees: who asked for what is queued, what the overseer vetoed or dropped, and the
        latest decisions with their authors."""
        now = now_of(crew)

        def tag(g):
            t = _target(g)
            by = self.asked.get(t) or [who_of(g)]
            return f"{_short(g)} [asked by {', '.join(by)}]"
        out = {
            "urgent": [tag(g) for g in getattr(crew, "urgent", [])[:8]],
            "plan": [tag(g) for g in getattr(crew, "plan_queue", [])[:8]],
            "dropped_recently": [f"{t[:90]} by {d[1]} {now - d[0]:.0f} min ago: {d[2][:80]}"
                                 for t, d in self.dropped.items() if now - d[0] < HOLD_DROPPED_MIN][:6],
            "held_after_failing": [f"{h['goal'][:80]}: {h['why'][:120]}" for h in self._book("stuck").values()][:6],
            # the rule floor and the floorplan stopped asking for these for a while (you still may)
            "not_reasked_after_failing": [f"{s['goal'][:80]}: failed {s['n']}x in a row ({s['why'][:80]})"
                                          for s in self._book("streak").values() if _backoff_left(s, now) > 0][:6],
            # refused again and again (any guard): asking unchanged is refused again
            "refused": self.refused(now),
            "dropped_by_new_plan": [f"{d['minute']} {d['goal'][:80]} ({d['where']}): {d['why'][:70]}"
                                    for d in list(self.__dict__.get("plan_drops") or [])
                                    if now - d["minute"] < REFUSE_WINDOW_MIN][-REFUSE_LIST_MAX:],
            "decisions": [f"{h['minute']} {h['who']} {h['action']} {h['goal'][:80]}"
                          + (f" ({h['why'][:60]})" if h["why"] else "") for h in list(self.history)[-n:]],
        }
        try:
            from .overseer import active_forbids
            out["vetoes"] = [f"{f['match']}: {str(f.get('why') or '')[:80]}" for f in active_forbids(crew)][:6]
        except Exception:  # noqa: BLE001
            pass
        return out


def agenda_of(crew) -> Agenda:
    """The crew's agenda (made on first use, so saves from before it existed load)."""
    a = crew.__dict__.get("agenda")
    if not isinstance(a, Agenda):
        a = Agenda()
        crew.__dict__["agenda"] = a
    return a
