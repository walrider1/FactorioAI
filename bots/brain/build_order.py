"""The floorplan's build order: one list of everything the floorplan builds through FINAL_ERA, in the order it goes
up. That means every slot block, the labs, the oil block, and the head inputs made outside the slots (steel, stone
bricks).

    steps = build_order.plan_steps(kit)           # [{"key", "kind", "item", "era", "recipes", "needs"}], cached
    steps = build_order.steps_of(z)               # this world's: plus the open segment's copies its blocks draw on
    rows = build_order.status(z, crew)            # each step with "state": built / next / waiting / later
    build_order.front(z, crew)                    # the first step not done, or None
    build_order.allows(z, crew, item=..., key=...)    # may the zones (not the deciders) put this up now?

Why:
- Run 20261130-224114 put blocks up in whatever order the floorplan's own checks happened to name them.
- Every ten minutes `unbuilt_long` queued each unbuilt block of the live plan whose recipe was in: circuits
  before red science, a second circuit block, rail, an engine block with no steel made, and copper cable and
  underground-belt extras. The overseer had to forbid them one by one.
- Blue was researched at minute 325 and no blue pack was ever made.

The rule here:
- The zones' own proposals (blocks left unbuilt, feeders, science blocks, the labs, the oil block, head inputs)
  only ever put up the FRONT step: the first one not done yet.
- A block the deciders order themselves still goes up whenever they ask. That is "the AI adds a zone by itself
  and thinks it needs it": the order is shown to them in their reports (report_of), never forced on them.

How the order is made, era by era (each era keeps the earlier eras' steps):
- Take the era's science packs in pack order.
- For each pack, first everything it draws on: the oil block for plastic and sulfur, a head input for steel or
  bricks, and the blocks for intermediates, copies included. Then the pack's own block.
- The labs follow the first pack.
- Anything left (a block no pack of the era draws on) goes last, feeders first.

So era 1 reads: gears, red science, the labs, circuits, green science. Era 2 reads: the oil block, advanced
circuits, steel, engines, blue science.
"""

from __future__ import annotations

ORDER_VERSION = 1
PACK_ORDER = ("automation-science-pack", "logistic-science-pack", "chemical-science-pack", "military-science-pack",
              "production-science-pack", "utility-science-pack", "space-science-pack")
OIL_ITEMS = ("plastic-bar", "sulfur")
OIL_RECIPES = ("oil-refinery", "basic-oil-processing", "plastic-bar", "sulfur")
INPUT_ITEMS = ("steel-plate", "stone-brick")      # head inputs the brain makes outside the slots (smelted)
_CACHE: dict = {}


def _keyed(specs) -> list[tuple[str, object]]:
    """(block key, spec) for a plan's slot specs, keys as design_segment gives them (<spec id>#<copy>)."""
    counts: dict[str, int] = {}
    out = []
    for s in specs:
        k = counts.get(s.id, 0)
        counts[s.id] = k + 1
        out.append((f"{s.id}#{k}", s))
    return out


def plan_steps(kit, upto: int | None = None) -> list[dict]:
    """Every step through zones.FINAL_ERA (or the later era `upto`, once it is open), in build order. Each step is a
    dict:
    - "key": the block key, "oil", or "input:<item>";
    - "kind": "block", "labs", "oil" or "input";
    - "item": the product;
    - "era": the era it first appears in;
    - "recipes": the recipes it needs unlocked;
    - "needs": the bus items it takes."""
    from . import zones
    upto = max(zones.FINAL_ERA, upto or 0)
    ck = (kit, upto)
    if ck in _CACHE:
        return _CACHE[ck]
    steps: list[dict] = []
    done: set[str] = set()
    for era in range(1, upto + 1):
        try:
            keyed = _keyed(zones.segment_specs(era, kit))
        except Exception:  # noqa: BLE001 - an era the kit cannot plan: the order stops at the last one it can
            break
        new = [(k, s) for k, s in keyed if k not in done]
        by_item: dict[str, list[dict]] = {}
        for k, s in new:
            st = {"key": k, "kind": "labs" if s.kind == "labs" else "block", "item": s.product, "era": era,
                  "recipes": sorted({getattr(x, "recipe", None) for x in (getattr(s, "stages", None) or [])} - {None}),
                  "needs": sorted(s.bus_in or {}), "depth": int(getattr(s, "depth", 0) or 0)}
            by_item.setdefault(s.product, []).append(st)
        made_here: dict[str, dict] = {}
        for item in zones.SEGMENT_INPUTS.get(era, ()):
            if item in OIL_ITEMS and "oil" not in done:
                made_here.setdefault(item, {"key": "oil", "kind": "oil", "item": "plastic-bar+sulfur", "era": era,
                                            "recipes": list(OIL_RECIPES), "needs": ["coal"], "depth": 0})
            elif item in INPUT_ITEMS and f"input:{item}" not in done:
                made_here[item] = {"key": f"input:{item}", "kind": "input", "item": item, "era": era,
                                   "recipes": [item], "needs": [], "depth": 0}
        if "oil" in {m["key"] for m in made_here.values()}:
            oil = next(m for m in made_here.values() if m["key"] == "oil")
            for i in OIL_ITEMS:
                made_here[i] = oil
        out: list[dict] = []

        def emit(st: dict) -> None:
            if st["key"] in done:
                return
            done.add(st["key"])
            out.append(st)

        def visit(item: str, seen: frozenset = frozenset()) -> None:
            """Every step that makes `item` (all its copies), each after what it draws on."""
            if item in seen:
                return
            seen = seen | {item}
            for st in [made_here.get(item)] if item in made_here else []:
                if st and st["key"] not in done:
                    emit(st)
            for st in by_item.get(item, []):
                if st["key"] in done:
                    continue
                for need in _ordered_needs(st["needs"], made_here, by_item):
                    visit(need, seen)
                emit(st)

        labs = [st for sts in by_item.values() for st in sts if st["kind"] == "labs"]
        packs = [p for p in PACK_ORDER if p in by_item]
        for i, p in enumerate(packs):
            visit(p)
            if i == 0:
                for st in labs:
                    emit(st)
        rest = sorted((st for sts in by_item.values() for st in sts if st["key"] not in done),
                      key=lambda st: (st["depth"], st["kind"] == "labs", st["key"]))
        for st in rest:
            for need in _ordered_needs(st["needs"], made_here, by_item):
                visit(need)
            emit(st)
        for st in made_here.values():          # a head input no block of the era draws on directly: last
            emit(st)
        steps += out
    for st in steps:
        st.pop("depth", None)
    _CACHE[ck] = steps
    return steps


