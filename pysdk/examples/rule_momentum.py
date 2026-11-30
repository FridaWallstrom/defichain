#!/usr/bin/env python3
"""Rule-based baseline for Task 2.2: trend following with risk controls.

    /tmp/opencode/venv/bin/python3 pysdk/examples/rule_momentum.py

It observes the off-chain exchange price (the "real" price), keeps a short and a long
moving average, and shifts a target fraction of its net worth into WETH:

  * strong uptrend (and price above the slow average) -> target 70% WETH
  * downtrend, or drawdown with price below slow      -> target 15-20% WETH
  * otherwise                                          -> keep the current allocation

Risk controls: no lending (so it cannot be liquidated), at least 30% USD in the bull
target, at most 2% of the AMM's reserves per trade, 3% slippage tolerance, and two
consecutive confirmations before changing the target.
"""
import argparse
import math
import os
import statistics
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from defichain import Reverted, World  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--every", type=float, default=2.0, help="seconds between decisions")
ap.add_argument("--fast", type=int, default=3, help="fast moving-average window")
ap.add_argument("--slow", type=int, default=6, help="slow moving-average window")
ap.add_argument("--threshold", type=float, default=0.006, help="trend threshold (0.6%%)")
ap.add_argument("--max-weth-share", type=float, default=0.70)
ap.add_argument("--min-weth-share", type=float, default=0.15)
ap.add_argument("--max-pool-frac", type=float, default=0.02, help="max fraction of AMM reserves per trade")
ap.add_argument("--slippage", type=float, default=0.03)
ARGS = ap.parse_args()


class TrendAgent:
    def __init__(self, world: World):
        self.w = world
        self.prices = deque(maxlen=max(ARGS.slow, 12))
        self.peak = None
        self.bull = self.bear = 0
        self.history = deque(maxlen=6)

    def observe(self):
        p = self.w.prices()
        h = self.w.holdings()
        ref = p["exchange"] or p["oracle"]
        self.prices.append(ref)
        self.peak = max(self.peak or ref, ref)
        return p, h, ref

    def signal(self, ref):
        if len(self.prices) < ARGS.slow:
            return None
        fast = sum(list(self.prices)[-ARGS.fast:]) / ARGS.fast
        slow = sum(self.prices) / len(self.prices)
        rets = [self.prices[i] / self.prices[i - 1] - 1 for i in range(1, len(self.prices))]
        vol = statistics.pstdev(rets) if len(rets) > 2 else 0.0
        drawdown = ref / self.peak - 1
        return fast / slow - 1, vol, drawdown, fast, slow

    def step(self, _world):
        p, h, ref = self.observe()
        sig = self.signal(ref)
        if sig is None:
            self.w.log_decision([], f"warming up ({len(self.prices)}/{ARGS.slow})", price=round(ref, 2))
            return
        gap, vol, drawdown, fast, slow = sig
        nw = h["usd"] + (h["weth"] + h["collateral"]) * ref - h["debt"]
        weth_value = (h["weth"] + h["collateral"]) * ref
        share = weth_value / nw if nw > 0 else 0.0

        # Two confirmations avoid acting on a single noisy tick.
        if gap > ARGS.threshold:
            self.bull, self.bear = self.bull + 1, 0
        elif gap < -ARGS.threshold:
            self.bear, self.bull = self.bear + 1, 0
        else:
            self.bull = self.bear = 0

        # Only de-risk in an actual downtrend. High volatility alone must not keep us
        # selling into a V-shaped rebound, which is the mistake this baseline made first.
        risk_off = drawdown < -0.05 and ref < slow
        if risk_off:
            target = ARGS.min_weth_share
        elif self.bull >= 2 and ref > slow:
            target = ARGS.max_weth_share
        elif self.bear >= 2 and ref < slow:
            target = 0.20
        else:
            target = share

        reason = (f"gap {gap:+.4f}, vol {vol:.4f}, drawdown {drawdown:+.3f}, "
                  f"WETH share {share:.2f} -> target {target:.2f}")
        actions, results = [], []
        if target - share > 0.08:
            # Buy WETH with USD: bounded by cash, portfolio cap and pool depth.
            usd = min((target - share) * nw, h["usd"] * 0.95,
                      ARGS.max_pool_frac * p["reserve_usd"],
                      max(0.0, 0.85 * nw - weth_value))
            if usd > 1000:
                try:
                    self.w.buy_weth(usd, slippage=ARGS.slippage)
                    actions.append({"action": "buy_weth", "amount_usd": round(usd, 2)})
                    results.append("buy ok")
                except Reverted as e:
                    results.append(f"buy reverted ({e.reason})")
        elif share - target > 0.08:
            # Sell WETH for USD: bounded by the wallet and pool depth; never touch collateral.
            weth = min((share - target) * nw / ref, h["weth"] * 0.95,
                       ARGS.max_pool_frac * p["reserve_weth"])
            if weth > 0.01:
                try:
                    self.w.sell_weth(weth, slippage=ARGS.slippage)
                    actions.append({"action": "sell_weth", "amount_weth": round(weth, 4)})
                    results.append("sell ok")
                except Reverted as e:
                    results.append(f"sell reverted ({e.reason})")
        else:
            results.append("held: allocation close enough")

        self.w.log_decision(actions, reason, results=results, price=round(ref, 2),
                            pool=round(p["pool"], 2), gap=round(gap, 5),
                            vol=round(vol, 5), drawdown=round(drawdown, 4),
                            share=round(share, 4), target=round(target, 4),
                            usd=round(h["usd"], 2), weth=round(h["weth"], 4))
        self.history.append(f"block {p['block']}: {actions or 'hold'} -> {'; '.join(results)}")
        print(f"[{self.w.name}] block {p['block']} price {ref:.1f} {reason} | {results}", flush=True)


if __name__ == "__main__":
    w = World.from_env()
    w.account.confirmations = 0
    w.approve_all()
    print(f"[{w.name}] {w.address} starting with {w.holdings()}", flush=True)
    w.run(TrendAgent(w).step, every=ARGS.every)
    print(f"[{w.name}] done, net worth {w.net_worth():.0f}", flush=True)
