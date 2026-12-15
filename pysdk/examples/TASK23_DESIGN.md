# Task 2.3B — Oracle design and liquidation cascades

This is the starting design for the research project. It is deliberately written as a
sequence of small, falsifiable experiments, not as one big run.

## 1. Question

**Main question.** When the lending market values collateral at the AMM's instantaneous
spot price (`-spot-oracle`), how do AMM depth and exchange depth turn ordinary price impact
into wrongful liquidations and bad debt — and can a TWAP oracle remove the manipulation
without making the protocol unable to liquidate in a real crash?

Three sub-questions:

1. **Depth and cascades.** How do `-pool-weth` (AMM depth) and `-exchange-depth` (how much
   on-chain selling moves the off-chain price) affect the number of liquidations, the number
   of *wrongful* liquidations, and bad debt? The feed oracle is the control.
2. **Attack.** Can an attacker agent profit by selling WETH into the pool to push the spot
   price below a borrower's liquidation price, liquidating the borrower, and buying the WETH
   back? How does profit scale with pool depth, with/without the arbitrageur, and with the
   attacker's capital?
3. **Defense.** Does a TWAP oracle with a 30 s window block the attack? What does it cost in
   a genuine crash (delayed liquidations, more bad debt)?

## 2. Hypotheses

- **H1 (depth):** under the spot oracle, shallower AMMs produce more wrongful liquidations
  and more bad debt. With the feed oracle, noise alone should not produce wrongful
  liquidations. *Prediction: spot-pool20 > spot-pool100 > spot-pool500; feed ≈ 0 wrongful.*
- **H2 (exchange depth):** a finite-depth exchange strengthens the feedback loop: liquidators
  dump seized WETH into the AMM, arbitrageurs buy it and hedge-sell on the exchange, the
  exchange price falls, and the feed oracle follows. Under the spot oracle the direct AMM
  loop already exists, so exchange depth should matter less than under the feed oracle.
- **H3 (attack):** the attack is profitable when the 5% liquidation bonus plus the borrower's
  collateral value exceeds the round-trip AMM fee and price impact. Profit falls as the pool
  deepens; the arbitrageur reduces but need not eliminate it.
- **H4 (defense):** a 30 s TWAP blocks a short manipulation because a one-block price move has
  weight roughly `block_time / window`. The cost is lag: in a fast crash the TWAP may delay
  legitimate liquidations and increase bad debt. A longer window buys more attack resistance
  and more lag; this is the trade-off to measure.

## 3. Mechanism in one page

**Liquidation condition.** The lending contract liquidates when

```
health = collateral * P_oracle * 0.80 / debt < 1
=>      P_oracle < debt / (0.80 * collateral) = P_liq
```

`P_liq` is fixed by the borrower's position. The oracle decides whether the position is
liquidatable *now*.

**AMM spot price.** Selling `Δ` WETH into reserves `(x, y)` gives

```
out = 0.997 * Δ * y / (x + 0.997 * Δ)
P_new = (y - out) / (x + Δ)
```

The same `Δ` moves a shallow pool much more than a deep one. This is why `-pool-weth` is the
main independent variable.

**Attacker profit (gross).** If the attacker repays `R` at manipulated oracle price `P_m`,
the contract seizes `S = min(R * 1.05 / P_m, collateral)`. The attacker's gross gain at the
true price `P_t` is `S * P_t - R`; the net gain subtracts the round-trip cost of selling and
buying back the WETH. The attack is only worth doing if the bonus and the collateral seized
cover the AMM fee and price impact.

**TWAP defense.** The new `contracts/TWAPOracle.sol` stores `(timestamp, spot price)`
observations and returns the time-weighted average over the last `window` seconds. A price
pushed down for one block contributes only `block_time / window` of the average. The same
property means a real crash reaches the lending market with a delay.

## 4. Experiment matrix

All conditions use 4 borrowers, 1 liquidator, and the same seed. Change one variable at a
time. Every run writes `summary.json`, `timeseries.csv`, `chain_events.csv`, and the node
logs to `results/task23/<experiment>/<condition>-s<seed>/`.

