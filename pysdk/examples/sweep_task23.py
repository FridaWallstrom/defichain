#!/usr/bin/env python3
"""Task 2.3B experiment runner: spot-oracle depth study, manipulation attack, TWAP defense.

Run from the repository root.  Start with one seed and a short duration, then scale up:

    # depth study: feed (control) vs spot oracle, 3 AMM depths, crash scenario
    .venv/bin/python3 pysdk/examples/sweep_task23.py --experiment depth --seeds 1 --duration 40s --parallel 3

    # calm market: ordinary noise trades, no crash; isolates oracle fragility
    .venv/bin/python3 pysdk/examples/sweep_task23.py --experiment calm --seeds 1,2,3 --parallel 3

    # exchange-depth study at a fixed AMM depth
    .venv/bin/python3 pysdk/examples/sweep_task23.py --experiment exchange --seeds 1,2,3 --parallel 3

    # attacker: no crash, spot oracle, 3 pool depths, with/without arbitrage
    .venv/bin/python3 pysdk/examples/sweep_task23.py --experiment attack --seeds 1,2,3 --parallel 3

    # defense: spot vs TWAP, attack vs control
    .venv/bin/python3 pysdk/examples/sweep_task23.py --experiment defense --seeds 1,2,3 --parallel 3

Results go to results/task23/<experiment>/<condition>-s<seed>/.  After the batch:

    .venv/bin/python3 pysdk/examples/analyze_task23.py
"""
import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "results", "task23")
PY = sys.executable
# Nodes use -port 0: devnet picks free ports below Linux's ephemeral range.  The exchange
# API needs a known port, so give each job a unique one below 32768 (above the range
# devnet's free-port picker uses).  Fixed ports above 32768 can collide with outgoing
# connections, which is what caused occasional "port already in use" failures.
EXCHANGE_BASE = 29000

# Fixed parameters.  Each experiment changes only the variables named in its conditions.
CRASH = ["-borrowers", "4", "-noise", "3", "-liquidators", "1",
         "-crash-at", "20s", "-crash-for", "20s", "-crash-pct", "0.30", "-volatility", "0.004"]
CALM = ["-borrowers", "4", "-noise", "6", "-liquidators", "1",
        "-crash-at", "0", "-volatility", "0.002"]
ATTACK_BASE = ["-borrowers", "4", "-noise", "0", "-liquidators", "1",
               "-crash-at", "0", "-volatility", "0"]
ATTACK_CMD = f"attacker={PY} pysdk/examples/oracle_attacker.py --once --restore --delay 2 --tip 20"


def oracle_args(name):
    return ["-spot-oracle"] if name == "spot" else ([] if name == "feed" else
                                                     ["-twap-oracle", "-twap-window", "30s"])


