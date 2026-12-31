import json

from benchmarks import analyze, run
from benchmarks.tests.test_configs import StubScorer

PLAN = {"name": "t", "warmup_fraction": 0.1, "seed": 3, "cells": [
    {"workload": "uniform", "n_tx": 20, "concurrency": [1, 2], "reps": 2, "n_batches": 2},
    {"workload": "verify", "n_tx": 10, "concurrency": [2], "reps": 1, "n_batches": 2}]}


def smoke(tmp_path, configs="A,C"):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(PLAN))
    rc = run.main(["--plan", str(plan), "--configs", configs, "--out", str(tmp_path / "out"), "--containers", ""], scorer=StubScorer())
    files = list((tmp_path / "out").glob("raw-t-*.jsonl"))
    assert rc == 0 and len(files) == 1
    return files[0], [json.loads(l) for l in files[0].read_text().splitlines()]


def test_smoke_run_writes_records_and_alternates_configurations(tmp_path):
    _, recs = smoke(tmp_path)
    assert recs[0]["type"] == "env" and recs[0]["configs"] == ["A", "C"] and "python" in recs[0]["env"]
    runs = recs[1:]
    assert len(runs) == 10 and not any("error" in r for r in runs)
    assert [r["config"] for r in runs[:4]] == ["A", "C", "A", "C"]
    assert runs[0]["workload"] == runs[1]["workload"]                                   # both configurations replayed the same workload
    x = runs[0]["result"]
    assert x["transfers_ok"] == 20 and x["failures"] == {} and runs[0]["storage"]["delta_bytes"] is not None and runs[0]["harness"]["cpu_s"] >= 0
    v = [r for r in runs if r["workload"]["name"] == "verify"]
    assert len(v) == 2 and all(r["result"]["verify"]["count"] == 10 and r["result"]["warmup" if False else "transfers"] == 0 for r in v)


def test_analysis_of_the_smoke_output(tmp_path):
    raw, _ = smoke(tmp_path)
    rep = tmp_path / "rep"
    assert analyze.main([str(raw), "--out", str(rep)]) == 0
    text = (rep / "report.md").read_text()
    assert "| uniform | 20 | 1 | A | 2 |" in text and "| uniform | 20 | 2 | C | 2 |" in text and "ML on the database" in text and "## Verification" in text
    assert sorted(p.name for p in rep.glob("*.png")) == ["failure_rate_by_config.png", "latency_p95_vs_load.png", "overhead_ratios.png",
                                                         "throughput_vs_concurrency.png", "verify_latency.png"]


def test_fabric_configurations_without_a_token_are_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("BRIDGE_TOKEN", raising=False)
    plan = tmp_path / "p.json"
    plan.write_text(json.dumps(PLAN))
    assert run.main(["--plan", str(plan), "--configs", "B", "--out", str(tmp_path / "o")]) == 2
    assert "bridge token" in capsys.readouterr().out
    assert run.main(["--plan", str(plan), "--configs", "Z", "--out", str(tmp_path / "o")]) == 2