| experiment | scenario | oracle | pool WETH | exchange depth | attacker | seeds |
|---|---|---|---|---|---|---|
| `depth` | crash 30%/20 s | feed, spot | 20, 100, 500 | 0 (infinite) | no | 1,2,3 |
| `calm` | no crash, noise 6 | feed, spot | 20, 100, 500 | 0 | no | 1,2,3 |
| `exchange` | crash 30%/20 s | feed, spot | 100 | 0, 300, 1000 | no | 1,2,3 |
| `attack` | calm, no noise | spot | 20, 100, 500 | 0 | yes | 1,2,3 |
| `defense` | calm, no noise | spot, TWAP 30 s | 100 | 0 | yes/no | 1,2,3 |
| `defense-crash` | crash 30%/20 s | feed, spot, TWAP 30 s | 100 | 0 | no | 1,2,3 |
| `twap-window-attack` | calm, no noise | TWAP 10/30/60 s | 100 | 0 | yes | 1,2,3 |
| `twap-window-crash` | crash 30%/20 s | TWAP 10/30/60 s | 100 | 0 | no | 1,2,3 |
| `twap-sustained` | calm, no noise, no arb/liquidator | TWAP 10/30/60 s | 100 | 0 | yes, holds | 1,2,3 |
| `twap-slow-crash` | crash 30%/40 s | feed, spot, TWAP 30 s | 100 | 0 | no | 1,2,3 |

Why both `depth` and `calm`? In a crash, real liquidations swamp the oracle effect. The calm
run isolates the oracle: any liquidation there is caused by AMM price impact, not by the
scripted crash. `wrongfulLiquidations` in `summary.json` is the cleanest single number, but
it is computed at the true price at the liquidation block, so it also works in the crash
scenario.

## 5. Metrics

From `summary.json`:

- `liquidations`, `wrongfulLiquidations`, `liqRepaid`, `liqPenalty`;
- `badDebtMax`, `badDebtEnd`, `insolventEnd`, `debtEnd`;
- `maxOracleLagPct`, `maxImpactPct`, `truthMin`, `fundamentalMin`;
- `reorgs`, `maxReorgDepth`, `consistentReplicas`.

From `runs.csv` / the analysis script:

- attacker `pnl` and `alpha` (valued at the exchange price);
- number of successful attacks and number of resisted attacks (decision log has
  `resisted: true` when the oracle did not follow the spot move).

From `timeseries.csv`:

- `truth`, `pool`, `lend_oracle`: how far the lending oracle is from the real price;
- `bad_debt`, `unhealthy`, `debt`: the cascade over time.

From `chain_events.csv`:

- each `liquidate` row: who liquidated whom, how much was repaid/seized;
- `swap` rows: the attacker's sell/buy and the liquidators' dumping;
- `oracle` / `twap` rows: how often each oracle was updated.

## 6. Code added for this task

| file | purpose |
|---|---|
| `contracts/TWAPOracle.sol` | time-weighted AMM oracle (defense) |
| `client/artifacts/TWAPOracle.*` | compiled artifact, embedded by the Go SDK |
| `agent/market.go` | deploy TWAP, `UseTWAPOracle`, `TWAPWindow` |
| `agent/bots.go` | the reporter also calls `TWAPOracle.update()` |
| `cmd/sim/main.go` | `-twap-oracle`, `-twap-window` flags |
| `cmd/sim/agents.go`, `external.go`, `chainlog.go` | wire the TWAP address/ABI/events into the simulator |
| `pysdk/examples/oracle_attacker.py` | attacker: push spot, liquidate, optionally restore |
| `pysdk/examples/sweep_task23.py` | batch runner for the matrix above |
| `pysdk/examples/analyze_task23.py` | aggregate `summary.json` into `runs.csv` and `summary_table.md` |

