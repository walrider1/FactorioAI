# Eval log

One entry per change that was measured, newest first. Each entry gives:
- what changed and why (the scenario it targets);
- the commands run;
- the `compare` verdict, with the key numbers;
- the decision: kept, reverted or reworked.

Keep entries short; the numbers are in results.jsonl.

## 2026-12-06 (later): late-f315 regression, a starvation gate (label `yellow-4`, commit 5ae413a, profile rules)

**What the logs show (production per minute from the game statistics, 10-minute steps):**
- base-late collapses too: green, blue and iron fall from minute ~610 (smelter columns out of coal; iron plates down
  to 7 a minute at 629). It recovers from minute 703: the crew fed coal into the smelter columns (sites 36, 59, 62, 72)
  at 707-709, iron went back to 660 and green to 11-12, blue to 15-18.
- In yellow-2, yellow-3 and yellow-4, **plastic falls to 0 within ten minutes of the third circuit block's build** (683,
  668 and 671). That build carries the segment-5 bus takeover ("segment 4's bus is segment 5's now: 72 of its pieces
  come up", and "plastic-bar ... only as far as the standing blocks"). Before it the bus site listed plastic as fully laid;
  after it, plastic is in `partial`. With no plastic, advanced circuits and blue stop (AC 0 from 706 in yellow-4), and
  green never comes back. base-late never takes the bus over (era 4 stays shut), and its plastic recovers to 50-85.
- So plates drawn by era-4 blocks and the crew's time (the guess) do not explain it: green and blue were already dead
  when the frame, low-density and utility blocks went up. The bus takeover's plastic line is the likely cause; it is
  not proven which pieces (yellow-3 later logged "site 32 (bus): 120 of its buildings were never placed", first at
  (38.5, 95.5), beside the oil terminals at x 66, y 92-100).

**Change (a9f9a6d, reworked in 5ae413a; +26 bot lines in zones.py):** a build-order step past FINAL_ERA, and a later era's
head inputs, wait while a pack the current research takes is made slower than 2 a minute. The first version read the
sites' health, which these games never refresh (identical in every save); it would have held yellow-stream too. Its two
yellow-4 rows at a9f9a6d were stopped after 3 game minutes and are void. On the yellow-3 saves, 5ae413a holds late-f315
from minute 599 and never holds yellow-stream. In yellow-4 it held the robot-frame and later steps on late-f315, but the
third circuit block was already queued when the era opened (579) and still went up at 671, taking the bus over with it.

| game | label | end red / green / blue / purple | dead red / green / blue / purple |
|---|---|---|---|
| yellow-stream | base-late | 3.6 / 3.8 / 19.7 / 0 | 85.9 / 85.9 / 77.0 / 168.5 |
| yellow-stream | yellow-3 | 5.1 / 14.0 / 5.5 / 0 | 11.7 / 11.7 / 11.7 / 133.1 |
| yellow-stream | yellow-4 | 4.7 / 15.0 / 5.1 / 0 | 11.7 / 11.7 / 11.7 / 124.3 |
| late-f315 | base-late | 14.6 / 11.2 / 3.3 / 1.1 | 26.2 / 56.0 / 52.2 / 83.2 |
| late-f315 | yellow-3 | 6.1 / 0 / 0 / 2.1 | 16.0 / 95.8 / 102.7 / 0 |
| late-f315 | yellow-4 | 5.9 / 0.3 / 1.3 / 2.8 | 16.1 / 105.5 / 126.5 / 0 |

**Decision:** not "no worse" on late-f315; the branch stays unmerged. yellow-stream keeps its gain. Next: make the
segment takeover keep the oil block's plastic (and coal) lines whole, or keep the third circuit block (the takeover's
first build) behind the same gate. Left for later as asked: the electric-engine workshop's lubricant (crude and water
on one floor) and the workshops' water routes.

## 2026-12-06: yellow science, from the purple-yellow checkpoints (labels `yellow-2`, `yellow-3`, branch `yellow`, profile rules)

