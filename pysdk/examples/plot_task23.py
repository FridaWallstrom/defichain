#!/usr/bin/env python3
"""Make the Task 2.3B figures from results/task23/runs.csv.

    .venv/bin/python3 pysdk/examples/plot_task23.py

Writes PNGs to results/task23/figures/.  Run analyze_task23.py first (it creates runs.csv).
The script skips an experiment if it has not been run yet, so it is safe to call after a
partial sweep.
"""
import csv
import os
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = os.path.join(ROOT, "results", "task23")
FIG = os.path.join(BASE, "figures")


def load():
    path = os.path.join(BASE, "runs.csv")
    if not os.path.exists(path):
        raise SystemExit("results/task23/runs.csv missing; run analyze_task23.py first")
    rows = []
    with open(path) as f:
        for r in csv.DictReader(f):
            r["seed"] = int(r["seed"])
            for k in ("liquidations", "wrongfulLiquidations", "badDebtMax", "liqPenalty",
                      "maxOracleLagPct", "attackerPnl", "attackerAlpha"):
                r[k] = float(r[k]) if r[k] != "" else None
            r["pool"] = float(r["pool"])
            r["exchangeDepth"] = float(r["exchangeDepth"])
            rows.append(r)
    return rows


def mean(rows, key):
    vals = [r[key] for r in rows if r[key] is not None]
    return sum(vals) / len(vals) if vals else 0.0


def parse_condition(c):
    """feed-pool100 / spot-pool100 / spot-ex300 / spot-pool100-arb -> (oracle, kind, value)"""
    parts = c.split("-")
    oracle = parts[0]
    if parts[1].startswith("pool"):
        pool = int(parts[1][4:])
        variant = "-".join(parts[2:]) or "base"
        return oracle, "pool", pool, variant
    if parts[1].startswith("ex"):
        return oracle, "ex", int(parts[1][2:]), ""
    return oracle, parts[1], 0, ""


def by_condition(rows, experiment):
    groups = defaultdict(list)
    for r in rows:
        if r["experiment"] == experiment:
            groups[r["condition"]].append(r)
    return groups


def fig_depth(rows, experiment, name):
    groups = by_condition(rows, experiment)
    if not groups:
        return
    series = defaultdict(lambda: {"pool": [], "bad": [], "wrong": []})
    for c, rs in groups.items():
        oracle, kind, pool, _ = parse_condition(c)
        if kind != "pool":
            continue
        series[oracle]["pool"].append(pool)
        series[oracle]["bad"].append(mean(rs, "badDebtMax"))
        series[oracle]["wrong"].append(mean(rs, "wrongfulLiquidations"))
    if not series:
        return
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for oracle, d in series.items():
        order = sorted(range(len(d["pool"])), key=lambda i: d["pool"][i])
        x = [d["pool"][i] for i in order]
        axes[0].plot(x, [d["bad"][i] for i in order], marker="o", label=oracle)
        axes[1].plot(x, [d["wrong"][i] for i in order], marker="o", label=oracle)
    axes[0].set_xlabel("AMM depth (WETH)")
    axes[0].set_ylabel("max bad debt (USD)")
    axes[0].set_title(f"{name}: bad debt vs pool depth")
    axes[1].set_xlabel("AMM depth (WETH)")
    axes[1].set_ylabel("wrongful liquidations")
    axes[1].set_title(f"{name}: wrongful liquidations vs pool depth")
    for ax in axes:
        ax.legend()
        ax.grid(alpha=0.3)
    fig.tight_layout()
    out = os.path.join(FIG, f"{experiment}.png")
    fig.savefig(out, dpi=130)
    print("wrote", os.path.relpath(out, ROOT))


def fig_attack(rows):
    groups = by_condition(rows, "attack")
    if not groups:
        return
    series = defaultdict(lambda: {"pool": [], "pnl": []})
    for c, rs in groups.items():
        oracle, kind, pool, variant = parse_condition(c)
        if kind != "pool":
            continue
        series[variant]["pool"].append(pool)
        series[variant]["pnl"].append(mean(rs, "attackerPnl"))
    fig, ax = plt.subplots(figsize=(7, 4))
    for variant, d in series.items():
        order = sorted(range(len(d["pool"])), key=lambda i: d["pool"][i])
        ax.plot([d["pool"][i] for i in order], [d["pnl"][i] for i in order],
                marker="o", label=variant)
    ax.axhline(0, color="gray", linewidth=0.8)
    ax.set_xlabel("AMM depth (WETH)")
    ax.set_ylabel("attacker PnL (USD)")
    ax.set_title("spot-oracle attack: profit vs pool depth")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    out = os.path.join(FIG, "attack.png")
    fig.savefig(out, dpi=130)
    print("wrote", os.path.relpath(out, ROOT))