The TWAP contract is already compiled into `client/artifacts/`. If you change it, recompile
with a native `solc` (`make contracts`) or with `npx solc@0.8.24` and rename the
`contracts_TWAPOracle_sol_TWAPOracle.*` output to `TWAPOracle.*`.

## 7. How to run

```bash
# Python environment (once)
python3 -m venv .venv
.venv/bin/pip install -r pysdk/requirements.txt

# Smoke test: one seed, short runs
.venv/bin/python3 pysdk/examples/sweep_task23.py --experiment defense --seeds 1 --parallel 2
.venv/bin/python3 pysdk/examples/analyze_task23.py

# Full experiments (run them one at a time; each takes a few minutes)
.venv/bin/python3 pysdk/examples/sweep_task23.py --experiment calm     --seeds 1,2,3 --parallel 3
.venv/bin/python3 pysdk/examples/sweep_task23.py --experiment depth    --seeds 1,2,3 --parallel 3
.venv/bin/python3 pysdk/examples/sweep_task23.py --experiment exchange --seeds 1,2,3 --parallel 3
.venv/bin/python3 pysdk/examples/sweep_task23.py --experiment attack   --seeds 1,2,3 --parallel 3
.venv/bin/python3 pysdk/examples/sweep_task23.py --experiment defense  --seeds 1,2,3 --parallel 3
.venv/bin/python3 pysdk/examples/sweep_task23.py --experiment defense-crash --seeds 1,2,3 --parallel 3
.venv/bin/python3 pysdk/examples/analyze_task23.py
.venv/bin/python3 pysdk/examples/plot_task23.py
```

A single run can also be inspected directly:

```bash
.venv/bin/python3 pysdk/examples/plot_run.py results/task23/defense/spot-attack-s1
```

The attacker can be run by hand with a custom tip, capital, and restore policy:

```bash
go run ./cmd/sim -spot-oracle -no-arb -pool-weth 100 -noise 0 -crash-at 0 -volatility 0 \
  -agent-weth 500 -duration 40s \
  -agent "attacker=.venv/bin/python3 pysdk/examples/oracle_attacker.py --once --restore --delay 2 --tip 20"
```

For the TWAP defense, replace `-spot-oracle` with `-twap-oracle -twap-window 30s`.

## 8. Current results (3 seeds; all matrix experiments)

These are the first real results from the scripts above. They are stored in
`results/task23/summary_table.md`, `results/task23/runs.csv`, and
`results/task23/figures/`.

**Calm market (no crash, noise traders).** The feed oracle produced 0 liquidations at every
depth. The spot oracle produced 1.00 wrongful liquidation on average at pool 20 WETH
(range 0–2), and 0 at pool 100 and 500. So the fragility is real but concentrated in very
shallow pools; ordinary noise flow is not enough to move a 100 WETH pool below a borrower's
liquidation price.

**Crash market (30% fall over 20 s).**

| oracle / pool | liquidations | wrongful | max bad debt (USD) |
|---|---:|---:|---:|
| feed / 20 | 3.00 | 0 | 2,805 [0, 7,492] |
| feed / 100 | 2.67 | 0 | 2,174 [0, 4,799] |
| feed / 500 | 3.00 | 0 | 2,161 [768, 2,924] |
| spot / 20 | 1.00 [0, 2] | 0 | 19,101 [6,446, 32,329] |
| spot / 100 | 2.33 [2, 3] | 0 | 16,831 [4,195, 38,490] |
| spot / 500 | 3.33 [2, 6] | 0 | 3,702 [156, 7,396] |

This is more interesting than the simple "shallow pool = more liquidations" story. In a
crash, the spot oracle at shallow depth produces *fewer* liquidations but *much more* bad
debt: the oracle is so distorted that the liquidator either cannot profitably liquidate or
the position is already deeply underwater. At pool 500 the spot oracle is close to the feed
control. The feed oracle is stable at ~2–3 liquidations and ~2k bad debt. The practical
lesson: **the dangerous case is not only "more liquidations", but "liquidations that happen
too late or not at all".**

