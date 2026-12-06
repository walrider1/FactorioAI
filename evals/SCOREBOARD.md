# Eval scoreboard

Written by `python -m evals board` from evals/results.jsonl. Don't edit it by hand.
Every minute is a game minute from the eval's start. "pass" = passes / evals.

## Profile: rules

| batch (label @ commit) | date | boot | red-to-green | green-to-plastic | blue-chain | full |
|---|---|---|---|---|---|---|
| solar-4 @ 5d3bdfe | 2026-12-06 |  |  |  |  |  |
| solar-3 @ a9a4fa9 | 2026-12-06 |  |  |  |  |  |
| solar-2 @ 89ea2d9 | 2026-12-06 |  |  |  |  |  |
| solar-2 @ 0bf1771 | 2026-12-06 |  |  |  |  |  |
| solar-1 @ 53c72c3 | 2026-12-06 |  |  |  |  |  |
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
| 2026-12-06T06:38 | blue-holds | blue-f315 | rules | solar-4 @ 5d3bdfe | done | yes | 30.6 | red 18.4, green 15.9, blue 21.3, plastic-bar 72 |  | 25.5 | 0.0 |
| 2026-12-06T06:36 | blue-holds | blue-f828 | rules | solar-4 @ 5d3bdfe | done | yes | 31.2 | red 4.1, green 4.3, blue 4.1, purple 0.3, plastic-bar 22.3 |  | 25.5 | 0.0 |
| 2026-12-06T05:05 | blue-holds | late-f757 | rules | solar-4 @ 5d3bdfe | done | no |  | red 3.3, green 5.7, blue 5.7, plastic-bar 17.5 |  | 4.3 | 0.0 |
| 2026-12-06T05:04 | blue-holds | late-f828 | rules | solar-4 @ 5d3bdfe | done | no | 40.1 | red 18.4, green 15.7, blue 21.7, purple 0.8, plastic-bar 113.3 | purple 62.8 | 54.9 | 0.0 |
| 2026-12-06T05:00 | blue-holds | late-f757 | rules | solar-3 @ a9a4fa9 | stopped | no |  | red 3.4, green 3.4, blue 0.8, plastic-bar 11 |  | 0 | 0.0 |
| 2026-12-06T05:00 | blue-holds | late-f828 | rules | solar-3 @ a9a4fa9 | stopped | no |  | red 3.3, green 3.6, blue 4, plastic-bar 21.1 |  | 0.4 | 0.0 |
| 2026-12-06T04:54 | blue-holds | blue-f315 | rules | solar-2 @ 89ea2d9 | stopped | no |  | red 10.4, green 5.4, blue 10.3, plastic-bar 105.2 |  | 0 | 0.0 |
| 2026-12-06T04:54 | blue-holds | blue-f828 | rules | solar-2 @ 89ea2d9 | stopped | no |  | red 10, green 10.1, blue 10.3, plastic-bar 30.2 |  | 0 | 0.0 |
| 2026-12-06T03:20 | blue-holds | late-f757 | rules | solar-2 @ 0bf1771 | done | no |  | red 3.8, green 2.3, blue 1.7, purple 0.2, plastic-bar 21.7 |  | 0.9 | 0.0 |
| 2026-12-06T03:19 | blue-holds | late-f828 | rules | solar-2 @ 0bf1771 | done | no | 40.9 | red 3.6, green 2.6, blue 5.5, purple 1.3, plastic-bar 24.6 | red 45.3, green 49.5, blue 34.6, purple 20.2 | 27.5 | 0.0 |
| 2026-12-06T03:04 | blue-holds | late-f757 | rules | solar-1 @ 53c72c3 | stopped | no |  | red 4, green 2.6, blue 1, plastic-bar 11.9 |  | 0 | 0.0 |
| 2026-12-06T03:03 | blue-holds | late-f828 | rules | solar-1 @ 53c72c3 | stopped | no |  | red 4.5, green 4.5, blue 4.6, plastic-bar 21.2 |  | 0.4 | 0.0 |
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
