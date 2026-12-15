#!/usr/bin/env python3
"""Aggregate Task 2.3B runs into a mean [min, max] table.

    .venv/bin/python3 pysdk/examples/analyze_task23.py

Reads results/task23/<experiment>/<condition>-s<seed>/summary.json, writes
results/task23/runs.csv and results/task23/summary_table.md, and prints the table.
"""
import csv
import glob
import json
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = os.path.join(ROOT, "results", "task23")

METRICS = ["liquidations", "wrongfulLiquidations", "badDebtMax", "badDebtEnd",
           "liqRepaid", "liqPenalty", "truthMin", "fundamentalMin",
           "maxOracleLagPct", "maxImpactPct", "reorgs", "maxReorgDepth"]


def load_runs():
    rows = []
    for path in sorted(glob.glob(os.path.join(BASE, "*", "*", "summary.json"))):
        with open(path) as f:
            s = json.load(f)
        rel = os.path.relpath(os.path.dirname(path), BASE)
        experiment, leaf = rel.split(os.sep, 1)
        condition, seed = leaf.rsplit("-s", 1)
        attacker = next((a for a in s.get("agents", []) if a["name"] == "attacker"), None)
        row = {"experiment": experiment, "condition": condition, "seed": int(seed),
               "spot": s["config"].get("spotOracle", False),
               "pool": s["config"].get("poolWETH"), "exchangeDepth": s["config"].get("exchangeDepth"),
               "noArb": s["config"].get("noArb", False)}
        for k in METRICS:
            row[k] = s.get(k, 0)
        row["attackerPnl"] = attacker["pnl"] if attacker else ""
        row["attackerAlpha"] = attacker["alpha"] if attacker else ""
        rows.append(row)
    return rows


def fmt(vals):
    if not vals:
        return "-"
    mean = statistics.mean(vals)
    lo, hi = min(vals), max(vals)
    if abs(mean) >= 100:
        return f"{mean:.0f} [{lo:.0f}, {hi:.0f}]"
    if abs(mean) >= 1:
        return f"{mean:.2f} [{lo:.2f}, {hi:.2f}]"
    return f"{mean:.3f} [{lo:.3f}, {hi:.3f}]"


def write_csv(rows):
    path = os.path.join(BASE, "runs.csv")
    if not rows:
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {os.path.relpath(path, ROOT)}")


def table(rows, experiment, metrics):
    subset = [r for r in rows if r["experiment"] == experiment]
    if not subset:
        return ""
    conditions = sorted({r["condition"] for r in subset})
    lines = [f"## {experiment}", "",
             "| condition | n | " + " | ".join(metrics) + " |",
             "|---|---:|" + "|".join("---:" for _ in metrics) + "|"]
    for c in conditions:
        runs = [r for r in subset if r["condition"] == c]
        cells = [fmt([float(r[m]) for r in runs if r[m] != ""]) for m in metrics]
        lines.append(f"| {c} | {len(runs)} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main():
    rows = load_runs()
    if not rows:
        raise SystemExit(f"no summary.json under {os.path.relpath(BASE, ROOT)}; run sweep_task23.py first")
    write_csv(rows)
    metrics = ["liquidations", "wrongfulLiquidations", "badDebtMax", "badDebtEnd",
               "liqPenalty", "maxOracleLagPct", "maxImpactPct"]
    out = ["# Task 2.3B results", "", "Mean [min, max] over seeds. `n` is the number of runs.", ""]
    for experiment in sorted({r["experiment"] for r in rows}):
        t = table(rows, experiment, metrics)
        if t:
            out.append(t)
    # Attacker table: every experiment that ran an attacker.
    atk = [r for r in rows if r["attackerPnl"] != ""]
    if atk:
        out.append("## attacker PnL (USD, valued at the exchange price)")
        out.append("")
        out.append("| experiment | condition | n | attacker pnl | attacker alpha | liquidations | wrongful |")
        out.append("|---|---|---:|---:|---:|---:|---:|")
        for exp in sorted({r["experiment"] for r in atk}):
            for c in sorted({r["condition"] for r in atk if r["experiment"] == exp}):
                rs = [r for r in atk if r["experiment"] == exp and r["condition"] == c]
                out.append(f"| {exp} | {c} | {len(rs)} | {fmt([float(r['attackerPnl']) for r in rs])} | "
                           f"{fmt([float(r['attackerAlpha']) for r in rs])} | "
                           f"{fmt([float(r['liquidations']) for r in rs])} | "
                           f"{fmt([float(r['wrongfulLiquidations']) for r in rs])} |")
        out.append("")
    text = "\n".join(out)
    path = os.path.join(BASE, "summary_table.md")
    with open(path, "w") as f:
        f.write(text)
    print(text)
    print(f"wrote {os.path.relpath(path, ROOT)}")


if __name__ == "__main__":
    main()