def build_conditions():
    out = {}

    # 1. AMM depth under the normal crash scenario.  Feed is the control.
    conds = []
    for pool in (20, 100, 500):
        for oracle in ("feed", "spot"):
            conds.append((f"{oracle}-pool{pool}", ["-pool-weth", str(pool)] + oracle_args(oracle)))
    out["depth"] = (CRASH, "60s", conds)

    # 2. Calm market: noise traders move a shallow pool; no scripted crash.
    conds = []
    for pool in (20, 100, 500):
        for oracle in ("feed", "spot"):
            conds.append((f"{oracle}-pool{pool}", ["-pool-weth", str(pool)] + oracle_args(oracle)))
    out["calm"] = (CALM, "45s", conds)

    # 3. Exchange depth at a fixed AMM depth.  A finite exchange lets on-chain selling
    #    propagate into the "real" price and back through the feed oracle.
    conds = []
    for ex in (0, 300, 1000):
        for oracle in ("feed", "spot"):
            conds.append((f"{oracle}-ex{ex}", ["-pool-weth", "100", "-exchange-depth", str(ex)] + oracle_args(oracle)))
    out["exchange"] = (CRASH, "60s", conds)

    # 4. Attacker in a calm market, varying AMM depth and the presence of the arbitrageur.
    conds = []
    for pool in (20, 100, 500):
        for arb in (False, True):
            name = f"spot-pool{pool}-{'arb' if arb else 'noarb'}"
            args = ["-pool-weth", str(pool), "-spot-oracle", "-agent-weth", "500", "-agent", ATTACK_CMD]
            if not arb:
                args.append("-no-arb")
            conds.append((name, args))
    out["attack"] = (ATTACK_BASE, "50s", conds)

    # 5. Defense: spot vs TWAP, each with and without the attacker.  The control runs show
    #    whether the oracle change itself harms ordinary operation.
    conds = []
    for oracle in ("spot", "twap"):
        for attack in (False, True):
            name = f"{oracle}-{'attack' if attack else 'control'}"
            args = ["-pool-weth", "100"] + oracle_args(oracle)
            if attack:
                args += ["-agent-weth", "500", "-agent", ATTACK_CMD]
            conds.append((name, args))
    out["defense"] = (ATTACK_BASE, "50s", conds)

    # 6. Defense cost in a genuine crash: does the TWAP delay legitimate liquidations?
    conds = []
    for oracle in ("feed", "spot", "twap"):
        conds.append((f"{oracle}-pool100", ["-pool-weth", "100"] + oracle_args(oracle)))
    out["defense-crash"] = (CRASH, "60s", conds)

    # 7. TWAP window sweep under attack.  A short window follows the spot move faster, so
    #    the same attack may work; a long window is safer but lags more in a crash.
    conds = []
    for window in (10, 30, 60):
        args = ["-pool-weth", "100", "-twap-oracle", "-twap-window", f"{window}s",
                "-agent-weth", "500", "-agent", ATTACK_CMD]
        conds.append((f"twap{window}-attack", args, "50s"))
    out["twap-window-attack"] = (ATTACK_BASE, "50s", conds)

    # 8. The same window sweep in a real crash (no attacker): how much bad debt does each
    #    window leave while the oracle is catching up?
    conds = []
    for window in (10, 30, 60):
        conds.append((f"twap{window}-crash",
                      ["-pool-weth", "100", "-twap-oracle", "-twap-window", f"{window}s"],
                      "60s"))
    out["twap-window-crash"] = (CRASH, "60s", conds)

    # 9. Sustained manipulation: keep the pool down for most of the window.  No
    #    arbitrageur and no built-in liquidator, so the attacker is the only actor; this
    #    isolates the question "does a TWAP eventually follow a persistent move?"
    conds = []
    for window, hold, duration in ((10, 15, "60s"), (30, 40, "90s"), (60, 75, "130s")):
        args = ["-pool-weth", "100", "-twap-oracle", "-twap-window", f"{window}s",
                "-no-arb", "-liquidators", "0", "-agent-weth", "500",
                "-agent", f"attacker={PY} pysdk/examples/oracle_attacker.py --once --restore "
                          f"--delay 2 --hold {hold} --tip 20"]
        conds.append((f"twap{window}-hold{hold}", args, duration))
    out["twap-sustained"] = (ATTACK_BASE, "60s", conds)

    # 10. Slower crash: does the TWAP catch up if the price falls over 40 s instead of 20 s?
    slow_crash = ["-borrowers", "4", "-noise", "3", "-liquidators", "1",
                  "-crash-at", "20s", "-crash-for", "40s", "-crash-pct", "0.30", "-volatility", "0.004"]
    conds = []
    for oracle in ("feed", "spot", "twap"):
        conds.append((f"{oracle}-slow", ["-pool-weth", "100"] + oracle_args(oracle), "100s"))
    out["twap-slow-crash"] = (slow_crash, "100s", conds)

    # Allow a condition to override the experiment duration: (name, args, duration).
    for exp, (base, default_duration, conds) in list(out.items()):
        out[exp] = (base, default_duration,
                    [(c[0], c[1], c[2] if len(c) > 2 else default_duration) for c in conds])
    return out


def run(experiment, name, args, seed, exchange_port, duration, base):
    out = os.path.join(OUT, experiment, f"{name}-s{seed}")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    cmd = ["go", "run", "./cmd/sim", "-out", out, "-port", "0",
           "-exchange-port", str(exchange_port), "-seed", str(seed),
           "-duration", duration] + base + args
    with open(os.path.join(out, "sim.log"), "w") as log:
        rc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
    if rc != 0:
        return experiment, name, seed, None
    with open(os.path.join(out, "summary.json")) as f:
        return experiment, name, seed, json.load(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--experiment",
                    choices=["depth", "calm", "exchange", "attack", "defense", "defense-crash",
                             "twap-window-attack", "twap-window-crash", "twap-sustained",
                             "twap-slow-crash", "all"],
                    default="depth")
    ap.add_argument("--seeds", default="1,2,3")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--duration", default="", help="override the experiment's default duration")
    a = ap.parse_args()
    seeds = [int(s) for s in a.seeds.split(",") if s.strip()]
    experiments = build_conditions()
    names = list(experiments) if a.experiment == "all" else [a.experiment]

    jobs = []
    idx = 0
    for exp in names:
        base, default_duration, conds = experiments[exp]
        for name, args, cond_duration in conds:
            for seed in seeds:
                jobs.append((exp, name, args, seed, EXCHANGE_BASE + idx,
                             a.duration or cond_duration or default_duration, base))
                idx += 1

    os.makedirs(OUT, exist_ok=True)
    done = 0
    with cf.ThreadPoolExecutor(a.parallel) as ex:
        futs = [ex.submit(run, exp, name, args, seed, port, duration, base)
                for exp, name, args, seed, port, duration, base in jobs]
        for f in cf.as_completed(futs):
            exp, name, seed, s = f.result()
            done += 1
            if s is None:
                print(f"[{done}/{len(jobs)}] {exp} {name} seed {seed}: FAILED "
                      f"(see results/task23/{exp}/{name}-s{seed}/sim.log)", flush=True)
                continue
            atk = next((x for x in s["agents"] if x["name"] == "attacker"), None)
            extra = f", attacker pnl {atk['pnl']:+.0f}" if atk else ""
            print(f"[{done}/{len(jobs)}] {exp} {name} seed {seed}: "
                  f"liq {s['liquidations']} (wrongful {s['wrongfulLiquidations']}), "
                  f"bad debt max {s['badDebtMax']:.0f}{extra}", flush=True)
    print(f"\nresults in {os.path.relpath(OUT, ROOT)}")
    print(f"next: {PY} pysdk/examples/analyze_task23.py")


if __name__ == "__main__":
    main()
