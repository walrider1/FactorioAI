# Overnight changes, 2026-12-07

What stream 1204 showed that should change, in the order I'll work on it.

- **Rules for every item:** a unit test first, then the eval scenario it is for, then `compare`. It merges only if the
  compare says "no worse". Every result goes in evals/LOG.md.
- **Limits:** at most 8 eval games at once, rules profile.
- **Status column:** done / merged / reverted / not started.

## 0. Debts from today's fast fixes (first, before anything new)

| # | What | Eval | Status |
|---|---|---|---|
| 0a | crude-floor (`d666acc`, `49e4cf5`): an oil cell boxed in on a crowded floor tries another floor | purple-yellow, checkpoint yellow-1134: base (main before) ×2 vs fix ×2 | |
| 0b | stone-feed (`a1b7575`): a side feed whose own source came down no longer counts as splicing a belt | checkpoint rail-1209 (commit its entry): base vs fix | |
| 0c | Add the base-y1134 row; LOG entries for crude-floor, stone-feed and the overlay | none | |
| 0d | A test that already failed: `test_a_removed_source_with_nothing_to_feed_in_takes_its_belts_out_at_once` (`Crew.log` missing in a research road check) | unit | |

## 1. Yellow science: the blocker

Yellow needs flying robot frames, which need electric engines, which need lubricant from crude. The electric-engine
workshop could not pipe crude on floor 0 or floor 1 (too crowded). The fallback never reached "a new floor beside
the oil". No electric engines means no frames, which means no yellow.

| # | What | Size |
|---|---|---|
| 1a | Find why `_crude_floor` returns None after floor 1 and make the last step a fresh floor beside the crude net, as intended. Test: three crowded floors, then a new floor next to the oil. | small |
| 1b | Workshop 132 (processing units): its copper-plate, cable and circuit ports never got linked ("no belt route ... 26 tiles", "no circuit with any to spare"). Circuits are short base-wide. Its ports should be fed from the bus taps where they exist, or more circuits made. | medium |
| 1c | Plastic is the cap: 13/min, and two circuit upgrades and the low-density-structure factory wait on it. A rate-based supply loop for head inputs (plan S2): when a port is short by rate, a producer goal again, not only once when the era opens. | medium |
| 1d | Oil gets its own reserved block in the floorplan (plan Phase 3C, reusing atlas `layout/oilzone.py`). This is the real cure for "the floor is too crowded for a pipe". Large: started only once 1a–1c are measured; it applies to new worlds. | large |

## 2. Belts that read "fed" but carry nothing (today's 180-minute stall)

| # | What | Size |
|---|---|---|
| 2a | Measured check: a port marked fed whose belt has carried nothing for 15 game minutes while its site starves is a diagnosis of its own ("belt-empty"). Its fix is a relink from a living source, whatever the books say. The stone belt was empty for hundreds of minutes and nothing noticed. | small–medium |
| 2b | `_source_rate`: a root that is no site's output, not a tap and not on record as gone counts as 30/min today (`COAL_PER_CHEST`). It should count 0, or be marked gone. Today that made triage say "its stone source gets 36/min". | small |
| 2c | `expire_gone`: a removed *side feed* (boost) loses its gone mark at once, because `_gone_chain` skips boosts. Keep it until the belt it fed is spliced or taken up. | small |

## 3. Handcrafting and walking (stream chat)

Measured over the whole run:

| Activity | Share of time |
|---|---|
| Walking | 40% |
| Looking | 18% |
| Handcrafting | 19% (9% over the last two hours) |
| Building | 9% |

Most of the handcrafting is cable, circuits, gears and belts for its own kits.

| # | What | Size |
|---|---|---|
| 3a | Kits take cable, circuits and gears from the base's own output (the bus, a factory's chest) before crafting by hand. | medium |
| 3b | A solar-panel assembler in the mall once solar is researched (it handcrafts panels). | small |
| 3c | Measure walking per goal and add the time split to the run review. A mall chest near the build front comes later, if walking stays near half. | small |

## 4. Power

| # | What | Size |
|---|---|---|
| 4a | "No spot fits a power station: 101 shore tiles known; the pump, boiler and 2 engines need a land strip 3 x 12". Try other orientations and shore spots further out before giving up. The electric stone-mine swap has waited on power headroom since minute 989. | medium |
| 4b | Solar counted as firm capacity only with accumulators (already true in `solar_kw`). Check the rules stop building panels without accumulators. | check |