def _ordered_needs(needs, made_here: dict, by_item: dict) -> list[str]:
    """A block's bus inputs in the order their makers go up: the oil block first (the longest to get going), then
    head inputs, then other blocks."""
    def rank(i: str) -> int:
        st = made_here.get(i)
        if st is not None:
            return 0 if st["kind"] == "oil" else 1
        return 2 if i in by_item else 3
    return sorted((i for i in needs if i in made_here or i in by_item), key=lambda i: (rank(i), i))


# ==================================================================== where the world stands on it
def has_order(z) -> bool:
    """Does this floorplan follow a build order? Floorplans reserved by this code do; older worlds keep their old
    rules."""
    return bool(z is not None and getattr(z, "__dict__", {}).get("order_v"))


def _kit(z):
    from . import zones
    st = (z.opened or {}).get(z.current) if z.opened else None
    kit = (st or {}).get("kit")
    if kit is None:
        kit = z.__dict__.get("order_kit")
    if kit is None:
        kit = zones.kit_for(z.__dict__.get("_world"))
    return kit


def _built_keys(z) -> set[str]:
    out: set[str] = set()
    for st in (z.opened or {}).values():
        out |= set((st.get("built") or {}).keys())
    return out


def _unlocked(crew) -> set | None:
    u = getattr(getattr(crew, "kn", None), "unlocked", None)
    return set(u) if u is not None else None


def _makes(crew, item: str) -> bool:
    fn = getattr(crew, "makes", None)
    try:
        if fn is not None and fn(item):
            return True
    except Exception:  # noqa: BLE001 - a stub crew
        pass
    try:
        return float(crew.spare_rate(item) or 0.0) > 0
    except Exception:  # noqa: BLE001
        return False


def steps_of(z) -> list[dict]:
    """The order this world follows: plan_steps, plus the open segment's copies its own blocks draw on, each right
    after the first copy of its item.
    Why: the segment plans copies for its spare slots (growth copies, built only once their block runs flat out), and
    the bus planner may feed a block from a copy. Run 20261201-132334: the green-science block's gears came on a
    line only make-iron-gear-wheel#1 (a copy) fed. The copy was never in the order. Its block, make-iron-gear-wheel#0,
    was backed up on its own line and never ran flat out. So the copy never went up, and green science made nothing
    for 70 minutes."""
    # an open era past FINAL_ERA (yellow) follows the order too: nothing else put its blocks up (stream 1204: yellow
    # opened at minute 618, and by 746 no low density structure, robot frame or utility science block was asked for)
    steps = plan_steps(_kit(z), z.era_of(z.current) if getattr(z, "opened", None) and hasattr(z, "era_of") else None)
    try:
        segs = [z.segment(n) for n in z.live()]
    except Exception:  # noqa: BLE001 - no segment to look at (a stub, a world not opened): the plan's order
        return steps
    out = list(steps)
    for seg in segs:
        if "tags" in getattr(seg.bus, "__dict__", {}):
            continue                              # a steady bus: no block relies on a copy (steady_bus.py)
        blocks = [b for b in seg.blocks if b.ok]
        drawn = {i for b in blocks if not b.growth for i in (b.spec.bus_in or {})}
        for b in blocks:
            if not b.growth or b.product not in drawn:
                continue
            first = next((i for i, s in enumerate(out) if s["item"] == b.product and s["kind"] == "block"
                          and s["key"] != b.key), None)
            if first is None:
                continue
            at = next((i for i, s in enumerate(out) if s["key"] == b.key), None)
            if at is not None:
                out.pop(at)
                first = next(i for i, s in enumerate(out) if s["item"] == b.product and s["kind"] == "block"
                             and s["key"] != b.key)
            sib = dict(out[first])
            # the copy goes just before the second block that draws on its item: the first one runs on the first
            # copy. Eval boot 315719412: "make-iron-gear-wheel#1" went up right after #0 (19 game minutes, 416
            # bus pieces) while red science, which #0 alone feeds, waited behind it and never ran in 150 minutes
            users = [i for i, s in enumerate(out) if s["kind"] in ("block", "labs") and i > first
                     and s["item"] in _draws(blocks, b.product)]
            pos = users[1] if len(users) >= 2 else first + 1
            out.insert(pos, {**sib, "key": b.key, "copy": True})
    return out


