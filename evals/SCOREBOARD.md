# Eval scoreboard

Written by `python -m evals board` from evals/results.jsonl. Don't edit it by hand.
Every minute is a game minute from the eval's start. "pass" = passes / evals.

## Profile: rules

| batch (label @ commit) | date | boot | red-to-green | green-to-plastic | blue-chain | full |
|---|---|---|---|---|---|---|
| base-late @ b7963ca | 2026-12-06 |  |  |  |  |  |
| stream-1204 @ a81dc00 | 2026-12-05 | 0/2, dead 53.2 | 0/2, dead 109.7 | 0/3, dead 209.2 | 0/3, dead 225.6 | 0/3, 6480 pts, dead 49.5 |
| purple-7 @ 4ec7102 | 2026-12-04 |  |  |  | 0/1, dead 138.8 |  |
| purple-6 @ 59ec042 | 2026-12-04 |  |  |  | 0/1, dead 181.5 |  |
| purple-5 @ 8de8928 | 2026-12-04 |  |  |  | 0/1, dead 38.4 |  |
| purple-3 @ 41fce00 | 2026-12-04 |  |  |  | 0/1 |  |
| purple-2 @ 0948380 | 2026-12-04 |  |  |  | 0/2 |  |
| purple-1 @ 2b0f5ec | 2026-12-04 |  |  |  | 0/1 |  |
| final-coal-2 @ c67b486 | 2026-12-04 |  |  |  | 0/1 |  |
| final-coal @ c67b486 | 2026-12-04 |  |  |  | 0/1 |  |
| final-oil-4 @ c67b486 | 2026-12-04 |  |  |  | 0/1, dead 27.8 |  |
| final-oil-3 @ c67b486 | 2026-12-04 |  |  |  | 0/1 |  |
| final-oil-2 @ c67b486 | 2026-12-04 |  |  |  | 0/1 |  |
| steady-final @ c67b486 | 2026-12-04 | 0/2 | 0/2, dead 123.4 | 0/3, dead 209 | 0/3, dead 167.2 |  |
| final-oil @ c67b486 | 2026-12-04 |  |  |  | 0/1, dead 11.7 |  |

## Profile: full

| batch (label @ commit) | date | boot | red-to-green | green-to-plastic | blue-chain | full |
|---|---|---|---|---|---|---|
| baseline-1201-full @ eb3a187+ | 2026-12-02 |  |  |  | 0/3, dead 192.6 |  |

## Profile: stream

| batch (label @ commit) | date | boot | red-to-green | green-to-plastic | blue-chain | full |
|---|---|---|---|---|---|---|
| stream-1204-rescored @  | 2026-12-05 | 1/2, 95.5 min, dead 53.2 |  |  |  | 3/3, 341.7 min, 6480 pts, dead 49.5 |
| history-zones @ history | 2026-12-01 |  |  |  |  | 0/7, 1780 pts, dead 233.1 |
| history-free-1124 @ history | 2026-11-25 |  |  |  |  | 0/7, 2280 pts, dead 186.6 |
| history-free @ history | 2026-11-23 |  |  |  |  | 0/17, 180 pts, dead 501.7 |

## Last 25 evals

