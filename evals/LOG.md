# Eval log

One entry per change that was measured, newest first. Each entry gives:
- what changed and why (the scenario it targets);
- the commands run;
- the `compare` verdict, with the key numbers;
- the decision: kept, reverted or reworked.

Keep entries short; the numbers are in results.jsonl.

## 2026-12-07 (evening): the tap purity check follows a line past its undergrounds (`purge-ug`)

- **Problem (stream 1204, minute 640 on):** stone, sulfur and engine units clogged the productivity-module factory's
  (site 79) internal input belt past two underground belts. The tap check stopped at the first underground, never
  saw the junk, and purple science stood at 0 for 300+ game minutes. New checkpoint `copper-stream` (minute 821).
- **Change (`purity._tap_dirt`, +5/-1, one unit test):** the site's own underground belts are looked at with the
  branch and site belts, so the line is followed past them.
- **Result (copper-stream, blue-chain, budget 60, rules):** `compare base-copper purge-ug`: 0/1 vs 0/2, no worse.
  Both purge-ug games purged site 79 (12 belts cleaned); purple at the end 8.6/min vs 0.0 in base. Green 13.4 vs
  31.4 and blue 3.1 vs 6.8: purple now takes iron (iron plate 697 vs 780/min, gears 50 vs 86); nothing went dead.
- **Decision:** kept; merged into main and put on the stream as a self-upgrade (purple is needed for every tech
  left, rocket-silo included).

## 2026-12-06 (midday): merged next-fixes passes `late`; main moves; electric swap for coal-starved columns (`elec-1`)

- **Gate for main (label `nf-late`, d231603, profile rules):** `compare base-late nf-late`: 1/4 -> 2/4, better
  (blue-f828 t 30.3, blue-f315 t 30.5 pass). In base-late two games had red/green/blue dead for 22-25 min; in
  nf-late no game had red, green or blue dead (only purple). Main fast-forwards to this code.
- **Electric swap when coal is short or can't reach a column (branch `elec`, de06dac, +46/-6 lines; user's idea):**
  a coal-fed site counts as coal-starved when 30% or more of its furnaces are out of fuel, or when its coal port is
  unfed and the link to it fails. Such sites are swapped first, without waiting for the next science's blocks or a
  spare-circuits margin (blue must already be automated). When the base burns more coal than it mines, the first
  candidate is swapped too. Before this, the "next science is being built" gate blocked every swap in late games.
- **Result:** `compare nf-late elec-1`: 2/4 vs 2/4, same pass rate, no worse (late-f828 t 33.2 vs 40.9, one game
  only). **The new trigger never fired**: in all four games at most 2 furnaces were out of fuel and coal mined kept up
  with coal burned. So this suite doesn't test it. Merged into next-fixes (no worse, unit tests cover the triggers),
  but not into main, until a checkpoint with a real coal shortage exercises it.

## 2026-12-06 (morning): the night's merges into next-fixes: solar and far fields in, yellow out

Baselines from b7963ca (label `base-late`, profile rules): suite `late` 1/4 (blue-f828 passes), suite `yellow` 0/2.
Three agents worked on their own branches; each one's evals ran its own code (34639a5 or the same fix).
- **Solar (merged, 5d3bdfe):** `compare base-late solar-4`: 1/4 -> 2/4, better. A field was built only where coal
  ran short; no accumulators in any game. Panels without accumulators add no firm capacity (review fix: the first
  version counted day-average panels as capacity, which would brown out every night). Details in the entry below.
- **Far fields (merged as far-3, 9feba55):** `compare base-late far-3`: 1/4 -> 2/4, better. 7a27e55 (turn-in joins on
  the ordinary link path) was merged, then reverted: far-4 did worse than far-3 on late-f828 twice (t 48.1 and
  60.8 against 44.1).
- **Yellow (not merged, branch `yellow`):** yellow-stream improved (dead red/green/blue 86 -> 12 min), late-f315
  got worse (dead green/blue 56/52 -> 106/127). Cause per the agent: when era 4 opens, the segment-5 bus takeover
  re-lays the bus and the plastic line ends up only partly laid, so advanced circuits and blue stop. Yellow is
  still 0 everywhere; the electric-engine workshop also needs lubricant (crude and water on one floor).
