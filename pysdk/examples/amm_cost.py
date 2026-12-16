#!/usr/bin/env python3
"""Verify the AMM cost formula on chain (Task 2.1, question 3).

Run it inside a quiet simulation so nobody else touches the pool:

    go run ./cmd/sim -duration 30s -port 33100 \
      -noise 0 -no-arb -borrowers 0 -crash-at 0 -volatility 0 -agent-weth 150 \
      -agent "me=/tmp/opencode/venv/bin/python3 pysdk/examples/amm_cost.py --amount 20"

Use a fresh simulation for the 100 WETH case (the first sale changes the reserves).
The script prints the formula's prediction, an exact integer-level comparison with the
on-chain result (in wei, since the contract computes in 18-decimal integers), and the
split between the 0.3% fee and price impact.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from defichain import World, to_wei  # noqa: E402

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--amount", type=float, default=20.0, help="WETH to sell")
a = ap.parse_args()

w = World.from_env()
w.approve_all()
p = w.prices()
r_weth, r_usd = w.reserves()
x, y = r_weth / 1e18, r_usd / 1e18
amount = a.amount

# Constant-product formula from docs/DEFI.en.md.
dx = amount * 0.997
predicted = y * dx / (x + dx)
gross = amount * y / x                 # value at the pool's starting price
fee = gross * 0.003                    # 0.3% of the nominal trade
impact = gross - fee - predicted       # lab convention: fee first, remainder is impact

print(f"pool before: {x:.6f} WETH / {y:.2f} USD (price {y / x:.2f})")
print(f"selling {amount:g} WETH")
print(f"  formula: dx' = {dx:.6f}, output = {predicted:.9f} USD")
print(f"  value at start price: {gross:.6f} USD")
print(f"  average fill: {predicted / amount:.6f} USD/WETH "
      f"({(1 - predicted / gross) * 100:.4f}% below the start price)")
print(f"  shortfall: {gross - predicted:.6f} USD = fee {fee:.6f} + impact {impact:.6f}")

usd_before_i = w.usd.functions.balanceOf(w.address).call()
usd_before = usd_before_i / 1e18
w.sell_weth(amount, slippage=0.5)      # generous slippage: a 100 WETH sale moves the price a lot
usd_after_i = w.usd.functions.balanceOf(w.address).call()
usd_after = usd_after_i / 1e18
actual = usd_after - usd_before

# Exact check: the contract computes getAmountOut in 18-decimal integers. Comparing the
# balances in wei against the same integer formula is exact; comparing floats is not,
# because a float cannot represent a 10^5-scale USD balance at wei resolution.
amount_i = to_wei(amount)
fee_in = amount_i * 9970
expected_i = fee_in * r_usd // (r_weth * 10000 + fee_in)
diff_i = (usd_after_i - usd_before_i) - expected_i
print(f"  on chain (exact integers): received {usd_after_i - usd_before_i} wei = "
      f"{(usd_after_i - usd_before_i) / 1e18:.9f} USD; formula {expected_i} wei; "
      f"difference {diff_i} wei")
print(f"  float view (display only): received {actual:.9f} USD, "
      f"float formula error {actual - predicted:+.12f} USD (float rounding, not exact)")

r_weth2, r_usd2 = w.reserves()
x2, y2 = r_weth2 / 1e18, r_usd2 / 1e18
print(f"pool after:  {x2:.6f} WETH / {y2:.2f} USD (price {y2 / x2:.2f})")
