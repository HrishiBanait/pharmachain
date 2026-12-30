import json

from benchmarks import policy_report
from benchmarks.tests.test_resources_analyze import rec


def write(path, note, runs):
    path.write_text("\n".join(json.dumps(x) for x in [{"type": "env", "note": note, "env": {}}] + runs) + "\n")


def test_runs_are_labelled_by_their_policy_and_unlabelled_files_are_ignored(tmp_path):
    write(tmp_path / "a.jsonl", "policy=2", [rec("B", 10, 100), rec("B", 12, 110, rep=1), {"type": "run", "config": "B", "error": "boom"}])
    write(tmp_path / "b.jsonl", "policy=5", [rec("B", 5, 200)])
    write(tmp_path / "c.jsonl", "unrelated note", [rec("B", 99, 1)])
    runs = policy_report.load([tmp_path / "a.jsonl", tmp_path / "b.jsonl", tmp_path / "c.jsonl"])
    assert sorted((r["policy"], r["result"]["throughput_tps"]) for r in runs) == [(2, 10), (2, 12), (5, 5)]


def test_report_has_one_row_per_policy_and_cell_in_order():
    runs = [dict(rec("B", 10, 100, conc=4), policy=2), dict(rec("B", 5, 200, conc=4), policy=5), dict(rec("B", 8, 150, conc=16, n=500), policy=2)]
    text = policy_report.report(runs)
    rows = [l for l in text.splitlines() if l.startswith("| ") and "of 5" in l]
    assert [r.split("|")[3].strip() for r in rows] == ["2 of 5", "5 of 5", "2 of 5"]
    assert "| 100 | 4 | 2 of 5 | 1 | 10.0 |" in text and "| 100 | 4 | 5 of 5 | 1 | 5.0 |" in text


def test_command_line_writes_the_report_and_fails_without_labelled_runs(tmp_path):
    write(tmp_path / "a.jsonl", "policy=3", [rec("B", 7, 120)])
    out = tmp_path / "out" / "policy.md"
    assert policy_report.main([str(tmp_path / "a.jsonl"), "--out", str(out)]) == 0 and "3 of 5" in out.read_text()
    write(tmp_path / "n.jsonl", "no label", [rec("B", 7, 120)])
    assert policy_report.main([str(tmp_path / "n.jsonl"), "--out", str(tmp_path / "x.md")]) == 1
