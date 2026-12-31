import math
import threading
import time

import pytest

from benchmarks.loadgen import Workload, classify, make_plan, run_workload
from benchmarks.stats import ci95, mean_sd, percentile
from pharmaback.bridge import BridgeBusy, BridgeUnavailable, LedgerRejection


def test_percentiles_and_summary_statistics():
    assert percentile([1, 2, 3, 4], 50) == 2.5 and percentile([5], 99) == 5 and math.isnan(percentile([], 50))
    assert percentile(range(1, 101), 95) == pytest.approx(95.05)
    m, sd = mean_sd([2, 4, 4, 4, 5, 5, 7, 9])
    assert m == 5 and sd == pytest.approx(2.138, abs=1e-3)
    mean, half = ci95([10, 12, 14])
    assert mean == 12 and half == pytest.approx(4.303 * 2 / math.sqrt(3))
    assert math.isnan(ci95([1])[1])


def test_plan_is_deterministic_and_matches_the_requested_mix():
    w = Workload("skewed", 4000, 4, n_batches=8, hot_fraction=0.8, read_ratio=0.25, warmup=100, seed=7)
    p = make_plan(w)
    assert p == make_plan(w) and len(p) == 4100 and [o.index for o in p] == list(range(4100))
    assert 0.79 < sum(o.batch == 0 for o in p) / len(p) < 0.86          # 0.8 hot + 0.2 / 8 uniform
    assert 0.22 < sum(o.kind == "verify" for o in p) / len(p) < 0.28
    assert make_plan(Workload("uniform", 100, 1, seed=8)) != make_plan(Workload("uniform", 100, 1, seed=9))
    assert {o.kind for o in make_plan(Workload("verify", 50, 1))} == {"verify"}
    u = make_plan(Workload("uniform", 4000, 1, n_batches=4))
    assert all(900 < sum(o.batch == b for o in u) < 1100 for b in range(4))


def test_every_outcome_is_counted_and_warmup_is_executed_but_discarded():
    class T:
        calls = 0

        def transfer(self, op):
            T.calls += 1
            r = op.index % 5

            if r == 1:
                raise LedgerRejection("ERR_X")
            if r == 2:
                raise BridgeBusy("b")
            if r == 3:
                raise BridgeUnavailable("u")
            if r == 4:
                raise RuntimeError("e")
            # r == 0 is successful
    r = run_workload(T(), Workload("uniform", 50, 4, warmup=10))
    assert r["planned"] == 50 and r["completed"] == 50 and r["transfers"] == 50 and r["transfers_ok"] == 10
    assert r["failures"] == {"rejected": 10, "busy": 10, "unavailable": 10, "error": 10} and not r["truncated"]
    assert T.calls == 60 and r["throughput_tps"] > 0 and {"p50", "p95", "p99"} <= set(r["latency_ms"])


def test_requests_really_run_concurrently():
    barrier = threading.Barrier(4, timeout=5)

    class T:
        def transfer(self, op):
            barrier.wait()
    r = run_workload(T(), Workload("uniform", 8, 4))
    assert r["transfers_ok"] == 8           # with fewer than 4 workers the barrier would break and these would count as errors


def test_max_seconds_truncates_the_run():
    class T:
        def transfer(self, op):
            time.sleep(0.05)
    r = run_workload(T(), Workload("uniform", 400, 2, max_seconds=0.3))
    assert r["truncated"] and 0 < r["completed"] < 400


def test_verify_only_workload_reports_read_latency():
    class T:
        def verify(self, op):
            time.sleep(0.01)
    r = run_workload(T(), Workload("verify", 20, 2))
    assert r["transfers"] == 0 and r["verify"]["count"] == 20 and r["verify"]["p50"] >= 9 and r["verify_tps"] > 0


def test_classification():
    assert [classify(e) for e in (LedgerRejection("c"), BridgeBusy("x"), BridgeUnavailable("x"), ValueError())] == ["rejected", "busy", "unavailable", "error"]