- **Ladder on the merge (`from-saves-a`, one game per stage, label `nf-0606c`, b614a5b):** 0/4, as stream-1204.
  Per game the dead minutes match stream-1204 within 3-9 minutes (red-d1de4b 112.5/87.2 vs 109.7/95.9,
  green-d1de4b 210/201 vs 209/200, plastics-d1de4b 201/186 vs 200/185, plastics-3682a2 green 222 vs 226).
  `compare stream-1204 nf-0606c` says "worse somewhere": it sets 4 games against 8 on other checkpoints (the
  aggregate dead minutes). Game by game: no worse. `nf-0606` and `nf-0606b` were stopped (void). `from-saves-b`
  is not run yet.
- Not run: the `late` suite on the merge of both (each was measured alone), and the fresh suite.

Decision: next-fixes carries solar + far-3. main stays at b7963ca until the merged code has run the `late` suite.

## 2026-12-06: until now, every eval game ran the stream checkout's code (fixed in 34639a5)

Found by the yellow agent. The worktrees share freeplay's .venv, whose editable install points `arena.exe` at
`freeplay\`. The game process imported arena (and through it bots/) from there, whatever checkout started the eval and
whatever commit its row names. The fix gives the game process PYTHONPATH=<this checkout>. What each row really ran
(freeplay's reflog):
- 12-03 07:16 to 12-04 13:58: `main` (eb3a187's code). The rows `steady-bus*`, `steady-final`, `final-oil*` and
  `final-coal*` measured the old code, not the steady bus. Their numbers say nothing about it, and `steady-final`'s
  "worse somewhere" against `baseline-1201` compared old code with old code. Results from saves of steady-bus worlds
  ran old code on new worlds.
- 12-04 13:58 to 21:03: the stream branch at that moment (fast-forwarded from next-fixes): `purple-1` to `purple-7`
  are close to their commits.
- `stream-1204`, `stream-1204-rescored` and `base-late`: freeplay at 9e6fc94, the same bot code as their commits. Valid.
The live stream itself always ran its own checkout, so the 12-04 fresh-world blue is real.

## 2026-12-06: AI cost: the ledger, and reports as a cached base plus changes (no eval: the deciders are off in `rules`)

**Ledger (3bd49e7).** On 12-04 it said $9.71 against $14.30 in the usage log. The prices match the pricing page. The
gap: spend was booked only between goals, and sessions restarted during a long goal lost what they had spent since.
It now books every 30 s from its own thread.

**What the 12-04 change did (fcbc501).** The strategist's call went from about 94k fresh input tokens to 37k ($0.17 to
$0.08 a call). Only the system prompt was cached (8-13k tokens). The overseer has not been called since the change.

**Cached base plus changes (5c6b175).** A report is 75-140k characters, and 70-74% of it is the same 28 game minutes
later at the element level, though every top-level section changes. The first call sends the whole report behind a
1-hour cache breakpoint. The next five send the same text (read at 0.05x on Opus/Sonnet 5.5) plus only the changes.
The base is sent again past 6 calls, 50 minutes or changes over 45% of the report.
- Changes against the base: 7% after 2 game minutes; 21-40% after about 28.
- A real check on the stream saves, m718 then m746 ($1.02): the second calls read 50k (strategist) and 71k (overseer)
  tokens from the cache and sent 10k/13k fresh. Their decisions used the changes: the overseer saw that the labs had
  gone idle at 746.
- Estimate: about 40% less decider input per cycle (a 1-hour cache write costs 2x input). Not measured over a game.

**Models (the user left it to me, only if a cheaper one works as well).** Same two stream reports, one call per decider
($0.59):
- Overseer, Opus against Sonnet. At m746 Opus saw that research had stopped (empty queue, only rocket-silo left) and
  ordered rocket-silo. Sonnet read the same report as "research is on rocket-silo" and gave no orders. At m718 Opus
  renewed bans on a coal outpost that had failed again and again; Sonnet gave nothing. **Opus stays.**
- Strategist, Sonnet against Haiku. At m746 Haiku queued rocket-silo, which Sonnet missed. At m718 Haiku's plan was
  sound, and it saw what was already queued. **Haiku now** (arena/cli.py CLAUDE_PLANNER), about a tenth of the price.
  Haiku prompts past 100k tokens pay 5x: the cost code knows that now. The strategist's report is about 60k.
- Checks: unchanged. The overseer picks its own next look within 5-30 game minutes, and the assessor (Haiku) cost $0.36
  on 12-04.
## 2026-12-06: solar field (branch `solar`, labels solar-1 to solar-4, suite late, profile rules)

**Does power limit the late games? Barely.** The four late checkpoints draw 3.8-6.1 MW (measured) against
10.8-17.1 MW of steam engines, and no machine is on low power. In the three 12-05 fresh full games (600 min each) the
"low power" and "power-capacity" alerts never fire. The 8-9 "more steam power" alerts per game come from the expected
load (0.7 x every fed site's full draw), not from what is measured. What does go wrong is coal: boilers at 0 coal 75x
(828) and 13x (315), almost all at one hand-fed station whose chest is out of reach (site 47), and stations that cannot
grow in place ("no room beside it"). New stations are still built on other shore, and none of the steam builds failed
for lack of shore. base-late shows the same pattern: 0 low power, boilers at 0 coal 0-26 times.

**What:** a new module, `solar_field` (bots/brain/solar.py). It builds solar panels, plus accumulators (0.84 a panel)
when batteries can be had. They sit in 3x3 cells either side of small-pole columns, on free land: off ore, off the
floorplan, and out of the band ahead of the spine's end. The crew's connect step wires it in. Its parts come from the
kit (Crew.make), and solar-panel is now a mall item. Every power rule asks `solar.power_fix` which fix to build
(headroom, power-capacity, electric swap, roadmap, close-out, power first):
- steam by default;
- a field with accumulators once batteries can be had;
- panels alone when steam cannot grow (a steam station failed in the last hour, or coal mined < burned). This needs
  green science; the build researches solar-energy if it is not in yet. Panels without accumulators stay under half of
  what the base draws.
power_status adds `solar_kw` (only panels the accumulators carry, 42 kW each), `solar_day_kw` (the rest, day power
that is no capacity), `solar_peak_kw`, `solar_panels` and `accumulators`, so the deciders see them. +253 solar.py,
+117 tests, +45/-23 elsewhere.

**Labels:**
- solar-1: stopped. It ran freeplay's code: the shared venv's editable install. Fixed by 89ea2d9 (cherry-pick of 34639a5).
- solar-2 (53c72c3): panels counted at 42 kW even with no accumulators, and solar was picked whenever solar-energy
  was in. late-f828: two fields, 50 panels; the outpost build that triggered them took 47 min. late-f757: two fields,
  20 panels. Second pair stopped. A review then found panels with no accumulators would brown out every night.
- solar-3: stopped after 2 minutes, superseded.
- solar-4 (5d3bdfe): firm capacity only, panels alone only when steam is stuck.

`compare base-late solar-4`: 2/4 passes against 1/4, **no worse**.

| checkpoint | base-late: pass, t, red/green/blue at end, dead | solar-4 | solar fields built in solar-4 |
|---|---|---|---|
| late-f828 | no, 40.3, 13.8/10.7/6.8, dead r/g/b 21.6, purple 77.2 | no, 40.1, 18.4/15.7/21.7, purple 62.8 | none (steam) |
| late-f757 | no, -, 3.8/1.3/1.1, purple 17.9 | no, -, 3.3/5.7/5.7, none | none (steam) |
| blue-f828 | yes, 33.4, 4.8/5.1/4.1, none | yes, 31.2, 4.1/4.3/4.1, none | 3 fields, 30 panels (coal short) |
| blue-f315 | no, 30.0, 21.0/13.0/12.2, dead r/g/b 24.6 | yes, 30.6, 18.4/15.9/21.3, none | 3 fields, 38 panels (coal short) |

No accumulators anywhere: there is no battery factory in these games. The late-f828 and late-f757 games built no
solar, so their gains are run-to-run noise. On late-f828, solar-2 built 50 panels and ended at red/green/blue
3.6/2.6/5.5. solar-4 built none and ended at 18.4/15.7/21.7, base-late at 13.8/10.7/6.8. That gap is the time the
panels took (crafting their circuits by hand), noise, or both.
**Decision:** the user's. The change is no worse; that it is better is not shown. Solar only shows up in games where
coal runs short.
## 2026-12-06: far fields reach the bus head (labels `far-3`, `far-4`, branch `far`, profile rules)

Suite `late` (blue-holds on late-f828, late-f757, blue-f828, blue-f315) against `base-late` (b7963ca, run in the
freeplay-next checkout; its rows are in that checkout's results.jsonl). In base-late the outposts were built, but the
plates did not arrive:
- 828: a coal outpost's 311-tile trunk found no route, and coal trunks failed "no route inside a corridor", so far
  burner columns stood without fuel;
- 757: far columns stood full because the head column's 7-step link had no free side to join;
- 315: the big iron columns' coal ports stayed unlinked ("routes run 316 tiles, more than a link's 300"), and no trunk
  goal followed.

**Changes** (lines added/deleted in bot code):
- 3484882, outposts.py +103/-13. Trunks no longer search only 12/28/56-wide straight corridors, which the zones' slot
  band walled off. A coarse A* over 4x4 cells comes first (unseen cells are looked at), then the belt is routed
  inside that coarse path.
- 3a42554, crew.py +46/-24, mostly re-indent. A head column's link is joined through its line: from the side, head-on
  behind its first tile, or turning in there.
- bb90bef, crew.py +8/-2. A link refused only for its route length names a trunk, so assess queues the trunk goal and
  the trunk lays it.
- 7a27e55, crew.py +5/-3 (far-4). The boost path (link goals) also uses the turn-in joins. far-3 showed that late-f757's
  far copper column still stood full: only the trunk path had used them.

`far-1` and `far-2` rows are void: they ran the stream checkout's code (no PYTHONPATH for the game; fixed by the
cherry-picked 9feba55) and were stopped early.

**far-3 (9feba55) against base-late**, per game: pass, t_target, dead min, end rates red/green/blue a minute, iron/copper
plate a minute.
- late-f828: fail -> fail. t 40.3 -> 44.1. Dead r/g/b 21.6 + purple 77.2 -> purple 16.7 only (bar 15). End
  13.8/10.7/6.8 -> 12.6/9.8/23.6; iron 388 -> 852, copper 205 -> 265.
- late-f757: fail -> fail. No target on either. Dead purple 17.9 -> 28.3. End 3.8/1.3/1.1 -> 4.2/1.5/1.6; copper
  59 -> 69. The far copper column (site 62) stood full all game, which led to far-4.
- blue-f828: pass -> pass. t 33.4 -> 33.9. Nothing dead either way. End 4.8/5.1/4.1 -> 11.5/10.8/15.7; iron 197 -> 823.
- blue-f315: fail -> **pass**. t 30.0 -> 30.5. Dead r/g/b 24.6 -> none. End 21.0/13.0/12.2 -> 19.1/15.1/10.1. But
  its four iron outposts took about 85 game minutes, and the purple factory step was never reached (base made 4.0
  purple a minute at the end).

`compare base-late far-3` (with base-late's rows added for the call): blue-holds 1/4 -> 2/4, **better; B is no worse**.
**far-4 (7a27e55)**, only on the two games that failed in both earlier rounds:
- late-f757: fail. No target, but **nothing dead** (base-late: purple 17.9, far-3: purple 28.3). End r/g/b
  4.5/2.6/2.7 (base 3.8/1.3/1.1); copper 88 (base 59, far-3 69). The turn-in join was laid: column 62's line
  into column 21's, 68 belts, last belt south at [101, 64].
- late-f828: fail. t 48.1 (far-3 44.1, base 40.3). Dead green 14.6 + purple 39.9 (far-3: purple 16.7; base: r/g/b
  21.6 + purple 77.2). End 8.5/4.8/7.4; iron 543, copper 319. The change acted here as well: an iron boost turning in
  at minute 446.6, which cut the bus head's iron shortfall from 198 to 65 a minute. From there the build order went
  another way (a second iron outpost, 37 min, where far-3 built power and the purple factory). With one game a round
  this cannot be told apart from noise.

`compare far-3 far-4` and `compare base-late far-4` both say WORSE (0/2 against 2/4 and 1/4). That compares only the
two games that failed before against whole suites, and the flag is late-f828's purple dead 39.9. Two more far-4 games
(late-f828 again, and blue-f315) were started at 08:29: eval ids 20261206-082906-d0ab2e and 20261206-082926-2f1aa6.
**Decision:** keep 3484882, 3a42554 and bb90bef (far-3: better, no worse). 7a27e55 waits for those two games: if
late-f828 again does worse than far-3, revert 7a27e55. Before anything is pushed, the `ladder` suite still has to run,
as a logistics change needs.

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
