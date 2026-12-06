# Eval scoreboard

Written by `python -m evals board` from evals/results.jsonl. Don't edit it by hand.
Every minute is a game minute from the eval's start. "pass" = passes / evals.

## Profile: rules

| batch (label @ commit) | date | boot | red-to-green | green-to-plastic | blue-chain | full |
|---|---|---|---|---|---|---|
| far-4 @ 7a27e55 | 2026-12-06 |  |  |  |  |  |
| far-3 @ 9feba55 | 2026-12-06 |  |  |  |  |  |
| far-2 @ 3a42554 | 2026-12-06 |  |  |  |  |  |
| far-1 @ 3484882 | 2026-12-06 |  |  |  |  |  |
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
| 2026-12-06T06:55 | blue-holds | late-f828 | rules | far-4 @ 7a27e55 | done | no | 48.1 | red 8.5, green 4.8, blue 7.4, purple 1, plastic-bar 70.6 | green 14.6, purple 39.9 | 3.0 | 0.0 |
| 2026-12-06T06:52 | blue-holds | late-f757 | rules | far-4 @ 7a27e55 | done | no |  | red 4.5, green 2.6, blue 2.7, purple 0, plastic-bar 32 |  | 26.7 | 0.0 |
| 2026-12-06T05:21 | blue-holds | blue-f315 | rules | far-3 @ 9feba55 | done | yes | 30.5 | red 19.1, green 15.1, blue 10.1, plastic-bar 30.4 |  | 3.1 | 0.0 |
| 2026-12-06T05:20 | blue-holds | blue-f828 | rules | far-3 @ 9feba55 | done | yes | 33.9 | red 11.5, green 10.8, blue 15.7, purple 1.6, plastic-bar 90 |  | 6.0 | 0.0 |
| 2026-12-06T03:47 | blue-holds | late-f757 | rules | far-3 @ 9feba55 | done | no |  | red 4.2, green 1.5, blue 1.6, purple 0.1, plastic-bar 19.6 | purple 28.3 | 6.8 | 0.0 |
| 2026-12-06T03:47 | blue-holds | late-f828 | rules | far-3 @ 9feba55 | done | no | 44.1 | red 12.6, green 9.8, blue 23.6, purple 4, plastic-bar 110.3 | purple 16.7 | 14.3 | 0.0 |
| 2026-12-06T03:22 | blue-holds | late-f757 | rules | far-2 @ 3a42554 | stopped | no |  | red 5.2, green 1.9, blue 1.5, plastic-bar 14.9 |  | 0 | 0.0 |
| 2026-12-06T03:22 | blue-holds | late-f828 | rules | far-2 @ 3a42554 | stopped | no | 36.4 | red 5.2, green 5.1, blue 5.3, plastic-bar 24 |  | 0.4 | 0.0 |
| 2026-12-06T03:09 | blue-holds | late-f757 | rules | far-1 @ 3484882 | stopped | no |  | red 3.7, green 3, blue 0.9, plastic-bar 11.5 |  | 0 | 0.0 |
| 2026-12-06T03:09 | blue-holds | late-f828 | rules | far-1 @ 3484882 | stopped | no |  | red 4.4, green 4.5, blue 4.6, plastic-bar 20.7 |  | 0.4 | 0.0 |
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