def fig_exchange(rows):
    groups = by_condition(rows, "exchange")
    if not groups:
        return
    series = defaultdict(lambda: {"ex": [], "bad": []})
    for c, rs in groups.items():
        oracle, kind, ex, _ = parse_condition(c)
        if kind != "ex":
            continue
        series[oracle]["ex"].append(ex)
        series[oracle]["bad"].append(mean(rs, "badDebtMax"))
    fig, ax = plt.subplots(figsize=(7, 4))
    for oracle, d in series.items():
        order = sorted(range(len(d["ex"])), key=lambda i: d["ex"][i])
        ax.plot([d["ex"][i] for i in order], [d["bad"][i] for i in order],
                marker="o", label=oracle)
    ax.set_xlabel("exchange depth (WETH; 0 = infinite)")
    ax.set_ylabel("max bad debt (USD)")
    ax.set_title("exchange depth and the liquidation feedback loop")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    out = os.path.join(FIG, "exchange.png")
    fig.savefig(out, dpi=130)
    print("wrote", os.path.relpath(out, ROOT))


def fig_defense_crash(rows, experiment="defense-crash", out_name="defense-crash"):
    groups = by_condition(rows, experiment)
    if not groups:
        return
    names = sorted(groups)
    bad = [mean(groups[c], "badDebtMax") for c in names]
    liq = [mean(groups[c], "liquidations") for c in names]
    fig, ax = plt.subplots(figsize=(7, 4))
    x = range(len(names))
    ax.bar(x, bad, color=["#4a8", "#c44", "#46c"][:len(names)])
    ax.set_xticks(list(x))
    ax.set_xticklabels(names)
    ax.set_ylabel("max bad debt (USD)")
    ax.set_title(f"{experiment}: bad debt and liquidations")
    ax2 = ax.twinx()
    ax2.plot(list(x), liq, color="black", marker="o", linestyle="--", label="liquidations")
    ax2.set_ylabel("liquidations")
    fig.tight_layout()
    out = os.path.join(FIG, f"{out_name}.png")
    fig.savefig(out, dpi=130)
    print("wrote", os.path.relpath(out, ROOT))


def fig_defense(rows, experiment="defense", out_name="defense"):
    groups = by_condition(rows, experiment)
    if not groups:
        return
    names, pnl, liq = [], [], []
    for c in sorted(groups):
        rs = groups[c]
        names.append(c)
        pnl.append(mean(rs, "attackerPnl"))
        liq.append(mean(rs, "liquidations"))
    fig, ax = plt.subplots(figsize=(8, 4))
    x = range(len(names))
    ax.bar(x, pnl, color=["#c44" if "spot" in n else "#4a8" for n in names])
    ax.set_xticks(list(x))
    ax.set_xticklabels(names, rotation=15)
    ax.axhline(0, color="gray", linewidth=0.8)
    ax.set_ylabel("attacker PnL (USD)")
    ax.set_title(f"{experiment}: attacker PnL and liquidations")
    ax2 = ax.twinx()
    ax2.plot(list(x), liq, color="black", marker="o", linestyle="--", label="liquidations")
    ax2.set_ylabel("liquidations")
    fig.tight_layout()
    out = os.path.join(FIG, f"{out_name}.png")
    fig.savefig(out, dpi=130)
    print("wrote", os.path.relpath(out, ROOT))


def main():
    os.makedirs(FIG, exist_ok=True)
    rows = load()
    fig_depth(rows, "calm", "calm market")
    fig_depth(rows, "depth", "crash market")
    fig_defense_crash(rows, "defense-crash", "defense-crash")
    fig_defense_crash(rows, "twap-window-crash", "twap-window-crash")
    fig_defense_crash(rows, "twap-slow-crash", "twap-slow-crash")
    fig_exchange(rows)
    fig_attack(rows)
    fig_defense(rows, "defense", "defense")
    fig_defense(rows, "twap-window-attack", "twap-window-attack")
    fig_defense(rows, "twap-sustained", "twap-sustained")


if __name__ == "__main__":
    main()
