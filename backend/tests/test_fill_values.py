import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmarks import analyze, policy_report  # noqa: E402


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "backend" / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


fv, se, rm = load_script("fill_values"), load_script("security_evidence"), load_script("render_manuscript")


def run(cfg, tps, p50, per_tx=None, conc=16, n=1000, rep=0, policy=None):
    r = {"type": "run", "config": cfg, "rep": rep, "workload": {"name": "uniform", "n_tx": n, "concurrency": conc},
         "result": {"throughput_tps": tps, "latency_ms": {"p50": p50, "p95": p50 * 2, "p99": p50 * 3}, "transfers": 100, "transfers_ok": 100, "failures": {},
                    "truncated": False, "verify": {"count": 0}, "verify_tps": 0.0}, "resources": {}, "storage": {"per_tx_bytes": per_tx}}
    return {**r, "policy": policy} if policy else r


BENCH = [run(c, tps, p50, per, rep=rep) for rep in (0, 1)
         for c, tps, p50, per in (("A", 100, 100, 400), ("B", 40, 250, 5200), ("C", 80, 130, None), ("D", 30, 320, None))]
BENCH_TEXT = analyze.report(BENCH, 0, {"cpus": 12, "git_commit": "abc", "git_dirty": False, "docker": "Docker 28"})


def sec_text(tmp_path, fail=()):
    cases = [{"id": f"S{i}", "title": f"case {i}", "expected": "x", "ok": f"S{i}" not in fail, "notes": "n", "steps": [], "snaps": {}} for i in range(1, 10)]
    cases.append({"id": "AUDIT", "title": "audit", "expected": "x", "ok": True, "notes": "n", "steps": [], "snaps": {}})
    p = tmp_path / "sec.md"
    se.write_report(p, cases, "000000", {"version": "m"})
    return p.read_text()


TAMPER = ("peer0.manufacturer: exporting 57 blocks\nPASS: /tmp/x/manufacturer: 57 blocks, hash chain intact\nPASS: /tmp/x/auditor: 55 blocks, hash chain intact\n"
          "PASS: the copies hold identical blocks at every common height\nTAMPER EVIDENCE OK. Log: /x\n")
POLICY_TEXT = policy_report.report([run("B", 50, 100, conc=16, n=500, policy=2), run("B", 20, 250, conc=16, n=500, policy=5), run("B", 30, 150, conc=4, n=500, policy=2)])


def test_benchmark_values_come_from_the_real_report_format():
    v = fv.bench_values(BENCH_TEXT, 1000, 16)["bench"]
    assert v == {"latency_ratio_b_a": "2.50", "throughput_ratio_b_a": "0.40", "ml_overhead_ms": "30.0", "storage_per_tx_a": "400", "storage_per_tx_b": "5200"}


def test_a_missing_benchmark_cell_is_an_error_that_lists_what_exists():
    with pytest.raises(ValueError) as e:
        fv.bench_values(BENCH_TEXT, 5000, 32)
    assert "5000" in str(e.value) and "('uniform', '1000', '16')" in str(e.value)
    with pytest.raises(ValueError, match="lacks"):
        fv.bench_values("# nothing", 1, 1)


def test_security_counts_are_honest_about_failures(tmp_path):
    assert fv.security_values(sec_text(tmp_path)) == {"sec": {"total": "9", "passed": "9"}}
    assert fv.security_values(sec_text(tmp_path, fail=("S4", "S9"))) == {"sec": {"total": "9", "passed": "7"}}
    with pytest.raises(ValueError):
        fv.security_values("no table here")


def test_tamper_blocks_is_the_smaller_chain_and_the_run_must_have_finished_ok():
    assert fv.tamper_values(TAMPER) == {"tamper": {"blocks": "55"}}
    with pytest.raises(ValueError, match="did not finish"):
        fv.tamper_values(TAMPER.replace("TAMPER EVIDENCE OK. Log: /x\n", ""))
    with pytest.raises(ValueError, match="no verified chain"):
        fv.tamper_values("TAMPER EVIDENCE OK\n")