**Attacker (calm market, no crash).**

| pool | no arbitrageur | with arbitrageur |
|---:|---:|---:|
| 20 | +7,340 | +7,060 [6,919, 7,340] |
| 100 | +7,275 | +5,170 |
| 500 | +6,951 | −3,578 [−3,579, −3,578] |

Without the arbitrageur, profit falls monotonically with pool depth (the attacker must sell
more WETH for the same price move). With the arbitrageur, the result is non-monotonic: at
pool 20 the arbitrageur is too small to matter; at pool 100 it takes part of the gain; at
pool 500 it makes the attack unprofitable because the attacker must buy back a large amount
of WETH after the arbitrageur has already pushed the price back up. Crucially, the wrongful
liquidation still happens in the pool-500 case: **the attacker loses money, but the borrower
and the protocol are still harmed.** The attacker's profitability and the protocol's safety
are different questions.

**Exchange depth (pool 100, crash scenario).** Remember that `-exchange-depth 0` means an
*infinitely deep* exchange (no propagation), while 300 is a shallow exchange and 1000 is
deeper.

| oracle / exchange depth | liquidations | max bad debt (USD) | max impact % |
|---|---:|---:|---:|
| feed / 0 (infinite) | 3.00 | 3,003 [0, 4,723] | 0 |
| feed / 300 | 1.67 | 5,519 [0, 10,267] | 3.27 |
| feed / 1000 | 2.33 | 1,626 [324, 2,914] | 1.55 |
| spot / 0 (infinite) | 3.00 | 11,543 [0, 18,613] | 0 |
| spot / 300 | 2.67 | 14,097 [4,917, 28,514] | 3.85 |
| spot / 1000 | 2.67 | 8,548 [0, 19,619] | 1.46 |

The finite-depth results are consistent with H2 in the expected direction: the shallower
exchange (300) has more bad debt and a larger trade impact than the deeper one (1000), for
both oracles. But the effect is not monotonic across all three values because 0 is a special
"infinite" case with no propagation at all, and the seed-to-seed variance is large. The
honest conclusion is "suggestive, not conclusive": exchange depth matters, but with 3 seeds
and one crash path we cannot separate it cleanly from noise. More seeds or a smoother crash
would be the next step.

**TWAP defense (pool 100, calm market).** Spot + attacker: +5,871 on average, 1 wrongful
liquidation every seed. TWAP + attacker: −81 (fees only), 0 liquidations. The TWAP control
(no attacker) behaves exactly like the spot control (0 liquidations). The attack's sell
moves the spot to 1739, but the 30 s TWAP stays at 2000, so `liquidate` reverts with
"healthy".

**TWAP in a real crash (pool 100).**

| oracle | liquidations | max bad debt (USD) | liq. penalty (USD) |
|---|---:|---:|---:|
| feed | 2.00 | 3,568 [260, 6,628] | 3,120 |
| spot | 3.00 [2, 5] | 20,235 [10,131, 30,566] | 28,562 |
| TWAP 30 s | 0.00 | 3,124 [0, 6,447] | 0 |

The TWAP removes the spot oracle's bad-debt amplification: its bad debt is in the same range
as the feed oracle, not the 20k range of the spot oracle. The cost is visible too: the TWAP
produces **zero** liquidations in this fast crash, because the oracle is still lagging when
the positions go underwater and the liquidator skips them as unprofitable. The bad debt is
not worse than the feed control here, but the liquidation mechanism is effectively delayed
out of the run.

**TWAP window sweep: short attack vs sustained attack.**

A single-block manipulation is blocked by every window we tested:

| window | liquidations | attacker PnL |
|---:|---:|---:|
| 10 s | 0 | −81 |
| 30 s | 0 | −81 |
| 60 s | 0 | −81 |

But a **sustained** manipulation defeats every window. The attacker sells, keeps the pool
down for roughly the window length, and only then liquidates:

