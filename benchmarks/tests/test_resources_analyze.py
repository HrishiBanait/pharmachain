import json
import math
import time

import pytest

from benchmarks import analyze
from benchmarks.resources import ResourceSampler, du_bytes, fabric_storage, parse_docker_stats, sqlite_size, to_mib

STATS = "\n".join([
    '{"Name":"peer0.auditor.pharmachain.example","CPUPerc":"1.88%","MemUsage":"69.64MiB / 9.712GiB"}',
    '{"Name":"ca_auditor","CPUPerc":"0.00%","MemUsage":"8.812MiB / 9.712GiB"}',
    '{"Name":"broken","CPUPerc":"--","MemUsage":"-- / --"}', "not json"])


def test_docker_stats_parsing_and_units():
    rows = parse_docker_stats(STATS)
    assert [r["name"] for r in rows] == ["peer0.auditor.pharmachain.example", "ca_auditor"] and rows[0]["cpu"] == 1.88 and rows[0]["mem_mib"] == pytest.approx(69.64)
    assert to_mib("512KiB") == 0.5 and to_mib("1.5GiB") == 1536 and to_mib("2MB") == pytest.approx(1.907, abs=1e-3)
    with pytest.raises(ValueError):
        to_mib("12 parsecs")


def test_sampler_aggregates_only_the_requested_containers():
    s = ResourceSampler(["peer0."], interval=0.01, runner=lambda cmd: STATS)
    s.start()
    time.sleep(0.15)
    out = s.stop()
    assert list(out) == ["peer0.auditor.pharmachain.example"] and out["peer0.auditor.pharmachain.example"]["samples"] >= 1
    assert out["peer0.auditor.pharmachain.example"]["cpu_mean"] == pytest.approx(1.88)
    assert out["peer0.auditor.pharmachain.example"]["mem_max_mib"] == pytest.approx(69.64)
    assert ResourceSampler([]).stop() == {}


def test_storage_helpers(tmp_path):
    assert du_bytes("c", "/p", lambda cmd: "12345\t/p\n") == 12345 and du_bytes("c", "/p", lambda cmd: "") is None
    seen = []
    assert fabric_storage(["peer0.a", "orderer.x"], lambda cmd: (seen.append(cmd[-1]), "100\t.")[1]) == 200
    assert seen == ["/var/hyperledger/production", "/var/hyperledger/production/orderer"]
    assert fabric_storage(["peer0.a"], lambda cmd: "") is None and fabric_storage([], lambda cmd: "1\t.") is None
    f = tmp_path / "x.db"
    f.write_bytes(b"x" * 10)
    (tmp_path / "x.db-wal").write_bytes(b"y" * 5)
    assert sqlite_size(f"sqlite:///{f}") == 15


def rec(cfg, tps, p50, conc=4, n=100, wl="uniform", rep=0, fail=0, res=None, per_tx=None):
    ok = 100 - fail
    return {"type": "run", "config": cfg, "rep": rep, "workload": {"name": wl, "n_tx": n, "concurrency": conc},
            "result": {"throughput_tps": tps, "latency_ms": {"p50": p50, "p95": p50 * 2, "p99": p50 * 3}, "transfers": 100, "transfers_ok": ok, "failures": {},
                       "truncated": False, "verify": {"count": 0}, "verify_tps": 0.0},
            "resources": res or {}, "storage": {"per_tx_bytes": per_tx}}


def test_report_has_the_tables_with_confidence_intervals_and_ratios():
    runs = [rec("A", 10, 100, rep=0), rec("A", 12, 100, rep=1), rec("B", 5, 200, rep=0), rec("B", 5, 220, rep=1, fail=10),
            rec("B", 7, 210, rep=2, res={"peer0.x": {"cpu_mean": 2.0, "mem_max_mib": 60.0}}, per_tx=1000.0)]
    text = analyze.report(runs, 1, {"cpus": 12, "git_commit": "abc1234567890", "git_dirty": False, "docker": "Docker 28"})
    assert "1 run(s) failed to complete" in text and "12 CPUs" in text
    assert "| uniform | 100 | 4 | A | 2 | 11.0 ± 12.7 |" in text      # mean 11, t(1)=12.706 * sd 1.414 / sqrt(2)
    assert "| uniform | 100 | 4 | B | 3 |" in text and "3.33" in text   # 10 failures out of 300 transfers over three runs: mean 3.33 %
    assert "| 2.10 | 0.52 |" in text        # B vs A: latency 210/100 = 2.10? see next test for exact ratios
    assert "| B | peer | 2.0 | 60.0 |" in text and "| B | 1000 ± " not in text and "| B | 1000 |" in text


def test_overhead_ratios_are_ratios_of_means():
    runs = [rec("A", 10, 100), rec("B", 5, 200), rec("C", 8, 150), rec("D", 4, 300)]
    text = analyze.report(runs, 0, None)
    assert "| uniform | 100 | 4 | blockchain vs database, no ML | 2.00 | 0.50 |" in text
    assert "| uniform | 100 | 4 | blockchain vs database, with ML | 2.00 | 0.50 |" in text
    assert "| uniform | 100 | 4 | ML on the database | 1.50 | 0.80 |" in text
    assert "| uniform | 100 | 4 | ML on the blockchain | 1.50 | 0.80 |" in text


def test_load_skips_error_runs_and_counts_them(tmp_path):
    p = tmp_path / "r.jsonl"
    p.write_text("\n".join(json.dumps(x) for x in [{"type": "env", "env": {"cpus": 4}}, rec("A", 10, 100), {"type": "run", "config": "B", "error": "boom"}, rec("A", 11, 90)]) + "\n\n")
    runs, errors, env = analyze.load([p])
    assert len(runs) == 2 and errors == 1 and env == {"cpus": 4}
    assert math.isnan(analyze.mean_of([], analyze.tps)) and analyze.ratio(1.0, 0.0) == "n/a" and analyze.fmt([]) == "n/a"


def test_plots_are_written_for_the_available_data(tmp_path):
    runs = [rec(c, t, p, conc=k, n=n) for c, t, p in (("A", 10, 100), ("B", 5, 200), ("C", 8, 150), ("D", 4, 300)) for k in (1, 4) for n in (100, 500)]
    runs += [dict(rec(c, 1, 1, conc=4, n=50, wl="verify"), result={**rec(c, 1, 1)["result"], "verify": {"count": 5, "p50": 2.0, "p95": 3.0, "p99": 4.0}, "verify_tps": 50.0}) for c in "ABCD"]
    made = analyze.plots(runs, tmp_path)
    assert sorted(made) == ["failure_rate_by_config.png", "latency_p95_vs_load.png", "overhead_ratios.png", "throughput_vs_concurrency.png", "verify_latency.png"]
    assert all((tmp_path / m).stat().st_size > 1000 for m in made)
