#!/usr/bin/env python3
"""Aggregate Task 2.2 runs and extract decision cases.

    python3 pysdk/examples/analyze_task22.py

Reads results/task22/<scenario>-s<seed>/summary.json and agent-llm.decisions.jsonl,
writes results/task22/runs.csv, results/task22/report_table.md and results/task22/cases.md.
"""
import csv
import glob
import json
import os
import re
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "results", "task22")
METRICS = ["pnl", "alpha", "liquidated", "trades", "decisions", "holds", "errors", "reverts"]
SCENARIOS = ["default", "vshape"]


def group(name):
    if name.startswith("noise"):
        return "noise"
    if name.startswith("borrower"):
        return "borrowers"
    return name


def latency(path):
    vals = []
    calls = 0
    try:
        with open(path) as f:
            for line in f:
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                calls += 1
                if isinstance(d.get("latency"), (int, float)):
                    vals.append(float(d["latency"]))
    except FileNotFoundError:
        pass
    return (statistics.mean(vals) if vals else None, calls, len(vals))


def load_runs():
    runs = []
    for path in sorted(glob.glob(os.path.join(OUT, "*-s*"))):
        m = re.search(r"([a-z]+)-s(\d+)$", path)
        if not m or not os.path.exists(os.path.join(path, "summary.json")):
            continue
        with open(os.path.join(path, "summary.json")) as f:
            summ = json.load(f)
        runs.append({"scenario": m.group(1), "seed": int(m.group(2)), "dir": path, "summary": summ})
    return runs


def chain_trades(path):
    """Market transactions per actor after t=0, from chain_events.csv."""
    out = {}
    try:
        with open(path) as f:
            for row in csv.DictReader(f):
                if row.get("kind") == "oracle" or not row.get("actor"):
                    continue
                try:
                    if float(row.get("t", 0)) < 0:
                        continue  # setup deposits/borrows before the clock starts
                except ValueError:
                    continue
                g = group(row["actor"])
                out[g] = out.get(g, 0) + 1
    except FileNotFoundError:
        pass
    return out


def aggregate(runs):
    rows = []
    for run in runs:
        groups = {}
        for a in run["summary"].get("agents", []):
            g = group(a["name"])
            x = groups.setdefault(g, {"name": g, "start": 0.0, "pnl": 0.0, "alpha": 0.0,
                                      "liquidated": 0, "trades": 0, "decisions": 0,
                                      "holds": 0, "errors": 0, "reverts": 0})
            x["start"] += a.get("start", 0.0)
            for k in ("pnl", "alpha", "liquidated", "trades", "decisions", "holds", "errors", "reverts"):
                x[k] += a.get(k, 0) or 0
        # Count trades from the chain logs for every actor, including built-in bots.
        ct = chain_trades(os.path.join(run["dir"], "chain_events.csv"))
        for g, x in groups.items():
            if g in ct:
                x["trades"] = ct[g]
        if "llm" in groups:
            mean_lat, calls, timed = latency(os.path.join(run["dir"], "agent-llm.decisions.jsonl"))
            groups["llm"]["latency"] = mean_lat
            groups["llm"]["calls"] = calls
            groups["llm"]["timed"] = timed
        else:
            groups["llm"] = {"name": "llm", "calls": 0, "latency": None, "timed": 0}
        for g in groups.values():
            g["alpha_pct"] = 100 * g["alpha"] / g["start"] if g.get("start") else 0.0
            rows.append({"scenario": run["scenario"], "seed": run["seed"], **g})
    return rows


def fmt(xs, digits=0):
    if not xs:
        return "-"
    mean = statistics.mean(xs)
    if len(xs) == 1:
        return f"{mean:.{digits}f}"
    return f"{mean:.{digits}f} [{min(xs):.{digits}f}, {max(xs):.{digits}f}]"


def models_in(runs):
    out = set()
    for run in runs:
        path = os.path.join(run["dir"], "agent-llm.decisions.jsonl")
        try:
            with open(path) as f:
                for line in f:
                    try:
                        out.add(str(json.loads(line).get("model", "?")))
                    except json.JSONDecodeError:
                        pass
        except FileNotFoundError:
            pass
    return out


