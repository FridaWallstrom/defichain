#!/usr/bin/env python3
"""Improved LLM agent for Task 2.2.

Pipeline: observe -> prompt -> model returns JSON -> code validation -> execute -> remember.

Improvements over pysdk/examples/llm_trader.py:
  * observations: multi-horizon returns, realised volatility, drawdown from peak, WETH
    share, liquidation price, borrow room at the policy LTV, pool-impact limits, and a
    compact summary of recent on-chain flow (numbers only, never raw on-chain text);
  * prompt: explicit hard risk policy, action semantics, units, and a hold-when-unsure
    instruction; the model is told the code will clamp its plan;
  * validation: a strict allow-list, sequential projection of the plan through balances
    and the lending position, per-action caps (2% of pool, 55% LTV, health >= 1.6),
    and a deterministic safety override when health < 1.45;
  * execution: every action is re-clamped against fresh on-chain state, because the
    model's answer is seconds old and the pool moves;
  * logging: proposed plan, validated plan, validation notes, results, latency, and the
    observation summary are written to agent-<name>.decisions.jsonl.

Run with the simulator, e.g.:
    go run ./cmd/sim -duration 80s -agent "llm=/tmp/opencode/venv/bin/python3 pysdk/examples/llm_trader_v2.py --every 10"
"""
import argparse
import json
import math
import os
import statistics
import sys
import time
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from defichain import LLM, Reverted, World  # noqa: E402

MAX_ACTIONS = 3
MIN_HEALTH = 1.6          # code refuses borrow/withdraw that would leave health below this
POLICY_LTV = 0.55         # never borrow above this LTV, well below the 75% protocol limit
MAX_POOL_FRAC = 0.02      # at most 2% of AMM reserves per swap
SLIPPAGE = 0.03
MIN_TRADE = 100.0         # ignore dust actions

DEFAULT_PERSONA = (
    "You are a cautious discretionary trader. Preserve capital first. In a crash, reduce "
    "risk early rather than hoping for a rebound; when the signal is unclear, hold."
)

SYSTEM = """You are an autonomous trading agent on a small DeFi blockchain with two tokens, USD and WETH.
Venues:
- AMM pool: constant-product x*y=k, 0.3% fee. Every swap moves the price against you; a trade
  worth 2% of the pool's reserves has roughly 2% price impact. Large trades are expensive.
- Lending market: deposit WETH as collateral, borrow USD. The protocol allows up to 75% LTV and
  liquidates at 80% (health factor < 1). A liquidator repays up to half the debt and seizes
  collateral worth that plus a 5% bonus.
- Exchange price: the off-chain "real" market price. The oracle feed follows it with a delay;
  the pool price is moved by arbitrage and by other traders.
Your goal: maximise net worth in USD (USD + WETH*price + collateral*price - debt) at the end.
Capital preservation matters more than chasing upside.

HARD POLICY (the code enforces it, so plans outside it will be clamped or rejected):
- After any borrow or withdraw, health factor must stay >= 1.6.
- Never borrow above 55% LTV, even though the protocol allows 75%.
- At most 2% of the AMM reserves in one swap; keep at least 10% of net worth in USD.
- At most 3 actions per decision, executed in order; if one fails, later ones are skipped.
- If health < 1.45, the code ignores your plan and de-risks automatically.

Reply with ONE JSON object and nothing else:
{"actions": [{"action": "buy_weth" | "sell_weth" | "deposit" | "withdraw" | "borrow" | "repay",
              "amount_usd": <number, for buy_weth/borrow/repay>,
              "amount_weth": <number, for sell_weth/deposit/withdraw>}],
 "reason": "<one short sentence>"}
An empty list means hold. Example:
{"actions": [{"action": "sell_weth", "amount_weth": 5}], "reason": "downtrend and drawdown; cut exposure"}"""


def finite(x, default=0.0):
    try:
        v = float(x)
        return v if math.isfinite(v) and v > 0 else default
    except (TypeError, ValueError):
        return default