## 5. Stream and operations

| # | What | Size |
|---|---|---|
| 5a | A stop request is honoured at the safe points inside long goals, and outposts get safe points, so a self-upgrade does not wait 10+ minutes for an outpost to finish. | medium |
| 5b | Overlay: a "where the bot's time goes" bar (walking, looking, building, handcrafting) from actions.jsonl. A chat idea. | small |
| 5c | Rule goals that repeat a known no-op ("purge site 80 steel-plate: no belt link", "trunk electric-engine-unit: no source") back off instead of coming back every few minutes. | small |

## Order tonight

1. 0a–0d.
2. 2b, 2c, 2a: small, and the stall they prevent cost three hours of science today.
3. 1a, then 1c, then 1b.
4. 3b, 3a.
5. 5a, 5c, 5b.
6. 4a.
7. 1d if there is time; otherwise it is first for tomorrow.

Nothing goes on the stream or the live run without your OK. In the morning I'll report what merged, with its numbers,
and what was reverted.

## Status, morning of 2026-12-08 (branch `overnight`, nothing evaluated yet)

Every item below has a unit test that fails without it. No eval or game was run (as asked). All of it is on branch
`overnight` in freeplay-fix, not on main and not on the stream.

| # | Status | Commit | What it does |
|---|---|---|---|
| 0a, 0b | eval owed | main `d666acc`, `49e4cf5`, `a1b7575` | batch 1 (`launch_evals.ps1`) measures them |
| 0c | waits on 0a/0b numbers | | |
| 0d | done | `dfcba79` | the test's crew has a `log` |
| 1a | done | `84a916e` | a new oil floor branches off another floor's crude line, starting on its margin tile. Replay of `m01264`: floor 2 beside the oil is now reached (it was refused) |
| 1b | done | `fd39ed4` | a workshop cell's belt port takes its biggest input from outside the workshop (site 132 had ports for the cable and circuits its own cells make, which no other site has), and a site's second port may tap the belt into its first (the copper port 9 tiles from that belt). Replay of `m01402`: all four unfed ports plan a link. Old saves get the new ports on restore (fed ports keep theirs) |
| 1c | done | `cab1af4` | a build waiting on plastic queues a producer sized to the gap (once per 30 min) |
| 1d | not started | | first for the next day |
| 2a | done | `dfcba79` | a fed link whose belt carries none of its item for 20 min while its site starves is relinked |
| 2b, 2c | done | main `a1b7575` | |
| 3a | done | `f7dac2a` | circuits, cables and gears for a kit come out of a circuit or gear factory's machines when it is backed up (full output), before any hand crafting. Run 1204 hand-crafted ~6,700 circuits and ~11,000 cables while its circuit factories stood full |
| 3b | no change needed | | `solar-panel` is already a mall item |
| 3c | part done | `b802f30` | the overlay's time split; per-goal walking is not done |
| 4a | done | `dd4698f` | steam tries up to 5 waters within 300 tiles, not the 2 nearest |
| 4b | checked, no change | | panels without accumulators only when steam can't grow, capped at a day share |
| 5a | done | `77770c9` | a stop is taken at the next safe point inside a goal; an outpost gets one after its kit |
| 5b | done | `b802f30` | overlay bar "time � 30 min" from actions.jsonl |
| 5c | done | `11c9e2e` | a rule/floorplan fix that failed twice the same way waits 30 min, doubling to 240; a tap purge cleans the tap |

Tests: 318 targeted tests pass on the merged branch (24 test files). Two failures were already there on main:
`test_belt_safety::test_purge_turns_the_leak_away...` (its stub crew has no `.base`), and
`test_repairs_fields::test_science_links_that_failed_before_logistics...`, which fails only after
`test_head_columns` runs first (it depends on test order).

**Evals to run when you say:**
1. `launch_evals.ps1`: 8 games, debts 0a/0b: base vs main on yellow-1134 and rail-1209.
2. `launch_evals_overnight.ps1`: 4 games of `overnight` on the same checkpoints, against batch 1's main rows.
3. The `ladder` suite on `overnight`, because it changes building and layout.
