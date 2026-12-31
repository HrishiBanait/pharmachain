"""Workload plans and the closed-loop load generator. The same plan (same seed) is replayed against every configuration."""
from __future__ import annotations

import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from pharmaback.bridge import BridgeBusy, BridgeUnavailable, LedgerRejection
from .stats import percentile


@dataclass(frozen=True)
class Workload:
    name: str                    # uniform | skewed | verify
    n_tx: int                    # measured operations (warm-up operations come on top)
    concurrency: int
    n_batches: int = 8
    hot_fraction: float = 0.0    # share of operations aimed at batch 0 (the contended key); the rest are uniform
    read_ratio: float = 0.0      # share of verify operations mixed into a transfer workload
    warmup: int = 0
    seed: int = 1
    max_seconds: float = 0.0     # 0 = no cap; otherwise the run stops starting new operations after this time


@dataclass(frozen=True)
class Op:
    kind: str                    # transfer | verify
    batch: int
    index: int


@dataclass
class Sample:
    kind: str
    status: str
    ms: float


def make_plan(w: Workload) -> list[Op]:
    rng = random.Random(w.seed)
    ops = []
    for i in range(w.warmup + w.n_tx):
        kind = "verify" if (w.name == "verify" or rng.random() < w.read_ratio) else "transfer"
        batch = 0 if (w.hot_fraction > 0 and rng.random() < w.hot_fraction) else rng.randrange(w.n_batches)
        ops.append(Op(kind, batch, i))
    return ops


def classify(e: Exception) -> str:
    if isinstance(e, LedgerRejection):
        return "rejected"
    if isinstance(e, BridgeBusy):
        return "busy"
    if isinstance(e, BridgeUnavailable):
        return "unavailable"
    return "error"


def _execute(target, ops, concurrency, max_seconds=0.0):
    deadline = time.perf_counter() + max_seconds if max_seconds else None

    def task(op):
        if deadline is not None and time.perf_counter() > deadline:
            return None
        t0 = time.perf_counter()
        try:
            (target.verify if op.kind == "verify" else target.transfer)(op)
            status = "ok"
        except Exception as e:  # every failure is classified and counted, never swallowed
            status = classify(e)
        return Sample(op.kind, status, (time.perf_counter() - t0) * 1000.0)

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futures = [ex.submit(task, o) for o in ops]
        samples = [s for s in (f.result() for f in futures) if s is not None]
    return samples, time.perf_counter() - start


def _lat(xs):
    if not xs:
        return {}
    return {"p50": percentile(xs, 50), "p95": percentile(xs, 95), "p99": percentile(xs, 99), "mean": sum(xs) / len(xs), "max": max(xs)}


def summarize(samples, wall, planned):
    tr = [s for s in samples if s.kind == "transfer"]
    ok = [s for s in tr if s.status == "ok"]
    vr = [s for s in samples if s.kind == "verify"]
    vok = [s for s in vr if s.status == "ok"]
    fails = {}
    for s in tr:
        if s.status != "ok":
            fails[s.status] = fails.get(s.status, 0) + 1
    vl = _lat([s.ms for s in vok])
    return {"planned": planned, "completed": len(samples), "wall_s": wall, "transfers": len(tr), "transfers_ok": len(ok), "failures": fails,
            "throughput_tps": len(ok) / wall if wall > 0 else 0.0, "latency_ms": _lat([s.ms for s in ok]),
            "verify": {"count": len(vok), **{k: vl[k] for k in ("p50", "p95", "p99") if k in vl}},
            "verify_failures": len(vr) - len(vok), "verify_tps": len(vok) / wall if wall > 0 else 0.0, "truncated": len(samples) < planned}


def run_workload(target, w: Workload) -> dict:
    plan = make_plan(w)
    warm, measured = plan[:w.warmup], plan[w.warmup:]
    if warm:
        _execute(target, warm, w.concurrency)          # discarded: connection pools, caches, JIT-like effects
    samples, wall = _execute(target, measured, w.concurrency, w.max_seconds)
    return summarize(samples, wall, len(measured))
