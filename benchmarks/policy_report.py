"""python -m benchmarks.policy_report raw-policy-*.jsonl --out docs/evidence/policy.md
Compares endorsement policies OutOf(N of 5). Each raw file is labelled by its run note: --note "policy=N"."""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from .analyze import failpct, fmt, lat, tps


def load(paths):
    runs = []
    for p in paths:
        policy = None
        for ln in open(p):
            if not ln.strip():
                continue
            r = json.loads(ln)
            if r.get("type") == "env":
                m = re.search(r"policy=(\d+)", r.get("note", ""))
                policy = int(m.group(1)) if m else None
            elif r.get("type") == "run" and policy is not None and not r.get("error"):
                runs.append({**r, "policy": policy})
    return runs


def report(runs) -> str:
    g = defaultdict(lambda: defaultdict(list))
    for r in runs:
        w = r["workload"]
        g[(w["n_tx"], w["concurrency"])][r["policy"]].append(r)
    L = ["# Endorsement policy comparison (configuration B, mean ± 95% CI)", "",
         "| transfers | concurrency | policy | runs | throughput tx/s | p50 ms | p95 ms | failed % |", "|---|---|---|---|---|---|---|---|"]
    for k in sorted(g):
        for n in sorted(g[k]):
            rs = g[k][n]
            L.append(f"| {k[0]} | {k[1]} | {n} of 5 | {len(rs)} | {fmt([tps(r) for r in rs])} | {fmt([lat('p50')(r) for r in rs])} | "
                     f"{fmt([lat('p95')(r) for r in rs])} | {fmt([failpct(r) for r in rs], 2)} |")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="benchmarks.policy_report")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    runs = load(a.paths)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(report(runs))
    print(f"{len(runs)} runs -> {a.out}")
    return 0 if runs else 1


if __name__ == "__main__":
    raise SystemExit(main())