| window | hold time | liquidations | attacker PnL |
|---:|---:|---:|---:|
| 10 s | 15 s | 1.00 | +7,275 |
| 30 s | 40 s | 1.00 | +7,276 |
| 60 s | 75 s | 1.00 | +7,275 |

This is the key limitation of the defense. A TWAP does not make manipulation impossible; it
makes it **slow and expensive**. The attacker has to keep the price down for about a full
window, during which the position is visibly distorted and the attacker carries inventory
risk. A longer window therefore raises the cost of the attack, but it does not eliminate it.

**TWAP in a slower crash.** The fast crash was too quick for the TWAP to catch up. With the
same 30% fall spread over 40 s:

| oracle | liquidations | max bad debt (USD) |
|---|---:|---:|
| feed | 6.33 | 1,332 |
| spot | 6.00 | 35,935 |
| TWAP 30 s | 1.33 | 4,171 |

Now the TWAP catches up partially: it produces some liquidations, and its bad debt is far
below the spot oracle's. It is still worse than the feed oracle because it lags, but the
defense is no longer “zero liquidations”. The cost of the TWAP depends on the crash speed
relative to the window, exactly as the mechanism predicts.

**What is still missing.** The experimental matrix is now run. The remaining work is:
(1) more seeds for the high-variance `exchange` and `depth` cells; (2) writing the report
with the figures in `results/task23/figures/`; (3) optionally measuring how the attacker's
cost grows with the required holding time (fees, inventory risk, probability of being
front-run) to turn “sustained manipulation works” into “sustained manipulation is profitable
only below a certain pool depth / above a certain capital”.

## 9. Report outline

1. **Question and hypotheses** (this document, §1–2).
2. **Mechanism** (this document, §3): the liquidation inequality, the AMM impact formula,
   the attacker's profit condition, and how the TWAP averages.
3. **Design** (§4–5): matrix, controls, seeds, metrics.
4. **Results**: bad debt and wrongful liquidations vs pool depth; exchange-depth effect;
   attacker PnL vs pool depth and arbitrage; spot vs TWAP under attack; spot vs TWAP in a
   crash.
5. **Discussion**: why the spot oracle is fragile, why the arbitrageur only partially
   protects it, the TWAP trade-off (attack resistance vs liquidation lag), threats to
   validity (short runs, one market, fixed borrower LTVs, simulated exchange).
6. **Reproducibility**: the exact commands above, the seed list, and `summary.json` for every
   run.

## 10. Honest limitations to discuss

- The simulation is short and the market is small; 3 seeds give a range, not a precise
  estimate. Report the range, not only the mean.
- `wrongfulLiquidations` uses the true price at the liquidation block; with a fast crash and
  block latency, the classification can be noisy. Cross-check with the attacker's decision
  log and `chain_events.csv`.
- The attacker is a single EOA sending separate sell/liquidate transactions; a real attacker
  could use a contract to make the two atomic. That would make the attack stronger, not
  weaker, so the measured profitability is a lower bound in that dimension.
- The TWAP keeper is the deployer and updates roughly once per block (not exactly once per
  second); a real TWAP would need a robust keeper set and a longer observation history. The
  defense result depends on the update cadence and window.
- The sustained-manipulation experiment runs with `-no-arb -liquidators 0` to isolate the
  oracle. This is the **cheapest possible** version of the attack: with an arbitrageur
  fighting the price move and a competing liquidator, the attacker would need more capital
  and/or a longer hold. The measured +7,275 is therefore an upper bound on attacker profit,
  not a realistic market estimate.
- The TWAP window sweep uses pool 100 only. The window that is “safe” depends on pool depth:
  a deeper pool costs more to hold down, so the same window may be sufficient there.
- In the fast crash, every TWAP window produced zero liquidations and the same bad debt. That
  is because the liquidator skips unprofitable liquidations, not evidence that the window
  does not matter. The slower-crash experiment is the one that separates the windows.
- The exchange is a simple finite-depth model, not a real order book. `-exchange-depth` is a
  controlled proxy for market depth, not a calibration to a real venue.