Suite `yellow` (purple-yellow on yellow-stream and late-f315, 240 min, pass at yellow 2 a minute over 30 min), against
`base-late` (b7963ca, rows in freeplay-next's results.jsonl).

**What blocked yellow (base-late logs):**
- late-f315: era 4 never opened. "segment 5 not opened: mixed lane at (-87, 78)": a built growth copy (make-8) was
  dropped from the new segment's plan when the kit changed, and its slot was given to a yellow block.
- yellow-stream: era 4 was open, but nothing asked for its blocks: the build order stopped at FINAL_ERA (3), and
  the labs have no yellow lane for the science check.
- Both: the processing-unit, battery and electric-engine workshops planned whole chains (processing units at 10 a
  minute: 26 machines and 727 crude a minute) and failed gathering 1777 iron plates.

**Changes:**
- 760235b: built blocks and copies keep their slots when a segment is planned again; the build order covers an
  open era past FINAL_ERA; workshops take what the floorplan makes (bus items, the oil block's plastic and sulfur) as
  supplied, so processing units are 4 machines and no refinery; the courier takes bus items out of their machines.
- 0104dd9: evals start the game with this checkout on PYTHONPATH. The shared .venv's editable install points at
  `freeplay\`, so every eval before it played the stream checkout's code. **`yellow-1` rows are invalid** for this
  reason (stopped early).
- 53cd6e3: a workshop is "mostly failed" against everything it placed, not its cell buildings only (yellow-2: a
  131-building battery workshop was torn down over one refused pipe); a new segment's head-input workshops queue
  first after the rule floor (yellow-2, late-f315: still waiting 60 min after the era opened).
- 77f43c3: an oil floor goes beside a pumpjack whose output a pipe can take (yellow-2: the electric-engine floor
  went beside the oil block's field, 600 tiles from the free pumpjack).

**Results (no game makes yellow; nothing passes):**

| game | label | end red / green / blue / purple | dead red / green / blue / purple |
|---|---|---|---|
| yellow-stream | base-late | 3.6 / 3.8 / 19.7 / 0 | 85.9 / 85.9 / 77.0 / 168.5 |
| yellow-stream | yellow-2 | 16.6 / 12.2 / 2.0 / 0 | 73.3 / 73.3 / 74.5 / 141.4 |
| yellow-stream | yellow-3 | 5.1 / 14.0 / 5.5 / 0 | 11.7 / 11.7 / 11.7 / 133.1 |
| late-f315 | base-late | 14.6 / 11.2 / 3.3 / 1.1 | 26.2 / 56.0 / 52.2 / 83.2 |
| late-f315 | yellow-2 | 5.4 / 0 / 0 / 4.7 | 15.1 / 74.9 / 90.2 / 74.9 |
| late-f315 | yellow-3 | 6.1 / 0 / 0 / 2.1 | 16.0 / 95.8 / 102.7 / 0 |

The yellow chain now gets built: in yellow-3 the utility block stands at minute 817 (yellow-stream) and 718
(late-f315); robot frame, low-density structure and the third circuit block stand before it. The battery workshop
stands (yellow-stream, 849). What stops yellow now: the electric-engine workshop (lubricant needs crude and water on
one floor) finds no water route at the oil floor beside the free pumpjack (yellow-stream) or no crude route
(late-f315), and the processing-unit and battery workshops fail on "no pipe route for water ... to its net".

**Worse somewhere:** late-f315 loses green and blue for the last 75 to 100 min (base-late: 52 to 56). Its era-4
blocks (a third circuit block, low-density structure) take copper and iron from a bus that is already short (iron
patches near the base mined out, copper 28 a minute at the end). Not fixed.

`compare` cannot see base-late (another checkout's results); compared by hand above. **Decision:** not ready to merge
as "no worse" (late-f315). The era-4 opening fixes are needed for yellow at all; the plate competition and the
workshops' water and crude routes are next.

## 2026-12-05: evals on the stream code (label `stream-1204`, commit a81dc00, profile rules)

The stream's code (`next-fixes`) against `main`'s baselines: `baseline-1201` for the saves and boots, `old-bus` for the
full games. New suites `from-saves` and `fresh` split the ladder by how a game starts (same bars and budgets): the
arena allows 30 fresh games in 24 hours, and yesterday used them up.

**Fresh full games, 600 min: much better.** All three reach the blue target (blue at 5 a minute or more for 30 min),
at minutes 302, 342 and 433. Points 6480, 4980 and 6480, against 780, 2080 and 0 for `old-bus`. Purple is made on
two maps. Rates for the last 30 min (red / green / blue): 828074920 6.5 / 3.3 / 7.5, 315719412 20.4 / 15.6 / 6.7,
757466790 5.5 / 2.2 / 1.5. No row passes, because each has 1 to 3 "teardowns". Every one of those is a mine removed
from mined-out ground, or a hand-fed mine replaced by a belt-fed one. None is a working block. The scorer counts every
`force` goal; changing that needs the user's OK.

**Boots:** 0/2 for both versions. 315719412 reaches red 5 a minute at 95.5 (the baseline never did), and fails on 2
teardowns of the same kind.

**From saves (all old-bus worlds): same pass rate (0), longer dead science.** red-to-green on red-3682a2 is better (green
27 a minute against 8.5, nothing dead). green-to-plastic on green-3682a2 now makes plastic (18.6 a minute) but green is
dead 162 min, against 57. blue-chain is 0/3 on both, with green dead 226 min on plastics-3682a2, against 114. The cause in
that game: at the era change the zones rework removes the working circuit block (site 31) to rebuild it on the new
segment, whose head gets no plates yet ("the bus head takes 162 copper-plate/min and gets 0"). So there are no circuits and
no green. Only old-bus worlds take this path; new worlds keep their blocks.

`compare baseline-1201 stream-1204`: worse somewhere (dead science on the old saves). `compare old-bus stream-1204`: no worse.
**Decision:** the user's (main stays on the old code until then). These checkpoints are all from the old bus layout and should be
replaced by steady-bus checkpoints from these fresh games (`evals scan` on the three runs).

## 2026-12-04 (evening): live on stream from a fresh world, fixed while it played (run 20261204-125903-4a3b00)

The user's rule for today: stream it, and fix, resume or restart what goes wrong until 21:00. **No eval backs these
changes** (about 40 commits, aa3394d to the end of `next-fixes`), so `main` stays on the old code until `compare` says no worse.

**A fresh world reached machine-made blue science for the first time** (no hand-made packs, but 17 restarts with code fixes). Game minutes: red 88, green 144,
blue 354, purple researched 420 and made 478, yellow researched 639. In the last
10 game minutes before the stream ended (minute 731): red 15, green 15, blue 22, purple 14 used a minute (from stock; it makes
about 2), all 8 labs working. Yellow has no factory yet: its processing-unit, battery and electric-engine workshops were being built.

**What held it back, in order of effect:**
- Plates: every new far field failed. It asked for electric furnaces nobody could make, or smelted on the wrong side of
  the base. Fields now smelt by the bus head, with furnaces the crew can have.
- An advanced-circuit factory stood idle for hours: its branch off the bus was full of gears and stone after a re-lay. Such
  branches now raise an alert and get cleaned.
- Yellow's workshops waited for pumps, whose engine units only machines can make. The crew now takes them out of the machines.
- Purple science grew while no research took it, and then counted as "does not come" with 750 packs on the belts.
- The AI was off from 15:20 to 18:40: the daily cap was reached. The strategist's report listed every laid bus tile (95k of 134k
  tokens a call); without it and what the overseer got twice, the same calls should cost about a third less (estimate).

**Open:**
- Not seen live yet: the bus-tap cleaning (queued all evening behind long builds; the rules now put it first), the shorter
  legs of long walks, modules asked for only when they can be had.
- The far copper smelter (site 97, 480 plates a minute) does not reach the bus head. The line it should join is almost all
  tunnels, and its one free side-join spot is walled in. The corner at (-98, -3) has room, but a join there halves the main belt.
- Site 20 (copper smelter) is reported as waiting on coal, but its ore field is mined out.
- No shore is left for a new power station; the far coal field (590 tiles) has no route.
- The AI spend ledger undercounts: $9.5 against $13.8 in the usage log for this run.

**`purple-1` to `purple-7`** (rules, blue-chain from `steady-purple828` and `steady-blue328`): blue reached its target after
about 30 minutes, but no row passes. `purple-6` and `-7` played all 400 minutes and ended with every science at 0:
copper ran out, most likely the far-field bug fixed above. Not run again on the fix.

## 2026-12-04 (afternoon): blue science from a clean save, no help (labels `final-oil` to `final-oil-4`, `steady-final`)

`steady-oilcheck828` (828074920, minute 224, red and green only) went to machine-made blue science by itself: oil block at
265, coal to it at 268, blue factory at 307, 80 blue packs by 313. Three bugs stopped it before (commit aa3394d):
- The oil block's water pipe ran past a new steam engine and filled with steam: no sulfur.
- Each new block was queued ahead of the coal trunk to the oil block. 40 minutes later its way in was built over.
- No single near mine had the 56 coal a minute asked for, so the only trunk tried came from 400 tiles away. The head
  port now takes what a near mine has left (46).

Ignore the rows `final-oil` to `-3`, `final-coal*` (stopped on purpose), and `steady-final`'s two boots (`no_start`: the
arena's daily limit of fresh games for the test checkout).

**Ladder `steady-final` against `baseline-1201`: worse somewhere.** Same pass rate everywhere, but on green-to-plastic's
three old-bus saves science stood still longer (209 against 197, 130 against 57, 149 against 135 minutes). Not looked into.
**Decision (the user, 13:30):** the code goes on the stream on a new world anyway (branch `stream-1204`) and is fixed while
it plays. `main` stays on the old code until `compare` says no worse.

## 2026-12-04: one steady bus, and the first automated blue science (labels `steady-bus` to `steady-bus-25`)

**What changed.** A new world's bus is planned once for eras 1 to 3 and every line keeps its lane. An era change adds
to the bus and takes nothing up; blocks grow in their own slot. Oil, engines and blue science have slots from the start.
Old worlds keep their old bus.

**Result so far: blue science runs by machine for the first time.** None of these packs were hand-made.

| Map | From the save at (min) | Red / green / blue a minute | Blue packs made |
|---|---|---|---|
| 828074920 | 523 | 9.9 / 9.9 / 9.5, steady for 30 min | 416+ |
| 315719412 | 342 | 4.8 / 6.2 / 8.3 | 206+ |
| 757466790 | 288 | 11.1 / 16.8 / 0 (engines just built, no steel on the bus yet) | 0 |

Both blue games reached the `blue-chain` target (5 a minute for 30 min) at 30 and 90 min. Their rows still say "not
passed": they were stopped when the session ended, and 828074920 also has one teardown. These games went on from saves,
with fixes between them. No fresh game has reached blue on the final code yet.

**Not verified:** the oil block on 828074920 from the clean save `steady-e7ee81`. The crude line was reserved, but the block
was not built in the 50 minutes played.

**What held blue back, found one after the other:**
- Steel columns put each furnace's plates into its own chest, so the bus got 3.75 a minute of 72.
- The labs waited on a blue tech while 2 packs an hour came in; red and green backed up.
- Research was queued only on the foreman's rounds, and back-to-back builds left none: labs idle for 50 min.
- The oil block's coal terminal was closed by a free lane tile; unseen land hid the way from the wells to the block.
- The close-out and repairs went ahead of the build order's next step.

**Old layouts on the same three maps, 600 min, fresh** (`old-bus` = commit e780f6f, `free-form` = no floorplan):

| Map | Old bus | Free-form |
|---|---|---|
| 757466790 | red 0, green 0 (2 teardowns) | red 5.4 (5 teardowns) |
| 315719412 | red 0, green 0 (6 teardowns) | no science (3 teardowns) |
| 828074920 | no science (4 teardowns) | red 9.9, green 0 (2 teardowns) |

**The scorer changed (the user's OK): an upgrade is not a teardown.** Rows from before 14da961 count more teardowns than
newer ones, so don't compare that column across it. A mined-out mine's removal and a rebuild of the same kind still
count.

**Rows to ignore** (stopped on purpose, cut short, or refused): `steady-bus-2` to `-7`, `-9`, `-14` to `-16`, `-18`, `-19`,
`-20`, `-22`, `-24`; the stopped runs in `-8`, `-10`, `-11`, `-17`, `-23`; the three `no_start` rows of `-23` (the arena's 30
fresh games a day were used up).

**Ladder:** `steady-ladder` (code changed while it ran) was the same as `baseline-1201` on pass rate, boot better (1/2
against 0/2), but `compare` says "worse somewhere" on dead science minutes. It is rerun on the final code before
anything goes to main. **Decision: pending**, the code stays on branch `next-fixes`.

**To do next, on f524b27 or later** (free, `rules` profile):
1. `python -m evals suite ladder --label steady-final --detach`, then `compare baseline-1201 steady-final` and
   `compare science-alive-4 steady-final`.
2. `python -m evals suite full --label steady-final --detach`, then compare with `old-bus` and `free-form`.
3. Go on from `blue-running-828`, `blue-running-315` and `steady-eng757` (checkpoints.yaml).

The arena allows 30 runs in 24 hours, saved games that go on included in the count. Fresh games are refused until about
06:00 on 2026-12-05.

## 2026-12-03: why running science dies (diagnosis of the 0/10 ladders)

`bus-guard` (commit 0c0f9af, the bus-repair fix) scored almost exactly like the baseline: 0/10, the same dead
minutes on the same checkpoints. So the failures reproduce. Four agents and I traced them on the game logs:

| Map / stage | What kills science | Where |
|---|---|---|
| d1de4b red-to-green, blue-chain | **Segment change-over.** `adopt_bus` keeps old bus pieces on tiles the new segment reuses even when they face another way (red's copper tap stood west, not north). It also takes the old bus up first, poles included: 12 min with no power at red and green, 25 min with no bus. Repair cannot fix a wrong-way plain belt ("rotate it instead"). | zones.adopt_bus, gaps.repair |
| 3682a2 blue-chain | **Break before make.** `rework_old` takes the only circuit block up inside the bus goal. The new design fails (it uses fast undergrounds the place call refuses, from an old save's stored kit), and green runs dry. | zones.rework_old, zones.segment kit |
| 3682a2 green-to-plastic | **A purge cut the plate feed.** Iron ore got onto the bus head's plate belt; the purge turned every side join dead, including the iron-plate one. | purity._stop_leak |
| 148b5e green-to-plastic, blue-chain | **Research goes idle.** `auto_research` only picks techs on the rocket path; once its red+green ones are done and blue isn't made, the labs stop, red and green back up to a halt (scored as dead). Then 4,768 instant lab rounds and 1,878 instant waits (a wait begun with idle labs returned at once). | crew.auto_research, crew.wait, Foreman._labs_starving |
| boot (both seeds) | **Power dies.** A belt-fed station replaces the hand-fed one, taps its water, then the replace removes the old station with its pump: no power for the last 85-95 of 150 min. A stale no_power count sent ~500 "connect" goals in a row. The build order put a second gear block before red. | crew._remove, crew._connect, build_order.steps_of |
| d1de4b green-to-plastic | Long side goals while science is dead: an underground-belt mall block (61 min), a copper-cable block (36 min); the stall text said "no factory makes red, green" while both stood starved. | mall.check, crew.research_stall |

Noted, not changed (needs your OK): the scorer counts a burner-to-electric mine upgrade or a mined-out mine's
removal as a "teardown", which fails the boot guard; the guard was meant for working production blocks.

### Rounds tonight (rules profile, ladder, 10 games at once from round 2)

- **`science-alive`** (15335bb): stopped after about 60 game minutes, because d1de4b already showed the same deaths
  at the same minutes. That led to two findings:
  - Segment 2's bus reuses most of segment 1's tiles, so "take up only what is in the way" still took up 10 poles
    and 400 belts first. Now each stale piece comes up just before a new piece needs its tile.
  - **Underground hijacks.** Factorio pairs a new underground with any old one in reach, and flips it to do so. A
    bus exit placed inside the old bus's iron pair cut iron to every factory (green-d1de4b, minute 227). Eight more
    flipped onto the line feeding red and green. Now `ug_hijack` takes such a piece back up and leaves a gap.
- **`science-alive-2`** (2b85896): 0/10 (baseline 0/10). `compare` says worse somewhere, so it is not pushed.

  | Game | Dead science, baseline → now (min) | Notes |
  |---|---|---|
  | d1de4b red-to-green | red 127 → 100, green 112 → 77 | green target at 39 min |
  | 3682a2 red-to-green | target 85 → 164 min | red dead 27, so the guard fails |
  | d1de4b green-to-plastic | red 197 → 185, green 197 → 178 | |
  | 148b5e green-to-plastic | red 135 → 98, green 128 → 134 | the goal loop is gone: 181 goals instead of 4,660 |
  | 3682a2 green-to-plastic | green 57 → 83 | worse |
  | blue-chain, all three | worse | |
  | boot, both seeds | not met | baseline seed 828 met it at 117 min |

  What the logs showed for this round:
  - **Two buses on one spine.** A slot factory's "bus first" made a new bus site for segment 2 on top of segment
    1's live bus, before the bus goal had adopted it. Fixed in round 3: every lay adopts first.
  - **Labs taken up before any blue existed** (3682a2 blue, research stopped for 150 min). Fixed in round 3: the
    labs wait for the new era's pack.
  - **The reworked circuit block starves** once the new bus is laid, and its replace waited 130 min in the queue.
    Fixed after round 3 started: the replace goes to the front.
  - **Boot.** The tier-1 close-out (mine swaps, a copper-cable factory, 63-131 min) ran before red; red was proposed
    only at minute 145. Fixed in round 3: the close-out fixes only what is broken while the build order has a block
    ready. On seed 828 the bus head's plate belt is polluted by an outpost's ore trunk, which side-loads into it
    (minute 66.7: a smelter column's ore port was put on the plate belt's tile). Not fixed yet.
  - **The biggest remaining cause: era change-overs re-route the whole bus.** On d1de4b red-to-green, segment 2
    meant 836 pieces moved (247 facing the wrong way) over 41 min, and segment 3 another 46 min. Copper died during
    the first. The planner tries `relay` (keep the old lanes) but falls back to a fresh bus whenever the kept lanes
    clash (zones.py, `_design_segment`: "the whole bus planned again"). Making that fallback gentle, or planning the
    bus once for the final era, is the structural fix (progress-plan phase 3).
- **`science-alive-3`** (e0705db): stopped at about 60 game minutes. On d1de4b, segment 3 had opened while segment
  2's bus was never laid, so adoption found no segment-2 bus and made a new one. Fixed: adoption walks back to the
  newest bus that stands.
- **`science-alive-4`** (e780f6f, every fix above): **0/10, `compare` says worse somewhere.** Not pushed.

  | Game | Baseline | science-alive-4 |
  |---|---|---|
  | boot 315719412 | red never automated | red target at 143 min (red dead 44) |
  | boot 828074920 | red at 117 | **red at 88**, dead 14; fails only on "teardowns" (burner-mine upgrades) |
  | d1de4b red-to-green | dead 127 / 112 | dead 101 / 78 |
  | 3682a2 red-to-green | target at 85 | not reached (red dead 29) |
  | d1de4b green-to-plastic | dead 197 / 197 | dead 204 / 188 |
  | 148b5e green-to-plastic | dead 135 / 128 | dead 122 / 107; no goal loop |
  | 3682a2 green-to-plastic | dead 16 / 57 | dead 10 / 93 |
  | blue-chain 148b5e | dead 29 / 69 | dead 31 / 66 |
  | blue-chain d1de4b | dead 168 / 100 | dead 215 / 210 |
  | blue-chain 3682a2 | green dead 114 | green dead 227 |

  - **Boot improved clearly:** the close-out gate, the pump fix and the connect fix.
  - Science that dies at an **era change-over did not get better.**
    - Every segment change re-routes the live bus, and a slot factory's "bus first" re-routes it too.
    - The new line ends with gaps it cannot place, while the old pieces on shared tiles are already gone.
    - d1de4b green-to-plastic: copper is cut at minute 230 in every round.
- **Decision:**
  - The code stays on branch `science-alive` (pushed). Local main is set back to eb3a187 for the bot code, so
    nothing unmeasured reaches the stream.
  - The rounds' data and this log are on main.
- **Next, in this order:**
  1. **Per-line make before break on a bus change-over:** re-route a network only when every tile of its new
     route can be placed, else keep its old line standing. Better still, plan the bus once for the final era
     (`relay` moves about a third of the old pieces even on the test map: 556 of 1,715 dropped, 55 turned).
  2. **Ore trunk into a plate belt:** a column's ore port put on the bus head's plate tile (boot 828, 3682a2).
  3. **Scorer, your call:** count a teardown only for a production block (factory, labs, workshop, slot), not for a
     burner-mine upgrade. Boot 828 would then pass.

## 2026-12-02: baseline results (commit eb3a187)

**Rules ladder** (`baseline-1201`, 10 evals, no LLM): **0 of 10 passed**.
- The failure common to every stage: **red/green science that was running dies**. In 9 of 10 games a science was
  dead for more than 15 min, and in 6 games for more than 100 min.
- Per stage:

  | Stage | Map | Target reached (min) | Dead science (min) | Failed goals (min lost) | Notes |
  |---|---|---|---|---|---|
  | boot | 315719412 | never | none | 7 (1) | red-tech researched but red never automated in 150 min; 3 teardowns |
  | boot | 828074920 | 117 | red 13 | 9 (4) | met the target; failed the guard on 1 teardown |
  | red-to-green | d1de4b | 37 | red 127, green 112 | 12 (11) | green ran, then both died |
  | red-to-green | 3682a2 | 85 | red 11, green 26 | 20 (5) | 2 teardowns |
  | green-to-plastic | d1de4b | never | red 197, green 197 | 7 (101) | science died at once; no oil |
  | green-to-plastic | 3682a2 | never | red 16, green 57 | 42 (31) | reached oil, plastics and blue-tech at 97 min, but no plastic-bar output |
  | green-to-plastic | 148b5e | never | red 135, green 128 | 45 (33) | 4,660 goals: a goal loop |
  | blue-chain | d1de4b | never | red 168, green 100 | 10 (121) | |
  | blue-chain | 3682a2 | never | green 114 | 81 (156) | |
  | blue-chain | 148b5e | never | red 29, green 69 | 46 (25) | 2,711 goals: a goal loop |

**Deciders on the blue stage** (`baseline-1201-full`, Claude deciders, $14.46 in total): **0 of 3 passed**, and no
game made a blue pack.

| Map | Played (min) | Dead science (min) | Failed goals (min lost) | Forbids | Teardowns | Spend | Notes |
|---|---|---|---|---|---|---|---|
| 148b5e | 145 (ended early) | green 29 | 26 (36) | 4 | 0 | $3.19 | best game: plastic 28/min, engines 12/min and steel 15/min at the end; green died |
| 3682a2 | 210 (ended early) | green 141 | 47 (152) | 20 | 4 | $6.65 | |
| d1de4b | 240 | red 193, green 145 | 29 (86) | 18 | 1 | $4.62 | |

- The deciders get further on the blue chain than the rules: plastic, engines and steel all run on map 148b5e.
- The problem is the same either way: green science dies.
- Two games ended early, most likely on the per-eval spend caps.

**What this means:** keeping running science alive (Phase 1: bus repair, one bus per spine, research never idles)
comes before any blue-chain work. Next: the bus-repair fix (0c0f9af) on the rules ladder, label `bus-guard`.

## 2026-12-01: eval system set up, baseline

- **Why:** for five days we judged changes by watching single live runs on different maps. The floorplan runs got
  worse than the older free-form runs, and we couldn't tell which change did it.
  - Free-form runs (Nov 24–25) researched blue at 261–407 game minutes.
  - Floorplan runs (Nov 27–Dec 1) researched blue at 311–561, or never.
  - No run ever automated blue.
  - See docs/run-a4380a-review.md and docs/progress-plan.md.
- **Built:**
  - evals/ (scorer, runner, suites, scoreboard);
  - `--runs-dir` for local-run;
  - the monitor skips runs/eval;
  - 8 checkpoints on 3 floorplan maps.
- **Backfill:** 31 earlier runs scored as `full` (profile `stream`, labels `history-free` and `history-zones`).
- **History compare** (`python -m evals compare history-free-1124 history-zones --profile stream`):
  - full-game median 2280 points free-form (7 runs) vs 1780 floorplan (7 runs);
  - floorplan science dead up to 233 min;
  - verdict: worse.
- **Smoke** (2 games at once, rules profile):
  - fresh boot played normally;
  - the resume from checkpoint plastics-d1de4b kept red 17 and green 16/min, the same as at the save.
  - Two scorer bugs were found and fixed:
    - rows lost their status;
    - a resumed game counted its pre-checkpoint totals. Checkpoints now carry base.json.
- **Baseline:** `python -m evals suite ladder --label baseline-1201 --detach` (rules profile), started after this
  commit.
