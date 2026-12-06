# Eval scoreboard

Written by `python -m evals board` from evals/results.jsonl. Don't edit it by hand.
Every minute is a game minute from the eval's start. "pass" = passes / evals.

## Profile: rules

| batch (label @ commit) | date | boot | red-to-green | green-to-plastic | blue-chain | full |
|---|---|---|---|---|---|---|
| yellow-4 @ 5ae413a | 2026-12-06 |  |  |  |  |  |
| yellow-4 @ a9f9a6d | 2026-12-06 |  |  |  |  |  |
| yellow-3 @ 77f43c3 | 2026-12-06 |  |  |  |  |  |
| yellow-2 @ 0104dd9 | 2026-12-06 |  |  |  |  |  |
| yellow-1 @ 760235b | 2026-12-06 |  |  |  |  |  |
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
| 2026-12-06T08:07 | purple-yellow | late-f315 | rules | yellow-4 @ 5ae413a | done | no |  | red 5.9, green 0.3, blue 1.3, purple 2.8, plastic-bar 48.1 | red 16.1, green 105.5, blue 126.5 | 62.9 | 0.0 |
| 2026-12-06T08:07 | purple-yellow | yellow-stream | rules | yellow-4 @ 5ae413a | done | no |  | red 4.7, green 15, blue 5.1, purple 0, plastic-bar 32.1 | red 11.7, green 11.7, blue 11.7, purple 124.3 | 75.8 | 0.0 |
| 2026-12-06T08:02 | purple-yellow | late-f315 | rules | yellow-4 @ a9f9a6d | stopped | no |  | red 23.7, green 15.7, blue 15.4, purple 2.8, plastic-bar 177.6 |  | 0 | 0.0 |
| 2026-12-06T08:01 | purple-yellow | yellow-stream | rules | yellow-4 @ a9f9a6d | stopped | no |  | red 15, green 2.1, blue 29.9, purple 1.8, plastic-bar 100.8 |  | 2.2 | 0.0 |
| 2026-12-06T05:48 | purple-yellow | late-f315 | rules | yellow-3 @ 77f43c3 | done | no |  | red 6.1, green 0, blue 0, purple 2.1, plastic-bar 7.1 | red 16, green 95.8, blue 102.7 | 53.2 | 0.0 |
| 2026-12-06T05:48 | purple-yellow | yellow-stream | rules | yellow-3 @ 77f43c3 | done | no |  | red 5.1, green 14, blue 5.5, purple 0, plastic-bar 37.5 | red 11.7, green 11.7, blue 11.7, purple 133.1 | 83.1 | 0.0 |
| 2026-12-06T03:43 | purple-yellow | late-f315 | rules | yellow-2 @ 0104dd9 | done | no |  | red 5.4, green 0, blue 0, purple 4.7, plastic-bar 10.1 | red 15.1, green 74.9, blue 90.2, purple 74.9 | 84.5 | 0.0 |
| 2026-12-06T03:43 | purple-yellow | yellow-stream | rules | yellow-2 @ 0104dd9 | done | no |  | red 16.6, green 12.2, blue 2, purple 0, plastic-bar 28.7 | red 73.3, green 73.3, blue 74.5, purple 141.4 | 83.3 | 0.0 |
| 2026-12-06T03:30 | purple-yellow | late-f315 | rules | yellow-1 @ 760235b | stopped | no |  | red 22.2, green 15.3, blue 12.6, purple 2, plastic-bar 89.8 |  | 0 | 0.0 |
| 2026-12-06T03:30 | purple-yellow | yellow-stream | rules | yellow-1 @ 760235b | stopped | no |  | red 14.6, green 10.2, blue 23.3, purple 1.8, plastic-bar 80.3 | red 11.4, green 11.4, blue 11.4 | 16.3 | 0.0 |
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
