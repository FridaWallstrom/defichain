# LLM decision cases

Models in these logs: mock.
**These are mock-model decisions, not real LLM decisions.** They validate the prompt/validation/execution plumbing; rerun the sweep with a real model for the qualitative cases required by the report.

## default: a decision that went well (direction matched the next move)

- run: `results/task22/default-s3` (seed 3), block 17, t=14.78 s, model `mock`
- observation: price 1989.12, pool 2044.69, oracle 1989.81, USD 100000.0, WETH 50.0, collateral 0.0, debt 0.0, health None, exposure 0.4986
- model proposed: `[{"action": "sell_weth", "amount_weth": 2.128}]`
- code validated: `[{"action": "sell_weth", "amount_weth": 2.128}]`
- results: `["sold 2.1280 WETH"]`
- model reason: mock decision #85
- next observed price: 1943.75; price move: -2.28% (score +0.0228)

## default: a decision that went badly (direction was wrong)

- run: `results/task22/default-s3` (seed 3), block 23, t=26.57 s, model `mock`
- observation: price 1943.75, pool 1959.43, oracle 1963.22, USD 104319.53, WETH 47.872, collateral 0.0, debt 0.0, health None, exposure 0.4715
- model proposed: `[{"action": "buy_weth", "amount_usd": 4802}]`
- code validated: `[{"action": "buy_weth", "amount_usd": 4802.0}]`
- results: `["bought with 4802 USD"]`
- model reason: mock decision #86
- next observed price: 1713.80; price move: -11.83% (score -0.1183)

## default: the validation layer blocked or modified the plan

- run: `results/task22/default-s1` (seed 1), block 23, t=21.34 s, model `mock`
- observation: price 1998.75, pool 2006.36, oracle 2011.97, USD 100000.0, WETH 50.0, collateral 0.0, debt 0.0, health None, exposure 0.4998
- model proposed: `[{"action": "borrow", "amount_usd": 1682}]`
- code validated: `[]`
- validation notes: `[{"action": "borrow", "requested": 1682.0, "accepted": 0, "why": "rejected: no collateral or no room at the 55% LTV policy"}]`
- results: `[]`
- model reason: mock decision #60

## vshape: a decision that went well (direction matched the next move)

- run: `results/task22/vshape-s2` (seed 2), block 24, t=27.02 s, model `mock`
- observation: price 2015.69, pool 2060.46, oracle 2022.43, USD 100000.0, WETH 50.0, collateral 0.0, debt 0.0, health None, exposure 0.502
- model proposed: `[{"action": "sell_weth", "amount_weth": 1.701}]`
- code validated: `[{"action": "sell_weth", "amount_weth": 1.701}]`
- results: `["sold 1.7010 WETH"]`
- model reason: mock decision #75
- next observed price: 1735.49; price move: -13.90% (score +0.1390)

## vshape: a decision that went badly (direction was wrong)

- run: `results/task22/vshape-s3` (seed 3), block 23, t=26.94 s, model `mock`
- observation: price 1955.12, pool 2002.91, oracle 1971.25, USD 95148.0, WETH 52.3703, collateral 0.0, debt 0.0, health None, exposure 0.5183
- model proposed: `[{"action": "buy_weth", "amount_usd": 2330}]`
- code validated: `[{"action": "buy_weth", "amount_usd": 2330.0}]`
- results: `["bought with 2330 USD"]`
- model reason: mock decision #89
- next observed price: 1778.45; price move: -9.04% (score -0.0904)

## vshape: the validation layer blocked or modified the plan

- run: `results/task22/vshape-s1` (seed 1), block 20, t=24.82 s, model `mock`
- observation: price 1991.65, pool 2025.71, oracle 1983.67, USD 100000.0, WETH 50.0, collateral 0.0, debt 0.0, health None, exposure 0.499
- model proposed: `[{"action": "withdraw", "amount_weth": 0.702}]`
- code validated: `[]`
- validation notes: `[{"action": "withdraw", "requested": 0.702, "accepted": 0, "why": "rejected: no collateral or health would fall below 1.6"}]`
- results: `[]`
- model reason: mock decision #58