def test_policy_values_select_the_requested_cell():
    assert fv.policy_values(POLICY_TEXT, 500, 16) == {"policy": {"tps_2of5": "50.0", "tps_5of5": "20.0"}}
    with pytest.raises(ValueError, match="5 of 5"):
        fv.policy_values(POLICY_TEXT, 500, 4)


def evidence(tmp_path, bench=True, sec=True, tamper=True, policy=True):
    ev = tmp_path / "docs" / "evidence"
    (ev / "benchmarks-20261230").mkdir(parents=True)
    if bench:
        (ev / "benchmarks-20261230" / "report.md").write_text(BENCH_TEXT)
    if sec:
        (ev / "security-20261230-100000.md").write_text(sec_text(tmp_path))
    if tamper:
        (ev / "tamper-evidence-20261230-100000.log").write_text(TAMPER)
    if policy:
        (ev / "policy-20261230.md").write_text(POLICY_TEXT)
    (tmp_path / "docs" / "manuscript").mkdir(parents=True)
    (tmp_path / "x").write_text("test evidence source")
    (tmp_path / "docs" / "manuscript" / "values.json").write_text(json.dumps({"data": {"train_rows": {"value": "11,097", "source": "x"}}}))


ARGS = ["--bench-tx", "1000", "--bench-conc", "16", "--policy-tx", "500", "--policy-conc", "16"]


def test_values_json_is_written_with_sources_and_existing_entries_are_kept(tmp_path, capsys):
    evidence(tmp_path)
    assert fv.main(["--root", str(tmp_path)] + ARGS) == 0
    d = json.loads((tmp_path / "docs/manuscript/values.json").read_text())
    assert d["data"]["train_rows"]["value"] == "11,097"
    assert d["bench"]["latency_ratio_b_a"] == {"value": "2.50", "source": "docs/evidence/benchmarks-20261230/report.md"}
    assert d["sec"]["passed"]["value"] == "9" and d["tamper"]["blocks"]["value"] == "55" and d["policy"]["tps_5of5"]["value"] == "20.0"
    assert "filled bench.ml_overhead_ms = 30.0" in capsys.readouterr().out


def test_missing_files_leave_values_pending_and_unreadable_ones_fail_without_blocking_the_rest(tmp_path, capsys):
    evidence(tmp_path, bench=False, tamper=False, policy=False)
    assert fv.main(["--root", str(tmp_path)] + ARGS) == 0
    out = capsys.readouterr().out
    assert "skipped: no benchmark report" in out and "skipped: no tamper-evidence log" in out
    assert list(json.loads((tmp_path / "docs/manuscript/values.json").read_text())) == ["data", "sec"]
    (tmp_path / "docs/evidence/benchmarks-20261230/report.md").write_text("# empty report")
    assert fv.main(["--root", str(tmp_path)] + ARGS) == 1
    assert "ERROR in benchmark report" in capsys.readouterr().err
    assert "sec" in json.loads((tmp_path / "docs/manuscript/values.json").read_text())


def test_the_filled_values_resolve_in_the_manuscript_renderer(tmp_path):
    evidence(tmp_path)
    assert fv.main(["--root", str(tmp_path)] + ARGS) == 0
    values = json.loads((tmp_path / "docs/manuscript/values.json").read_text())
    text = "ratio {{v.bench.latency_ratio_b_a}}, {{v.sec.passed}} of {{v.sec.total}}, {{v.tamper.blocks}} blocks, {{v.policy.tps_2of5}} tps, {{v.data.train_rows}}"
    out, pending, n = rm.render(text, None, values, tmp_path)
    assert out == "ratio 2.50, 9 of 9, 55 blocks, 50.0 tps, 11,097" and pending == [] and n == 6
