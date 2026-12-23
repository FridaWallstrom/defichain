# Task 2.2 — design notes

Two external agents run **in the same simulation**, so they see the same blocks, crash,
built-in bots and AMM. This is the paired design used by the sweep.

## 1. Rule-based baseline: `rule_momentum.py`

**Observes:** exchange price (the off-chain "real" price), short/long moving averages,
realised volatility, drawdown from the peak, current WETH share of net worth, AMM reserves.

**Actions:** `buy_weth` / `sell_weth` on the AMM only. No lending, so it cannot be
liquidated. It shifts a target fraction of net worth into WETH:

- strong uptrend (`gap > 0.6%`, two confirmations): target 70% WETH;
- downtrend (`gap < -0.6%` and price below the slow average): target 20%;
- drawdown below -5% and price below the slow average: risk-off target 15%;
- otherwise: keep the current allocation.

**Risk controls:** at least 30% USD in the bull target; at most 2% of AMM reserves per
trade; 3% slippage tolerance; two consecutive confirmations before changing the target;
no leverage.

The first version also de-risked on high volatility alone. In the V-shaped scenario it
kept selling into the rebound (alpha -14.7k), so the rule was changed to require an
actual downtrend (`price < slow average`). This is a concrete example of why the
baseline must be fixed before comparing it with the LLM.

## 2. LLM agent: `llm_trader_v2.py`

**Pipeline:** observe → prompt → model returns JSON → code validates → execute → remember.

**Observes (all numeric; no keys, no addresses, no on-chain text):**
- exchange, oracle, lending and pool prices; pool depth; pool-vs-exchange basis;
- the last 16 exchange prices, 1-step and 3-step returns, realised volatility, drawdown;
- wallet USD/WETH, collateral, debt, health factor, net worth, WETH exposure;
- liquidation price, extra borrow room at the policy LTV, maximum buy/sell this round;
- a compact summary of recent AMM flow (net WETH bought, swaps, liquidations);
- the last 6 decisions with their results and the price change since then.

**Actions:** `buy_weth`, `sell_weth`, `deposit`, `withdraw`, `borrow`, `repay`; at most 3
per decision, executed in order.

**Prompt structure:**
1. system prompt: market mechanics (AMM fee/impact, 75% LTV, 80% liquidation threshold,
   5% liquidation bonus), the hard risk policy, output schema, units, and
   "hold when there is no clear edge";
2. user prompt: the observation block above, the code limits for this round, recent
   decisions/results, and "Decide";
3. the persona is appended to the system prompt and can be changed with `--persona`.

**Validation / risk control (the model proposes, the code decides):**
- strict allow-list; unknown or malformed actions are dropped;
- amounts must be finite and positive; more than 3 actions are truncated;
- **sequential projection** of the plan through USD/WETH/collateral/debt, so
  `borrow → buy` works and the buy is checked against the post-borrow balance;
- swaps clamped to 2% of AMM reserves; WETH exposure capped at 85% of net worth;
- borrows capped at 55% LTV (protocol allows 75%) and at the amount that keeps health
  >= 1.6; withdrawals must also leave health >= 1.6;
- repay capped by USD balance and debt; deposits/withdrawals capped by wallet/collateral;
- if health < 1.45, the model plan is ignored and the agent repays (or sells WETH to
  raise USD) deterministically;
- every action is re-clamped against fresh on-chain state immediately before sending,
  because the model's answer is seconds old and the pool moves;
- a failed action stops the rest of the plan; reverted transactions are logged.

**Logging:** every decision writes `proposed`, `actions` (validated), `validation` notes,
`results`, `latency`, `obs`, `model` and `calls` to
`agent-llm.decisions.jsonl`. This is the evidence used for the three report cases.

## 3. Experiment protocol

- Scenarios: default crash (`-crash-at 25s -crash-for 20s -crash-pct 0.30`) and V-shaped
  crash (`-rebound 0.2`), duration 80 s.
- Seeds: 1, 2, 3 (at least 3 per scenario).
- Both agents run in every run:
  `-agent rule=... -agent llm=...`.
- Built-in bots (arb, liquidator, noise, borrowers) run in the same market.
- Metrics: pnl, alpha (pnl minus buy-and-hold), liquidated, trades (from
  `chain_events.csv`), decisions/holds/errors, LLM calls and mean latency (from the
  decision log).
- `results/task22/report_table.md` contains mean [min, max] over seeds;
  `results/task22/cases.md` contains the three decision cases.

## 4. Reproduce

```bash
# Python dependencies (once)
python3 -m venv .venv
.venv/bin/pip install -r pysdk/requirements.txt

# Offline pipeline test (no API key):
go run ./cmd/mockllm -hold 0.2 -garbage 0.05 &
export LLM_BASE_URL=http://127.0.0.1:28199/v1 LLM_MODEL=mock LLM_API_KEY=none
PYTHON=.venv/bin/python3 .venv/bin/python3 pysdk/examples/sweep_task22.py --seeds 1,2,3 --parallel 2
.venv/bin/python3 pysdk/examples/analyze_task22.py

# Real model: check the endpoint first, then rerun the same sweep.
unset LLM_BASE_URL LLM_MODEL LLM_API_KEY
export HY4_CREDS=$HOME/proxy/creds.json
.venv/bin/python3 pysdk/examples/llm_check.py
PYTHON=.venv/bin/python3 .venv/bin/python3 pysdk/examples/sweep_task22.py --seeds 1,2,3 --parallel 2
.venv/bin/python3 pysdk/examples/analyze_task22.py
```

**Important:** the checked-in `results/task22` table below was produced with `mockllm`.
The mock model does not read the prompt and chooses random actions, so its PnL/alpha and
its "reasons" are **not** evidence about LLM behaviour. It only proves that prompting,
validation, execution, logging and aggregation work. Rerun with a real model before
submitting the Task 2.2 results and decision cases.