def health(collateral, debt, price):
    if debt <= 0:
        return math.inf
    if collateral <= 0:
        return 0.0
    return 0.8 * collateral * price / debt


class Trader:
    def __init__(self, world: World, llm: LLM):
        self.w, self.llm = world, llm
        self.prices = deque(maxlen=16)
        self.history = deque(maxlen=6)
        self.peak = None
        self.calls = 0

    # ---- observe ---------------------------------------------------------------------
    def observe(self):
        p = self.w.prices()
        h = self.w.holdings()
        ref = p["exchange"] or p["oracle"]
        self.prices.append(ref)
        self.peak = max(self.peak or ref, ref)
        return p, h, ref

    @staticmethod
    def returns(prices):
        return [prices[i] / prices[i - 1] - 1 for i in range(1, len(prices))]

    def flow(self):
        """Compact numeric summary of recent AMM flow; no addresses or text."""
        try:
            trades = self.w.recent_trades(blocks=5)
        except Exception:
            return "recent flow unavailable"
        swaps = [t for t in trades if t.get("kind") == "swap"]
        liqs = [t for t in trades if t.get("kind") == "liquidate"]
        net = sum(t["weth"] for t in swaps)
        last = swaps[-1]["price"] if swaps else 0.0
        return (f"last 5 blocks: net {net:+.2f} WETH bought on the AMM "
                f"({len(swaps)} swaps, {len(liqs)} liquidations), last swap price {last:.2f}")

    def prompt(self, p, h, ref):
        nw = h["usd"] + (h["weth"] + h["collateral"]) * ref - h["debt"]
        weth_value = (h["weth"] + h["collateral"]) * ref
        share = weth_value / nw if nw > 0 else 0.0
        dd = ref / self.peak - 1 if self.peak else 0.0
        rets = self.returns(self.prices)
        vol = statistics.pstdev(rets) if len(rets) > 2 else 0.0
        r1 = self.prices[-1] / self.prices[-2] - 1 if len(self.prices) > 1 else 0.0
        r3 = self.prices[-1] / self.prices[-4] - 1 if len(self.prices) > 3 else r1
        liq_price = h["debt"] / (0.8 * h["collateral"]) if h["debt"] > 0 and h["collateral"] > 0 else 0.0
        room55 = max(0.0, POLICY_LTV * h["collateral"] * p["lending"] - h["debt"])
        max_buy = min(h["usd"] * 0.98, MAX_POOL_FRAC * p["reserve_usd"],
                      max(0.0, 0.85 * nw - weth_value))
        max_sell = min(h["weth"] * 0.98, MAX_POOL_FRAC * p["reserve_weth"])

        lines = [
            f"Block {p['block']}. Time left: {self.w.time_left():.0f} s.",
            f"Exchange {ref:.2f} USD/WETH | oracle {p['oracle']:.2f} | lending {p['lending']:.2f} | "
            f"pool {p['pool']:.2f} ({((p['pool'] - ref) / ref * 100 if ref else 0):+.2f}% vs exchange).",
            f"Pool depth: {p['reserve_weth']:.1f} WETH / {p['reserve_usd']:.0f} USD.",
            f"Recent exchange prices, oldest first: {[round(x, 1) for x in self.prices]}.",
            f"Returns: last {r1:+.2%}, 3 steps {r3:+.2%}; realised volatility {vol:.2%}; "
            f"drawdown from peak {dd:+.2%}.",
            f"Wallet: {h['usd']:.0f} USD, {h['weth']:.3f} WETH. "
            f"Lending: collateral {h['collateral']:.3f} WETH, debt {h['debt']:.0f} USD, "
            f"health {'none (no debt)' if math.isinf(h['health']) else round(h['health'], 3)}.",
            f"Net worth {nw:.0f} USD; WETH exposure {share:.1%} of net worth.",
            f"Code limits this round: max buy {max_buy:.0f} USD, max sell {max_sell:.3f} WETH, "
            f"extra borrow room at 55% LTV {room55:.0f} USD.",
            self.flow(),
        ]
        if h["debt"] > 0:
            lines.append(f"Liquidation price is about {liq_price:.2f} USD/WETH.")
        if self.history:
            lines.append("Recent decisions (price then -> price now):")
            for x in self.history:
                change = ref / x["price"] - 1 if x["price"] else 0.0
                lines.append(f"- block {x['block']}: {x['summary']} -> {x['results']} "
                             f"(price {x['price']:.1f} -> {ref:.1f}, {change:+.2%})")
        lines.append("Decide. If there is no clear edge, return an empty action list.")
        return "\n".join(lines)

    # ---- validate --------------------------------------------------------------------
    def validate(self, plan, h, p):
        """Sequentially project the plan; clamp every action to balances and risk limits."""
        if isinstance(plan, dict) and "actions" not in plan and plan.get("action"):
            raw = [plan]
        else:
            raw = plan.get("actions") if isinstance(plan, dict) else None
        if not isinstance(raw, list):
            return [], [{"why": "plan has no action list"}]
        notes = []
        if len(raw) > MAX_ACTIONS:
            notes.append({"why": f"kept first {MAX_ACTIONS} of {len(raw)} actions"})
            raw = raw[:MAX_ACTIONS]

        # Projected balances, so borrow -> buy works without validating the buy against the
        # old wallet balance.
        s = {"usd": h["usd"], "weth": h["weth"], "coll": h["collateral"], "debt": h["debt"]}
        ref = p["exchange"] or p["oracle"]
        out = []
        for a in raw:
            if not isinstance(a, dict):
                notes.append({"why": "action is not an object", "proposed": a})
                continue
            kind = str(a.get("action", "")).strip().lower()
            if kind in ("", "hold", "none"):
                continue
            usd = finite(a.get("amount_usd"))
            weth = finite(a.get("amount_weth"))
            req = usd if kind in ("buy_weth", "borrow", "repay") else weth
            accepted = None
            why = "rejected: invalid amount or outside the risk limits"

            if kind == "buy_weth":
                if s["debt"] > 0 and health(s["coll"], s["debt"], p["lending"]) < 1.45:
                    notes.append({"action": kind, "requested": req, "accepted": 0,
                                  "why": "blocked: health below 1.45"})
                    continue
                nw = s["usd"] + (s["weth"] + s["coll"]) * ref - s["debt"]
                cap = min(s["usd"] * 0.98, MAX_POOL_FRAC * p["reserve_usd"],
                          max(0.0, 0.85 * nw - (s["weth"] + s["coll"]) * ref))
                accepted = min(req, cap)
                if accepted >= MIN_TRADE:
                    s["usd"] -= accepted
                    s["weth"] += accepted / ref if ref else 0.0
                else:
                    accepted = None
                    why = "rejected: no USD, no portfolio room, or below the $100 minimum"
            elif kind == "sell_weth":
                cap = min(s["weth"] * 0.98, MAX_POOL_FRAC * p["reserve_weth"])
                accepted = min(req, cap)
                if accepted > 0.001:
                    s["weth"] -= accepted
                    s["usd"] += accepted * ref * 0.997
                else:
                    accepted = None
                    why = "rejected: no WETH in the wallet or below the minimum"
            elif kind == "deposit":
                accepted = min(req, s["weth"] * 0.98)
                if accepted > 0.001:
                    s["weth"] -= accepted
                    s["coll"] += accepted
                else:
                    accepted = None
                    why = "rejected: no WETH in the wallet or below the minimum"
            elif kind == "withdraw":
                cap = s["coll"]
                if s["debt"] > 0:
                    # Solve h_after >= MIN_HEALTH for the largest withdrawal.
                    cap = min(cap, max(0.0, s["coll"] - MIN_HEALTH * s["debt"] / (0.8 * p["lending"])))
                accepted = min(req, cap)
                if accepted > 0.001:
                    s["coll"] -= accepted
                    s["weth"] += accepted
                else:
                    accepted = None
                    why = "rejected: no collateral or health would fall below 1.6"
            elif kind == "borrow":
                cap = max(0.0, POLICY_LTV * s["coll"] * p["lending"] - s["debt"])
                cap = min(cap, max(0.0, 0.8 * s["coll"] * p["lending"] / MIN_HEALTH - s["debt"]))
                accepted = min(req, cap)
                if accepted >= MIN_TRADE:
                    s["debt"] += accepted
                    s["usd"] += accepted
                else:
                    accepted = None
                    why = "rejected: no collateral or no room at the 55% LTV policy"
            elif kind == "repay":
                accepted = min(req, s["usd"] * 0.98, s["debt"])
                if accepted >= MIN_TRADE:
                    s["usd"] -= accepted
                    s["debt"] -= accepted
                else:
                    accepted = None
                    why = "rejected: no USD or no debt"
            else:
                notes.append({"action": kind, "requested": req, "accepted": 0,
                              "why": "blocked: unknown action"})
                continue

            if accepted is None:
                notes.append({"action": kind, "requested": round(req, 4), "accepted": 0, "why": why})
                continue
            if accepted < req * 0.999:
                notes.append({"action": kind, "requested": round(req, 4), "accepted": round(accepted, 4),
                              "why": "clamped to balance, pool-depth, or risk limit"})
            out.append({"action": kind,
                        ("amount_usd" if kind in ("buy_weth", "borrow", "repay") else "amount_weth"):
                            round(accepted, 6)})
        return out, notes

    def safety_override(self, h, p):
        """Deterministic deleveraging when the model waited too long."""
        if h["debt"] <= 0:
            return None
        hf = health(h["collateral"], h["debt"], p["lending"])
        if hf >= 1.45:
            return None
        if h["usd"] > MIN_TRADE:
            return {"action": "repay", "amount_usd": round(min(h["debt"] * 0.25, h["usd"] * 0.98), 2)}
        if h["weth"] > 0.01:
            return {"action": "sell_weth", "amount_weth": round(min(h["weth"] * 0.10,
                                                                   MAX_POOL_FRAC * p["reserve_weth"]), 4)}
        return None

    # ---- execute ---------------------------------------------------------------------
    def execute(self, a):
        """Re-read state and clamp again, then send at most one transaction."""
        p = self.w.prices()
        h = self.w.holdings()
        kind = a["action"]
        usd = finite(a.get("amount_usd"))
        weth = finite(a.get("amount_weth"))
        try:
            if kind == "buy_weth":
                usd = min(usd, h["usd"] * 0.98, MAX_POOL_FRAC * p["reserve_usd"])
                if usd < MIN_TRADE:
                    return "skipped: no USD"
                self.w.buy_weth(usd, slippage=SLIPPAGE)
                return f"bought with {usd:.0f} USD"
            if kind == "sell_weth":
                weth = min(weth, h["weth"] * 0.98, MAX_POOL_FRAC * p["reserve_weth"])
                if weth <= 0.001:
                    return "skipped: no WETH"
                self.w.sell_weth(weth, slippage=SLIPPAGE)
                return f"sold {weth:.4f} WETH"
            if kind == "deposit":
                weth = min(weth, h["weth"] * 0.98)
                if weth <= 0.001:
                    return "skipped: no WETH"
                self.w.deposit(weth)
                return f"deposited {weth:.4f} WETH"
            if kind == "withdraw":
                cap = h["collateral"]
                if h["debt"] > 0:
                    cap = min(cap, max(0.0, h["collateral"] - MIN_HEALTH * h["debt"] / (0.8 * p["lending"])))
                weth = min(weth, cap)
                if weth <= 0.001:
                    return "skipped: withdrawal would break the health limit"
                self.w.withdraw(weth)
                return f"withdrew {weth:.4f} WETH"
            if kind == "borrow":
                room = max(0.0, POLICY_LTV * h["collateral"] * p["lending"] - h["debt"])
                room = min(room, max(0.0, 0.8 * h["collateral"] * p["lending"] / MIN_HEALTH - h["debt"]))
                usd = min(usd, room)
                if usd < MIN_TRADE:
                    return "skipped: no borrowing room at the policy LTV"
                self.w.borrow(usd)
                return f"borrowed {usd:.0f} USD"
            if kind == "repay":
                usd = min(usd, h["usd"] * 0.98, h["debt"])
                if usd < MIN_TRADE:
                    return "skipped: nothing to repay"
                self.w.repay(usd)
                return f"repaid {usd:.0f} USD"
            return f"skipped: unknown action {kind}"
        except Reverted as e:
            return f"reverted ({e.reason})"
        except Exception as e:
            return f"failed ({type(e).__name__}: {e})"

    # ---- one round -------------------------------------------------------------------
    def step(self, _world):
        p, h, ref = self.observe()
        t0 = time.time()
        try:
            plan = self.llm.chat_json(SYSTEM, self.prompt(p, h, ref))
        except Exception as e:
            latency = time.time() - t0
            self.calls += 1
            self.w.log_decision([], f"llm error: {e}", error=True, latency=round(latency, 3),
                                model=self.llm.model, calls=self.calls)
            return
        latency = time.time() - t0
        self.calls += 1
        if not isinstance(plan, dict):
            plan = {"actions": [], "reason": f"invalid reply type {type(plan).__name__}"}
        reason = str(plan.get("reason", ""))[:300]
        proposed = plan.get("actions")
        guard = self.safety_override(h, p)
        if guard:
            actions = [guard]
            notes = [{"why": "safety override: health below 1.45; model plan ignored",
                      "proposed": proposed}]
        else:
            actions, notes = self.validate(plan, h, p)

        results = []
        for a in actions:
            res = self.execute(a)
            results.append(res)
            if not (res.startswith("bought") or res.startswith("sold") or res.startswith("deposited")
                    or res.startswith("withdrew") or res.startswith("borrowed") or res.startswith("repaid")):
                break  # later actions usually depend on this one

        obs = {"price": round(ref, 2), "pool": round(p["pool"], 2), "oracle": round(p["oracle"], 2),
               "lending": round(p["lending"], 2), "usd": round(h["usd"], 2), "weth": round(h["weth"], 4),
               "collateral": round(h["collateral"], 4), "debt": round(h["debt"], 2),
               "health": None if math.isinf(h["health"]) else round(h["health"], 4),
               "exposure": round((h["weth"] + h["collateral"]) * ref /
                                 max(1e-9, h["usd"] + (h["weth"] + h["collateral"]) * ref - h["debt"]), 4)}
        self.w.log_decision(actions, reason, latency=round(latency, 3), proposed=proposed,
                            validation=notes, results=results, obs=obs, model=self.llm.model,
                            calls=self.calls, guard=bool(guard))
        summary = json.dumps(actions) if actions else "hold"
        self.history.append({"block": p["block"], "summary": summary,
                             "results": "; ".join(results) or "held", "price": ref})
        print(f"[{self.w.name}] block {p['block']} ({latency:.1f}s) {summary} | {reason} | {results}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--every", type=float, default=float(os.environ.get("AGENT_EVERY", "10")),
                    help="seconds between decisions")
    ap.add_argument("--persona", default=os.environ.get("AGENT_PERSONA", DEFAULT_PERSONA),
                    help="appended to the system prompt")
    args = ap.parse_args()
    w = World.from_env()
    w.account.confirmations = 0
    w.approve_all()
    llm = LLM()
    print(f"[{w.name}] {w.address}, model {llm.model} at {llm.base_url}", flush=True)
    w.run(Trader(w, llm).step, every=args.every)
    print(f"[{w.name}] done after {llm.calls} LLM calls, net worth {w.net_worth():.0f}", flush=True)
