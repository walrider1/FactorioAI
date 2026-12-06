# Eval scoreboard

Written by `python -m evals board` from evals/results.jsonl. Don't edit it by hand.
Every minute is a game minute from the eval's start. "pass" = passes / evals.

## Profile: rules

| batch (label @ commit) | date | boot | red-to-green | green-to-plastic | blue-chain | full |
|---|---|---|---|---|---|---|
| nf-0606c @ b614a5b | 2026-12-06 |  | 0/1, dead 112.5 | 0/1, dead 210 | 0/2, dead 222.4 |  |
| nf-0606b @ 0f89f38 | 2026-12-06 |  | 0/2 |  |  |  |
| far-4 @ eeb15df | 2026-12-06 |  |  |  |  |  |
| nf-0606 @ 45d3edb | 2026-12-06 |  | 0/2 | 0/2 |  |  |
| yellow-4 @ 5ae413a | 2026-12-06 |  |  |  |  |  |
| yellow-4 @ a9f9a6d | 2026-12-06 |  |  |  |  |  |
| far-4 @ 7a27e55 | 2026-12-06 |  |  |  |  |  |
| solar-4 @ 5d3bdfe | 2026-12-06 |  |  |  |  |  |
| yellow-3 @ 77f43c3 | 2026-12-06 |  |  |  |  |  |
| far-3 @ 9feba55 | 2026-12-06 |  |  |  |  |  |
| solar-3 @ a9a4fa9 | 2026-12-06 |  |  |  |  |  |
| solar-2 @ 89ea2d9 | 2026-12-06 |  |  |  |  |  |
| yellow-2 @ 0104dd9 | 2026-12-06 |  |  |  |  |  |
| yellow-1 @ 760235b | 2026-12-06 |  |  |  |  |  |
| far-2 @ 3a42554 | 2026-12-06 |  |  |  |  |  |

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
| 2026-12-06T08:36 | blue-chain | plastics-3682a2 | rules | nf-0606c @ b614a5b | done | no |  | red 18.3, green 0, plastic-bar 0 | green 222.4 | 51.4 | 0.0 |
| 2026-12-06T08:36 | blue-chain | plastics-d1de4b | rules | nf-0606c @ b614a5b | done | no |  | red 0, green 0 | red 200.7, green 185.7 | 61.2 | 0.0 |
| 2026-12-06T08:36 | green-to-plastic | green-d1de4b | rules | nf-0606c @ b614a5b | done | no |  | red 0, green 0 | red 210, green 201 | 14.9 | 0.0 |
| 2026-12-06T08:35 | red-to-green | red-d1de4b | rules | nf-0606c @ b614a5b | done | no | 36.1 | red 0, green 0 | red 112.5, green 87.2 | 13.2 | 0.0 |
| 2026-12-06T08:34 | red-to-green | red-3682a2 | rules | nf-0606b @ 0f89f38 | stopped | no |  | red 12 |  | 0.0 | 0.0 |
| 2026-12-06T08:34 | red-to-green | red-d1de4b | rules | nf-0606b @ 0f89f38 | stopped | no |  | red 19.7 |  | 0 | 0.0 |
| 2026-12-06T08:29 | blue-holds | blue-f315 | rules | far-4 @ eeb15df | done | yes | 30.5 | red 32.5, green 15.7, blue 14.3, plastic-bar 42.5 |  | 3.6 | 0.0 |
| 2026-12-06T08:29 | blue-holds | late-f828 | rules | far-4 @ eeb15df | done | no | 60.8 | red 13.6, green 10.6, blue 9.1, purple 1.6, plastic-bar 73.2 | purple 24.5 | 18.5 | 0.0 |
| 2026-12-06T08:21 | green-to-plastic | green-3682a2 | rules | nf-0606 @ 45d3edb | stopped | no |  | red 36.1, green 21.5 |  | 0.0 | 0.0 |
| 2026-12-06T08:20 | green-to-plastic | green-d1de4b | rules | nf-0606 @ 45d3edb | stopped | no |  | red 23.3, green 22.9 |  | 0.0 | 0.0 |
| 2026-12-06T08:20 | red-to-green | red-3682a2 | rules | nf-0606 @ 45d3edb | stopped | no |  | red 11 |  | 0.0 | 0.0 |
| 2026-12-06T08:20 | red-to-green | red-d1de4b | rules | nf-0606 @ 45d3edb | stopped | no |  | red 18.2, green 0.5 |  | 0.0 | 0.0 |
| 2026-12-06T08:07 | purple-yellow | late-f315 | rules | yellow-4 @ 5ae413a | done | no |  | red 5.9, green 0.3, blue 1.3, purple 2.8, plastic-bar 48.1 | red 16.1, green 105.5, blue 126.5 | 62.9 | 0.0 |
| 2026-12-06T08:07 | purple-yellow | yellow-stream | rules | yellow-4 @ 5ae413a | done | no |  | red 4.7, green 15, blue 5.1, purple 0, plastic-bar 32.1 | red 11.7, green 11.7, blue 11.7, purple 124.3 | 75.8 | 0.0 |
| 2026-12-06T08:02 | purple-yellow | late-f315 | rules | yellow-4 @ a9f9a6d | stopped | no |  | red 23.7, green 15.7, blue 15.4, purple 2.8, plastic-bar 177.6 |  | 0 | 0.0 |
| 2026-12-06T08:01 | purple-yellow | yellow-stream | rules | yellow-4 @ a9f9a6d | stopped | no |  | red 15, green 2.1, blue 29.9, purple 1.8, plastic-bar 100.8 |  | 2.2 | 0.0 |
| 2026-12-06T06:55 | blue-holds | late-f828 | rules | far-4 @ 7a27e55 | done | no | 48.1 | red 8.5, green 4.8, blue 7.4, purple 1, plastic-bar 70.6 | green 14.6, purple 39.9 | 3.0 | 0.0 |
| 2026-12-06T06:52 | blue-holds | late-f757 | rules | far-4 @ 7a27e55 | done | no |  | red 4.5, green 2.6, blue 2.7, purple 0, plastic-bar 32 |  | 26.7 | 0.0 |
| 2026-12-06T06:38 | blue-holds | blue-f315 | rules | solar-4 @ 5d3bdfe | done | yes | 30.6 | red 18.4, green 15.9, blue 21.3, plastic-bar 72 |  | 25.5 | 0.0 |
| 2026-12-06T06:36 | blue-holds | blue-f828 | rules | solar-4 @ 5d3bdfe | done | yes | 31.2 | red 4.1, green 4.3, blue 4.1, purple 0.3, plastic-bar 22.3 |  | 25.5 | 0.0 |
| 2026-12-06T05:48 | purple-yellow | late-f315 | rules | yellow-3 @ 77f43c3 | done | no |  | red 6.1, green 0, blue 0, purple 2.1, plastic-bar 7.1 | red 16, green 95.8, blue 102.7 | 53.2 | 0.0 |
| 2026-12-06T05:48 | purple-yellow | yellow-stream | rules | yellow-3 @ 77f43c3 | done | no |  | red 5.1, green 14, blue 5.5, purple 0, plastic-bar 37.5 | red 11.7, green 11.7, blue 11.7, purple 133.1 | 83.1 | 0.0 |
| 2026-12-06T05:21 | blue-holds | blue-f315 | rules | far-3 @ 9feba55 | done | yes | 30.5 | red 19.1, green 15.1, blue 10.1, plastic-bar 30.4 |  | 3.1 | 0.0 |
| 2026-12-06T05:20 | blue-holds | blue-f828 | rules | far-3 @ 9feba55 | done | yes | 33.9 | red 11.5, green 10.8, blue 15.7, purple 1.6, plastic-bar 90 |  | 6.0 | 0.0 |
| 2026-12-06T05:05 | blue-holds | late-f757 | rules | solar-4 @ 5d3bdfe | done | no |  | red 3.3, green 5.7, blue 5.7, plastic-bar 17.5 |  | 4.3 | 0.0 |
