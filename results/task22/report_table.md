# Task 2.2 results

> **PRELIMINARY / MOCK MODEL.** These runs used `cmd/mockllm`, which does not read the prompt and chooses random actions. Use them to check the pipeline, not to judge LLM behaviour. Rerun with a real model.

Scenarios: default crash and V-shaped crash (`-rebound 0.2`), 80 s, both agents in the same market. Mean [min, max] over seeds.

## Market per seed

| scenario | seed | truth end | truth min | drawdown | liquidations | bad debt max | reorgs |
|---|---|---|---|---|---|---|---|
| default | 1 | 1373 | 1332 | 33.4% | 4 | 6850 | 0 |
| default | 2 | 1491 | 1426 | 28.7% | 4 | 701 | 0 |
| default | 3 | 1346 | 1331 | 33.4% | 5 | 2092 | 0 |
| vshape | 1 | 1765 | 1342 | 32.9% | 3 | 4848 | 0 |
| vshape | 2 | 1917 | 1428 | 28.6% | 3 | 0 | 0 |
| vshape | 3 | 1731 | 1371 | 31.4% | 4 | 2435 | 0 |

## Agents

| scenario | agent | pnl | alpha | alpha % of start | liquidated | trades | decisions | holds | errors | LLM calls | mean latency |
|---|---|---|---|---|---|---|---|---|---|---|---|
| default | rule | -16837 [-20257, -14998] | 12998 [10443, 16120] | 6.50 [5.22, 8.06]% | 0 [0, 0] | 5 [3, 6] | 30 [27, 32] | 25 [21, 27] | 0 [0, 0] | 0 [0, 0] | - |
| default | llm | -29726 [-32841, -24962] | 109 [-152, 480] | 0.05 [-0.08, 0.24]% | 0 [0, 0] | 4 [2, 5] | 7 [6, 8] | 3 [2, 5] | 0 [0, 1] | 7 [7, 8] | 0.31 [0.31, 0.31] s |
| default | arb | -165007 [-186285, -140449] | 14002 [9845, 19959] | 1.17 [0.82, 1.66]% | 0 [0, 0] | 18 [16, 19] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | - |
| default | liquidator | -440 [-3540, 1929] | -440 [-3540, 1929] | -0.07 [-0.59, 0.32]% | 0 [0, 0] | 9 [8, 10] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | - |
| default | noise | -194612 [-220285, -165546] | -15603 [-24155, -9759] | -1.30 [-2.01, -0.81]% | 0 [0, 0] | 24 [23, 25] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | - |
| default | borrowers | -125353 [-134223, -111926] | -6014 [-10158, 842] | -1.50 [-2.54, 0.21]% | 4 [4, 5] | 1 [0, 4] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | - |
| vshape | rule | -8419 [-12558, -5299] | 1369 [-3261, 8158] | 0.68 [-1.63, 4.08]% | 0 [0, 0] | 6 [5, 8] | 23 [20, 28] | 17 [15, 20] | 0 [0, 0] | 0 [0, 0] | - |
| vshape | llm | -9725 [-13710, -4035] | 63 [-254, 338] | 0.03 [-0.13, 0.17]% | 0 [0, 0] | 2 [1, 4] | 6 [5, 7] | 4 [3, 5] | 0 [0, 1] | 7 [6, 7] | 0.31 [0.31, 0.31] s |
| vshape | arb | -27033 [-54726, 13906] | 31693 [26013, 38743] | 2.64 [2.17, 3.23]% | 0 [0, 0] | 17 [15, 18] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | - |
| vshape | liquidator | 1889 [1020, 2460] | 1889 [1020, 2460] | 0.31 [0.17, 0.41]% | 0 [0, 0] | 7 [6, 8] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | - |
| vshape | noise | -63891 [-88477, -31203] | -5165 [-7739, -1392] | -0.43 [-0.64, -0.12]% | 0 [0, 0] | 25 [20, 29] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | - |
| vshape | borrowers | -63087 [-75174, -46092] | -23937 [-29533, -20928] | -5.98 [-7.38, -5.23]% | 3 [3, 4] | 3 [0, 4] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | 0 [0, 0] | - |

Notes: built-in groups are sums over bots of that type; their starting capital is larger than the external agents', so compare alpha in USD and the sign, not raw pnl. `alpha` is pnl minus buy-and-hold pnl for the same starting portfolio.
