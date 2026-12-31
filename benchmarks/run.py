"""python -m benchmarks.run --plan benchmarks/plans/quick.json --configs A,B,C,D --out benchmarks/results

Order of execution: cell -> concurrency -> repetition -> configuration, so the four configurations alternate and slow drift of the machine
does not favour one of them. One JSON line per run is written and flushed immediately."""
from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from dataclasses import asdict
from pathlib import Path

from .configs import SPECS, Context, build_target
from .loadgen import Workload, run_workload
from .resources import (ResourceSampler, env_info, fabric_storage, list_containers, postgres_size, process_usage, sqlite_size)


def expand(plan, only=None):
    for cell in plan["cells"]:
        if only and cell["workload"] not in only:
            continue
        for conc in cell["concurrency"]:
            for rep in range(cell["reps"]):
                yield cell, conc, rep


def workload_for(cell, conc, rep, plan) -> Workload:
    n = cell["n_tx"]
    warm = 0 if cell["workload"] == "verify" else max(int(n * plan.get("warmup_fraction", 0.05)), plan.get("min_warmup", 0))
    return Workload(cell["workload"], n, conc, cell.get("n_batches", 8), cell.get("hot_fraction", 0.0), cell.get("read_ratio", 0.0), warm,
                    plan.get("seed", 1) * 1000 + rep, cell.get("max_seconds", 0.0))


def storage_probe(spec, ctx):
    if spec.ledger == "fabric":
        return lambda: fabric_storage(list_containers(("peer0.", "orderer.")))
    if ctx.db_url.startswith("sqlite"):
        return lambda: sqlite_size(ctx.db_url)
    return lambda: postgres_size(ctx.engine(ctx.db_url))


def one_run(spec, ctx, w, rep, containers, plan_name):
    rec = {"type": "run", "config": spec.name, "ablation": spec.ablation, "plan": plan_name, "rep": rep, "workload": asdict(w)}
    try:
        target = build_target(spec, ctx, w, uuid.uuid4().hex[:8])
        probe, sampler = storage_probe(spec, ctx), ResourceSampler(containers)
        before, cpu0 = probe(), time.process_time()
        sampler.start()
        result = run_workload(target, w)
        rec["resources"] = sampler.stop()
        after = probe()
        ok = result["transfers_ok"]
        rec["storage"] = {"before": before, "after": after, "delta_bytes": None if None in (before, after) else after - before,
                          "per_tx_bytes": None if None in (before, after) or not ok else (after - before) / ok}
        rec["harness"] = process_usage(cpu0)
        rec["result"] = result
    except Exception as e:  # one broken run must not stop a long benchmark; it is recorded and counted
        rec["error"] = f"{type(e).__name__}: {e}"
    return rec


def line(r):
    if "error" in r:
        return f"{r['config']} {r['workload']['name']} n={r['workload']['n_tx']} c={r['workload']['concurrency']} rep={r['rep']}: ERROR {r['error'][:120]}"
    x, w = r["result"], r["workload"]
    lat = x["latency_ms"].get("p50", x["verify"].get("p50", float("nan")))
    return (f"{r['config']} {w['name']} n={w['n_tx']} c={w['concurrency']} rep={r['rep']}: {x['throughput_tps']:.1f} tx/s, p50 {lat:.1f} ms, "
            f"failed {sum(x['failures'].values())}/{x['transfers']}" + (" TRUNCATED" if x["truncated"] else ""))


def main(argv=None, scorer=None, bridge=None) -> int:
    ap = argparse.ArgumentParser(prog="benchmarks.run")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--configs", default="A,B,C,D")
    ap.add_argument("--out", default="benchmarks/results")
    ap.add_argument("--db-url", default="")
    ap.add_argument("--backend-db-url", default="")
    ap.add_argument("--bridge-url", default="http://127.0.0.1:8088")
    ap.add_argument("--bridge-token-env", default="BRIDGE_TOKEN")
    ap.add_argument("--model-dir", default="ml/reports/models")
    ap.add_argument("--containers", default="peer0.,orderer.,ca_,pharmachain_pg")
    ap.add_argument("--workloads", default="")
    ap.add_argument("--note", default="")
    a = ap.parse_args(argv)
    plan = json.load(open(a.plan))
    configs = [c.strip().upper() for c in a.configs.split(",") if c.strip()]
    bad = [c for c in configs if c not in SPECS]
    if bad:
        print(f"unknown configuration(s): {', '.join(bad)} (use A, B, C, D)")
        return 2
    token = os.environ.get(a.bridge_token_env, "")
    if any(SPECS[c].ledger == "fabric" for c in configs) and bridge is None and not token:
        print(f"configurations B and D need the bridge token in ${a.bridge_token_env}")
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ctx = Context(db_url=a.db_url or f"sqlite:///{out}/bench.db", backend_db_url=a.backend_db_url, bridge_url=a.bridge_url, bridge_token=token,
                  model_dir=a.model_dir, scorer=scorer, bridge=bridge)
    path = out / f"raw-{plan['name']}-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    containers = [c for c in a.containers.split(",") if c]
    only = set(a.workloads.split(",")) if a.workloads else None
    with open(path, "w") as f:
        f.write(json.dumps({"type": "env", "schema": 1, "plan": plan["name"], "configs": configs, "note": a.note, "env": env_info()}) + "\n")
        for cell, conc, rep in expand(plan, only):
            w = workload_for(cell, conc, rep, plan)
            for name in configs:
                rec = one_run(SPECS[name], ctx, w, rep, containers, plan["name"])
                f.write(json.dumps(rec) + "\n")
                f.flush()
                print(line(rec), flush=True)
    print(f"results: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