| started | scenario | where | profile | batch | status | pass | to target | end rates /min | dead min | failed-goal min | $ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-06T02:48 | blue-holds | blue-f315 | rules | base-late @ b7963ca | done | no | 30.0 | red 21, green 13, blue 12.2, purple 4, plastic-bar 23 | red 24.6, green 24.6, blue 24.6 | 25.2 | 0.0 |
| 2026-12-06T02:48 | blue-holds | blue-f828 | rules | base-late @ b7963ca | done | yes | 33.4 | red 4.8, green 5.1, blue 4.1, plastic-bar 30.5 |  | 50.8 | 0.0 |
| 2026-12-06T02:47 | purple-yellow | late-f315 | rules | base-late @ b7963ca | done | no |  | red 14.6, green 11.2, blue 3.3, purple 1.1, plastic-bar 15.7 | red 26.2, green 56, blue 52.2, purple 83.2 | 81.4 | 0.0 |
| 2026-12-06T02:47 | blue-holds | late-f757 | rules | base-late @ b7963ca | done | no |  | red 3.8, green 1.3, blue 1.1, purple 2.5, plastic-bar 13.7 | purple 17.9 | 13.1 | 0.0 |
| 2026-12-06T02:47 | blue-holds | late-f828 | rules | base-late @ b7963ca | done | no | 40.3 | red 13.8, green 10.7, blue 6.8, purple 0.3, plastic-bar 63.2 | red 21.6, green 21.6, blue 21.6, purple 77.2 | 48.1 | 0.0 |
| 2026-12-06T02:47 | purple-yellow | yellow-stream | rules | base-late @ b7963ca | done | no |  | red 3.6, green 3.8, blue 19.7, purple 0, plastic-bar 62 | red 85.9, green 85.9, blue 77, purple 168.5 | 99.4 | 0.0 |
| 2026-12-05T06:20 | full | seed 828074920 | rules | stream-1204 @ a81dc00 | done | no | 302.5 | red 6.5, green 3.3, blue 7.5, purple 0.3, plastic-bar 65.2 | purple 49.5 | 76.3 | 0.0 |
| 2026-12-05T06:20 | full | run 20261205-052018-35c93f | stream | stream-1204-rescored @  | done | yes | 302.5 | red 6.5, green 3.3, blue 7.5, purple 0.3, plastic-bar 65.2 | purple 49.5 | 76.3 | 0.0 |
| 2026-12-05T06:20 | full | seed 315719412 | rules | stream-1204 @ a81dc00 | done | no | 341.7 | red 20.4, green 15.6, blue 6.7, purple 1.3, plastic-bar 44 | red 30, green 30, blue 18.7 | 64.2 | 0.0 |
| 2026-12-05T06:20 | full | run 20261205-051958-dedbb6 | stream | stream-1204-rescored @  | done | yes | 341.7 | red 20.4, green 15.6, blue 6.7, purple 1.3, plastic-bar 44 | red 30, green 30, blue 18.7 | 64.2 | 0.0 |
| 2026-12-05T06:19 | full | seed 757466790 | rules | stream-1204 @ a81dc00 | done | no | 433.3 | red 5.5, green 2.2, blue 1.5, plastic-bar 15.9 | red 24.8 | 59.9 | 0.0 |
| 2026-12-05T06:19 | full | run 20261205-051938-e05949 | stream | stream-1204-rescored @  | done | yes | 433.3 | red 5.5, green 2.2, blue 1.5, plastic-bar 15.9 | red 24.8 | 59.9 | 0.0 |
| 2026-12-05T06:19 | boot | seed 828074920 | rules | stream-1204 @ a81dc00 | done | no |  | red 1.4 | red 53.2 | 38.6 | 0.0 |
| 2026-12-05T06:19 | boot | run 20261205-051918-b2d09d | stream | stream-1204-rescored @  | done | no |  | red 1.4 | red 53.2 | 38.6 | 0.0 |
| 2026-12-05T06:19 | boot | seed 315719412 | rules | stream-1204 @ a81dc00 | done | no | 95.5 | red 23.8, green 5.3 |  | 0.4 | 0.0 |
| 2026-12-05T06:19 | boot | run 20261205-051905-977f74 | stream | stream-1204-rescored @  | done | yes | 95.5 | red 23.8, green 5.3 |  | 0.4 | 0.0 |
| 2026-12-05T00:38 | blue-chain | plastics-148b5e | rules | stream-1204 @ a81dc00 | done | no |  | red 21.1, green 0, plastic-bar 0 | red 35.8, green 62.3 | 49.1 | 0.0 |
| 2026-12-05T00:38 | blue-chain | plastics-3682a2 | rules | stream-1204 @ a81dc00 | done | no |  | red 17.5, green 0, plastic-bar 17.6 | green 225.6 | 45.2 | 0.0 |
| 2026-12-05T00:38 | blue-chain | plastics-d1de4b | rules | stream-1204 @ a81dc00 | done | no |  | red 0, green 0 | red 199.6, green 185.4 | 86.6 | 0.0 |
| 2026-12-05T00:37 | green-to-plastic | green-148b5e | rules | stream-1204 @ a81dc00 | done | no |  | red 0, green 0 | red 65.2, green 82.1 | 15.7 | 0.0 |
| 2026-12-05T00:37 | green-to-plastic | green-3682a2 | rules | stream-1204 @ a81dc00 | done | no | 128.9 | red 17.2, green 0, plastic-bar 18.6 | green 162.2 | 25.2 | 0.0 |
| 2026-12-05T00:37 | green-to-plastic | green-d1de4b | rules | stream-1204 @ a81dc00 | done | no |  | red 0, green 0 | red 209.2, green 200.1 | 15.8 | 0.0 |
| 2026-12-05T00:36 | red-to-green | red-3682a2 | rules | stream-1204 @ a81dc00 | done | no | 74.3 | red 38.5, green 27.4 |  | 3.7 | 0.0 |
| 2026-12-05T00:36 | red-to-green | red-d1de4b | rules | stream-1204 @ a81dc00 | done | no | 35.8 | red 0, green 0 | red 109.7, green 95.9 | 31.7 | 0.0 |
| 2026-12-04T16:41 | blue-chain | steady-blue328 | rules | purple-7 @ 4ec7102 | done | no | 32.3 | red 0, green 0, blue 0, purple 0, plastic-bar 0 | red 136.4, green 130.3, blue 138.8, purple 123.8 | 43.6 | 0.0 |