def _draws(blocks, item: str) -> set:
    """The products of the (non-copy) blocks whose bus inputs include this item."""
    return {b.product for b in blocks if not b.growth and item in (b.spec.bus_in or {})}


def step_done(z, crew, st: dict, built: set | None = None) -> bool:
    built = _built_keys(z) if built is None else built
    if st["kind"] in ("block", "labs"):
        return st["key"] in built
    if st["kind"] == "oil":
        sites = getattr(getattr(crew, "base", None), "sites", None) or []
        if any(s.kind == "oil_zone" for s in sites):
            return True
        return all(_makes(crew, i) for i in OIL_ITEMS)
    return _makes(crew, st["item"])


def status(z, crew) -> list[dict]:
    """Each step of the order with its state:
    - "built": done;
    - "next": the front, the first step not done (one only);
    - "waiting": the front, but a recipe it needs is still locked ("why" says which);
    - "later": not reached yet."""
    if not has_order(z):
        return []
    built = _built_keys(z)
    unlocked = _unlocked(crew)
    rows, front_seen = [], False
    for i, st in enumerate(steps_of(z)):
        row = {"n": i + 1, "key": st["key"], "item": st["item"], "era": st["era"]}
        if step_done(z, crew, st, built):
            row["state"] = "built"
        elif not front_seen:
            front_seen = True
            locked = [r for r in st["recipes"] if unlocked is not None and r not in unlocked]
            if locked:
                row["state"], row["why"] = "waiting", f"needs {', '.join(locked)} researched"
            else:
                row["state"] = "next"
        else:
            row["state"] = "later"
        rows.append(row)
    return rows


def front(z, crew) -> dict | None:
    """The first step not done (with "state": next or waiting), or None when the order is done (or there is
    none)."""
    for row in status(z, crew):
        if row["state"] in ("next", "waiting"):
            st = next(s for s in steps_of(z) if s["key"] == row["key"])
            return {**st, **row}
    return None


def allows(z, crew, item: str | None = None, key: str | None = None) -> bool:
    """May the zones' own rules put this up now? Always yes on a floorplan with no build order (an older world),
    for a step done already (a rebuild of a block that stood), and for anything the order does not list (an extra
    block, a growth copy). Otherwise only the front step, and only once its recipes are in."""
    if not has_order(z):
        return True
    steps = steps_of(z)
    if key is not None:
        listed = [s for s in steps if s["key"] == key]
    elif item is not None:
        listed = [s for s in steps if s["item"] == item or (s["kind"] == "oil" and item in OIL_ITEMS)]
    else:
        return True
    if not listed:
        return True
    built = _built_keys(z)
    if key is not None and all(step_done(z, crew, s, built) for s in listed):
        return True
    f = front(z, crew)
    if f is None:
        return True
    return f["state"] == "next" and any(s["key"] == f["key"] for s in listed)


def for_report(z, crew, upto: int = 6) -> dict | None:
    """The order for the deciders: steps done, the front with why it waits, the next few after it."""
    rows = status(z, crew)
    if not rows:
        return None
    done = [r for r in rows if r["state"] == "built"]
    f = next((r for r in rows if r["state"] in ("next", "waiting")), None)
    later = [r for r in rows if r["state"] == "later"][:upto]

    def name(r: dict) -> str:
        return f"{r['n']}. {r['key']} (era {r['era']})"
    out = {"rule": "the floorplan's own blocks go up in this order, one at a time; a factory you order yourself "
                   "goes up whenever you ask (order out of turn only when you see the base needs it)",
           "done": f"{len(done)} of {len(rows)}"}
    if f is not None:
        out["now"] = name(f) + (f": waiting, {f['why']}" if f["state"] == "waiting" else "")
    if later:
        out["then"] = [name(r) for r in later]
    return out
