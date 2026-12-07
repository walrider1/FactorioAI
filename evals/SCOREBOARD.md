# Eval scoreboard

Written by `python -m evals board` from evals/results.jsonl. Don't edit it by hand.
Every minute is a game minute from the eval's start. "pass" = passes / evals.

## Profile: rules

| batch (label @ commit) | date | boot | red-to-green | green-to-plastic | blue-chain | full |
|---|---|---|---|---|---|---|
| railpeek @ 49e4cf5 | 2026-12-07 |  |  |  | 0/1 |  |
| crude-floor @ 7df8f37 | 2026-12-07 |  |  |  |  |  |
| purge-ug @ 5d0c2a3 | 2026-12-07 |  |  |  | 0/2 |  |
| base-copper @ 5d0c2a3+ | 2026-12-07 |  |  |  | 0/1 |  |
| main-coal @ 5d0c2a3+ | 2026-12-07 |  |  |  |  |  |
| elec-1 @ de06dac | 2026-12-06 |  |  |  |  |  |
| nf-late @ d231603 | 2026-12-06 |  |  |  |  |  |
| nf-0606c @ b614a5b | 2026-12-06 |  | 0/1, dead 112.5 | 0/1, dead 210 | 0/2, dead 222.4 |  |
| nf-0606b @ 0f89f38 | 2026-12-06 |  | 0/2 |  |  |  |
| far-4 @ eeb15df | 2026-12-06 |  |  |  |  |  |
| nf-0606 @ 45d3edb | 2026-12-06 |  | 0/2 | 0/2 |  |  |
| yellow-4 @ 5ae413a | 2026-12-06 |  |  |  |  |  |
| yellow-4 @ a9f9a6d | 2026-12-06 |  |  |  |  |  |
| far-4 @ 7a27e55 | 2026-12-06 |  |  |  |  |  |
| solar-4 @ 5d3bdfe | 2026-12-06 |  |  |  |  |  |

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
| 2026-12-07T20:46 | blue-chain | rail-1209 | rules | railpeek @ 49e4cf5 | done | no |  | red 0, green 0, blue 0, purple 0, plastic-bar 68 |  | 0 | 0.0 |
| 2026-12-07T19:48 | purple-yellow | yellow-1134 | rules | crude-floor @ 7df8f37 | stopped | no |  | red 8.5, green 8.5, blue 8.6, purple 8.7, plastic-bar 73.5 | red 11.6, green 11.6, blue 11.6, purple 11.6 | 12.2 | 0.0 |
| 2026-12-07T19:48 | purple-yellow | yellow-1134 | rules | crude-floor @ 7df8f37 | stopped | no |  | red 8.5, green 8.5, blue 8.6, purple 8.7, plastic-bar 73.5 | red 11.6, green 11.6, blue 11.6, purple 11.6 | 12.3 | 0.0 |
| 2026-12-07T18:32 | blue-chain | copper-stream | rules | purge-ug @ 5d0c2a3 | done | no | 38.0 | red 30.7, green 13.4, blue 3.1, purple 8.6, plastic-bar 57.2 |  | 33.7 | 0.0 |
| 2026-12-07T18:32 | blue-chain | copper-stream | rules | purge-ug @ 5d0c2a3 | done | no | 38.0 | red 30.5, green 13.3, blue 3.1, purple 8.6, plastic-bar 57.6 |  | 33.7 | 0.0 |
| 2026-12-07T18:32 | blue-chain | copper-stream | rules | base-copper @ 5d0c2a3+ | done | no | 30.0 | red 31.5, green 31.4, blue 6.8, purple 0, plastic-bar 39.9 |  | 22.6 | 0.0 |
| 2026-12-07T16:28 | blue-holds | yellow-stream | rules | main-coal @ 5d0c2a3+ | done | no | 30.0 | red 32, green 32, blue 9.7, purple 0, plastic-bar 28.9 | red 47.8, green 49, blue 49, purple 112.2 | 69.8 | 0.0 |
| 2026-12-07T16:28 | blue-holds | yellow-stream | rules | main-coal @ 5d0c2a3+ | done | no | 30.2 | red 32.5, green 32.3, blue 7.4, purple 0, plastic-bar 44.3 | red 24.5, green 24.5, blue 24.5, purple 113.2 | 76.4 | 0.0 |
| 2026-12-06T11:23 | blue-holds | blue-f315 | rules | elec-1 @ de06dac | done | yes | 30.9 | red 27.1, green 14.6, blue 16.5, plastic-bar 48.4 |  | 7.6 | 0.0 |
| 2026-12-06T11:22 | blue-holds | blue-f828 | rules | elec-1 @ de06dac | done | yes | 30.2 | red 10.4, green 9.7, blue 13.8, purple 1.7, plastic-bar 86.1 |  | 8.9 | 0.0 |
| 2026-12-06T11:22 | blue-holds | late-f757 | rules | elec-1 @ de06dac | done | no |  | red 4.3, green 2.3, blue 2.3, purple 0, plastic-bar 27.7 | purple 64.1 | 27.1 | 0.0 |
| 2026-12-06T11:22 | blue-holds | late-f828 | rules | elec-1 @ de06dac | done | no | 33.2 | red 4.1, green 3.5, blue 15.3, purple 2.5, plastic-bar 93.7 | purple 27.2 | 29.8 | 0.0 |
| 2026-12-06T11:18 | blue-holds | blue-f315 | rules | nf-late @ d231603 | done | yes | 30.5 | red 28.2, green 14.1, blue 12.2, plastic-bar 36.7 |  | 4.6 | 0.0 |
| 2026-12-06T11:18 | blue-holds | blue-f828 | rules | nf-late @ d231603 | done | yes | 30.3 | red 12, green 11.1, blue 15.5, purple 1.9, plastic-bar 94.9 |  | 7.3 | 0.0 |
| 2026-12-06T11:17 | blue-holds | late-f757 | rules | nf-late @ d231603 | done | no |  | red 4.4, green 2.4, blue 2.4, purple 0, plastic-bar 28.2 | purple 64.3 | 27.1 | 0.0 |
| 2026-12-06T11:17 | blue-holds | late-f828 | rules | nf-late @ d231603 | done | no | 40.9 | red 6, green 4.4, blue 18.1, purple 4.4, plastic-bar 95 | purple 35.8 | 10.0 | 0.0 |
| 2026-12-06T08:36 | blue-chain | plastics-3682a2 | rules | nf-0606c @ b614a5b | done | no |  | red 18.3, green 0, plastic-bar 0 | green 222.4 | 51.4 | 0.0 |
| 2026-12-06T08:36 | blue-chain | plastics-d1de4b | rules | nf-0606c @ b614a5b | done | no |  | red 0, green 0 | red 200.7, green 185.7 | 61.2 | 0.0 |
| 2026-12-06T08:36 | green-to-plastic | green-d1de4b | rules | nf-0606c @ b614a5b | done | no |  | red 0, green 0 | red 210, green 201 | 14.9 | 0.0 |
| 2026-12-06T08:35 | red-to-green | red-d1de4b | rules | nf-0606c @ b614a5b | done | no | 36.1 | red 0, green 0 | red 112.5, green 87.2 | 13.2 | 0.0 |
| 2026-12-06T08:34 | red-to-green | red-3682a2 | rules | nf-0606b @ 0f89f38 | stopped | no |  | red 12 |  | 0.0 | 0.0 |
| 2026-12-06T08:34 | red-to-green | red-d1de4b | rules | nf-0606b @ 0f89f38 | stopped | no |  | red 19.7 |  | 0 | 0.0 |
| 2026-12-06T08:29 | blue-holds | blue-f315 | rules | far-4 @ eeb15df | done | yes | 30.5 | red 32.5, green 15.7, blue 14.3, plastic-bar 42.5 |  | 3.6 | 0.0 |
| 2026-12-06T08:29 | blue-holds | late-f828 | rules | far-4 @ eeb15df | done | no | 60.8 | red 13.6, green 10.6, blue 9.1, purple 1.6, plastic-bar 73.2 | purple 24.5 | 18.5 | 0.0 |
| 2026-12-06T08:21 | green-to-plastic | green-3682a2 | rules | nf-0606 @ 45d3edb | stopped | no |  | red 36.1, green 21.5 |  | 0.0 | 0.0 |