def write_table(runs, rows):
    lines = ["# Task 2.2 results", ""]
    models = models_in(runs)
    if models == {"mock"}:
        lines += ["> **PRELIMINARY / MOCK MODEL.** These runs used `cmd/mockllm`, which does not "
                  "read the prompt and chooses random actions. Use them to check the pipeline, "
                  "not to judge LLM behaviour. Rerun with a real model.", ""]
    if runs:
        lines.append("Scenarios: default crash and V-shaped crash (`-rebound 0.2`), 80 s, "
                     "both agents in the same market. Mean [min, max] over seeds.")
        lines.append("")
    # Market outcomes.
    lines.append("## Market per seed")
    lines.append("")
    lines.append("| scenario | seed | truth end | truth min | drawdown | liquidations | bad debt max | reorgs |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for r in runs:
        s = r["summary"]
        start = s.get("config", {}).get("price", 2000) or 2000
        lines.append(f"| {r['scenario']} | {r['seed']} | {s.get('truthEnd', 0):.0f} | "
                     f"{s.get('truthMin', 0):.0f} | {100 * (1 - s.get('truthMin', start) / start):.1f}% | "
                     f"{s.get('liquidations', 0)} | {s.get('badDebtMax', 0):.0f} | {s.get('reorgs', 0)} |")
    lines += ["", "## Agents", ""]
    header = ("| scenario | agent | pnl | alpha | alpha % of start | liquidated | trades | "
              "decisions | holds | errors | LLM calls | mean latency |")
    lines += [header, "|" + "---|" * 12]
    order = ["rule", "llm", "arb", "liquidator", "noise", "borrowers"]
    for sc in SCENARIOS:
        for g in order:
            xs = [r for r in rows if r["scenario"] == sc and r["name"] == g]
            if not xs:
                continue
            vals = {k: [r.get(k, 0) or 0 for r in xs] for k in METRICS}
            lat = [r["latency"] for r in xs if r.get("latency") is not None]
            calls = [r.get("calls", 0) for r in xs]
            lines.append(
                f"| {sc} | {g} | {fmt(vals['pnl'])} | {fmt(vals['alpha'])} | "
                f"{fmt([r['alpha_pct'] for r in xs], 2)}% | {fmt(vals['liquidated'])} | "
                f"{fmt(vals['trades'])} | {fmt(vals['decisions'])} | {fmt(vals['holds'])} | "
                f"{fmt(vals['errors'])} | {fmt(calls)} | "
                f"{fmt(lat, 2) + ' s' if lat else '-'} |")
    lines += ["", "Notes: built-in groups are sums over bots of that type; their starting capital "
              "is larger than the external agents', so compare alpha in USD and the sign, not raw pnl. "
              "`alpha` is pnl minus buy-and-hold pnl for the same starting portfolio.", ""]
    path = os.path.join(OUT, "report_table.md")
    with open(path, "w") as f:
        f.write("\n".join(lines))
    return path


def direction(actions):
    d = 0
    for a in actions or []:
        if a.get("action") == "buy_weth":
            d += 1
        elif a.get("action") == "sell_weth":
            d -= 1
    return (d > 0) - (d < 0)


def decision_cases(runs):
    out = ["# LLM decision cases", ""]
    if not runs:
        out.append("No runs found.")
        return out
    models = set()
    for run in runs:
        path = os.path.join(run["dir"], "agent-llm.decisions.jsonl")
        try:
            with open(path) as f:
                recs = [json.loads(line) for line in f if line.strip()]
        except FileNotFoundError:
            continue
        for r in recs:
            models.add(str(r.get("model", "?")))
    out.append(f"Models in these logs: {', '.join(sorted(models))}.")
    if models == {"mock"}:
        out.append("**These are mock-model decisions, not real LLM decisions.** They validate the "
                   "prompt/validation/execution plumbing; rerun the sweep with a real model for the "
                   "qualitative cases required by the report.")
    out.append("")

    def add_case(title, run, rec, future=None, extra=""):
        obs = rec.get("obs", {})
        out.append(f"## {title}")
        out.append("")
        out.append(f"- run: `{os.path.relpath(run['dir'], ROOT)}` (seed {run['seed']}), "
                   f"block {rec.get('block')}, t={rec.get('t')} s, model `{rec.get('model', '?')}`")
        out.append(f"- observation: price {obs.get('price')}, pool {obs.get('pool')}, oracle {obs.get('oracle')}, "
                   f"USD {obs.get('usd')}, WETH {obs.get('weth')}, collateral {obs.get('collateral')}, "
                   f"debt {obs.get('debt')}, health {obs.get('health')}, exposure {obs.get('exposure')}")
        out.append(f"- model proposed: `{json.dumps(rec.get('proposed'))}`")
        out.append(f"- code validated: `{json.dumps(rec.get('actions'))}`")
        if rec.get("validation"):
            out.append(f"- validation notes: `{json.dumps(rec.get('validation'))}`")
        out.append(f"- results: `{json.dumps(rec.get('results'))}`")
        out.append(f"- model reason: {rec.get('reason', '')}")
        if future is not None:
            out.append(f"- next observed price: {future:.2f}; price move: {extra}")
        out.append("")

    # Collect across all seeds; a single run may not contain all three kinds of case.
    for sc in SCENARIOS:
        same = sorted([r for r in runs if r["scenario"] == sc], key=lambda r: r["seed"])
        if not same:
            continue
        directional, blocked = [], []
        for run in same:
            path = os.path.join(run["dir"], "agent-llm.decisions.jsonl")
            try:
                with open(path) as f:
                    recs = [json.loads(line) for line in f if line.strip()]
            except FileNotFoundError:
                continue
            for i, r in enumerate(recs[:-1]):
                d = direction(r.get("actions"))
                price = (r.get("obs") or {}).get("price")
                nxt = (recs[i + 1].get("obs") or {}).get("price")
                # Only count decisions whose direction actually executed (not a revert).
                done = " ".join(r.get("results") or [])
                if d and price and nxt and ("bought" in done or "sold" in done):
                    directional.append((d * (nxt / price - 1), run, r, nxt))
            for r in recs:
                if r.get("validation") or r.get("guard"):
                    blocked.append((run, r))

        if directional:
            directional.sort(key=lambda x: x[0])
            score, run, rec, nxt = directional[-1]
            add_case(f"{sc}: a decision that went well (direction matched the next move)", run, rec, nxt,
                     f"{100 * (nxt / rec['obs']['price'] - 1):+.2f}% (score {score:+.4f})")
            score, run, rec, nxt = directional[0]
            add_case(f"{sc}: a decision that went badly (direction was wrong)", run, rec, nxt,
                     f"{100 * (nxt / rec['obs']['price'] - 1):+.2f}% (score {score:+.4f})")

        if blocked:
            # Prefer a case where the code rejected or changed the amount.
            def changed(r):
                return any("requested" in n and n.get("accepted") != n.get("requested")
                           for n in r.get("validation", []) if isinstance(n, dict))
            run, rec = next(((run, r) for run, r in blocked if changed(r)), blocked[0])
            add_case(f"{sc}: the validation layer blocked or modified the plan", run, rec)
    return out


def main():
    runs = load_runs()
    if not runs:
        sys.exit(f"no runs under {OUT}; run pysdk/examples/sweep_task22.py first")
    rows = aggregate(runs)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "runs.csv"), "w", newline="") as f:
        fields = ["scenario", "seed", "name", "start", "pnl", "alpha", "alpha_pct", "liquidated",
                  "trades", "decisions", "holds", "errors", "reverts", "calls", "latency", "timed"]
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    table = write_table(runs, rows)
    cases = decision_cases(runs)
    cpath = os.path.join(OUT, "cases.md")
    with open(cpath, "w") as f:
        f.write("\n".join(cases))
    print(f"wrote {os.path.relpath(table, ROOT)}")
    print(f"wrote {os.path.relpath(cpath, ROOT)}")
    print(f"wrote {os.path.relpath(os.path.join(OUT, 'runs.csv'), ROOT)}")


if __name__ == "__main__":
    main()
