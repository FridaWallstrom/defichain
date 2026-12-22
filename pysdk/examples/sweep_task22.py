#!/usr/bin/env python3
"""Run Task 2.2 experiments: default crash vs V-shaped crash, >=3 seeds.

    python3 pysdk/examples/sweep_task22.py                 # 3 seeds, 2 scenarios, 2 runs in parallel
    python3 pysdk/examples/sweep_task22.py --seeds 1,2,3,4 --parallel 3

Both agents run in the SAME simulation, so they see the same market, blocks and built-in
bots. Results go to results/task22/<scenario>-s<seed>/; after the batch, run
pysdk/examples/analyze_task22.py to build the table and the decision cases.

Default: direct Hy4. Set HY4_CREDS to a CodeBuddy credential file. For the offline
pipeline test:
    go run ./cmd/mockllm -hold 0.2 -garbage 0.05 &
    export LLM_BASE_URL=http://127.0.0.1:28199/v1 LLM_MODEL=mock LLM_API_KEY=none
"""
import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "results", "task22")
PY = os.environ.get("PYTHON", sys.executable)
BASE_PORT = 30000

# Default crash (25 s, 20 s, -30%) or the same with a recovery of 20% of the start price.
SCENARIOS = {
    "default": [],
    "vshape": ["-rebound", "0.2"],
}
COMMON = ["-duration", "80s", "-crash-at", "25s", "-crash-for", "20s", "-crash-pct", "0.30",
          "-volatility", "0.004", "-borrowers", "4", "-noise", "3", "-liquidators", "1"]


def run(scenario, seed, port):
    out = os.path.join(OUT, f"{scenario}-s{seed}")
    shutil.rmtree(out, ignore_errors=True)  # the agent's decision log is append-only
    os.makedirs(out, exist_ok=True)
    cmd = ["go", "run", "./cmd/sim", "-out", out, "-port", str(port), "-seed", str(seed)]
    cmd += COMMON + SCENARIOS[scenario]
    cmd += ["-agent", f"rule={PY} pysdk/examples/rule_momentum.py",
            "-agent", f"llm={PY} pysdk/examples/llm_trader_v2.py --every 10"]
    with open(os.path.join(out, "sim.log"), "w") as log:
        rc = subprocess.run(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
    if rc != 0:
        return scenario, seed, None
    with open(os.path.join(out, "summary.json")) as f:
        return scenario, seed, json.load(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", default="1,2,3", help="comma-separated random seeds")
    ap.add_argument("--parallel", type=int, default=2, help="simulations at once")
    ap.add_argument("--scenarios", default="default,vshape", help="comma-separated scenario names")
    a = ap.parse_args()
    seeds = [int(s) for s in a.seeds.split(",") if s.strip()]
    scenarios = [s for s in a.scenarios.split(",") if s.strip()]
    for s in scenarios:
        if s not in SCENARIOS:
            sys.exit(f"unknown scenario {s!r}; choose from {list(SCENARIOS)}")
    if not os.getenv("LLM_BASE_URL") and os.getenv("LLM_MODEL") != "mock":
        # Check credentials before replacing any previous experiment output.
        subprocess.run([PY, "-B", "-c", "from defichain import LLM; print('model:', LLM().model)"],
                       cwd=os.path.join(ROOT, "pysdk"), check=True)

    jobs = []
    for i, (sd, sc) in enumerate((sd, sc) for sd in seeds for sc in scenarios):
        jobs.append((sc, sd, BASE_PORT + 200 * i))
    os.makedirs(OUT, exist_ok=True)
    done = 0
    with cf.ThreadPoolExecutor(a.parallel) as ex:
        futs = [ex.submit(run, sc, sd, port) for sc, sd, port in jobs]
        for f in cf.as_completed(futs):
            sc, sd, summ = f.result()
            done += 1
            if summ is None:
                print(f"[{done}/{len(jobs)}] {sc} seed {sd}: FAILED (see results/task22/{sc}-s{sd}/sim.log)")
                continue
            by = {x["name"]: x for x in summ["agents"]}
            r, l = by.get("rule", {}), by.get("llm", {})
            print(f"[{done}/{len(jobs)}] {sc} seed {sd}: truth {summ['truthEnd']:.0f}, "
                  f"rule alpha {r.get('alpha', 0):+.0f}, llm alpha {l.get('alpha', 0):+.0f}, "
                  f"llm trades {l.get('trades', 0)}, liq {l.get('liquidated', 0)}", flush=True)
    print(f"\nresults in {os.path.relpath(OUT, ROOT)}")
    print(f"next: {sys.executable} pysdk/examples/analyze_task22.py")


if __name__ == "__main__":
    main()
