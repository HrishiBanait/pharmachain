import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("evidence_index", Path(__file__).resolve().parents[1] / "scripts" / "evidence_index.py")
ei = importlib.util.module_from_spec(spec)
sys.modules["evidence_index"] = ei
spec.loader.exec_module(ei)

E2E_OK = "PASS: x\n=== summary: 49 passed, 0 failed. Log: /tmp/x.log\nE2E OK\n"
E2E_BAD = "FAIL: y\n=== summary: 40 passed, 9 failed. Log: /tmp/x.log\nE2E FAILED\n"
SECURITY = "| Case | Result | Expected | Observed |\n|---|---|---|---|\n| S1 a | PASS | x | y |\n| S2 b | PASS | x | y |\n| S3 c | FAIL | x | y |\n"


def test_headlines_of_the_known_run_types():
    assert ei.headline(E2E_OK) == "49 passed, 0 failed · E2E OK"
    assert ei.headline("=== 15 passed, 0 failed\nLIVE DEMO OK\n") == "15 passed, 0 failed · LIVE DEMO OK"
    assert ei.headline("=== 10 of 10 passed\n") == "10 of 10 passed"
    assert ei.headline("PASS: a\nTAMPER EVIDENCE OK. Log: /x\n") == "no verdict line (open the file)"   # a verdict must stand alone on its line
    assert ei.headline("PASS: a\nTAMPER EVIDENCE OK\n") == "TAMPER EVIDENCE OK"


def test_failures_are_reported_as_failures():
    h = ei.headline(E2E_BAD)
    assert "9 failed" in h and h.endswith("E2E FAILED")
    assert ei.headline(SECURITY) == "2 PASS, 1 FAIL"


def test_unrecognized_text_is_never_given_a_verdict():
    assert ei.headline("some notes\nnothing here\n") == "no verdict line (open the file)"
    assert ei.headline("") == "no verdict line (open the file)"


def test_timestamps_and_kinds_come_from_the_file_name():
    assert ei.stamp("e2e-5org-20261218-071501.log") == "2026-12-18 07:15:01"
    assert ei.stamp("network-5org-idle-20261217.txt") == "2026-12-17"
    assert ei.stamp("notes.md") == ""
    assert ei.kind("e2e-5org-20261218-071501.log").startswith("End-to-end") and ei.kind("security-1.md") == "Security and correctness cases"
    assert ei.kind("random.txt") == "Other"


def test_index_lists_files_in_order_with_results_and_adr_titles(tmp_path):
    ev, adr = tmp_path / "ev", tmp_path / "adr"
    ev.mkdir(), adr.mkdir()
    (ev / "e2e-5org-20261218-071501.log").write_text(E2E_OK)
    (ev / "security-20261220-100000.md").write_text(SECURITY)
    (ev / "notes.txt").write_text("free text")
    (ev / "plot.png").write_bytes(b"\x89PNG")
    (adr / "0002-b.md").write_text("# Second decision\ntext")
    (adr / "0001-a.md").write_text("# First decision\ntext")
    text = ei.build_index(ev, adr)
    rows = [l for l in text.splitlines() if l.startswith("| `")]
    assert [r.split("`")[1] for r in rows] == ["e2e-5org-20261218-071501.log", "notes.txt", "plot.png", "security-20261220-100000.md", "0001-a.md", "0002-b.md"]
    assert "49 passed, 0 failed · E2E OK" in text and "2 PASS, 1 FAIL" in text and "no verdict line" in text and "(not a text file)" in text
    assert "First decision" in text and "Second decision" in text


def test_a_missing_adr_folder_is_tolerated(tmp_path):
    ev = tmp_path / "ev"
    ev.mkdir()
    assert "## Architecture decision records" in ei.build_index(ev, tmp_path / "none")


def test_command_line_writes_the_file_and_reports_a_missing_directory(tmp_path, capsys):
    ev = tmp_path / "ev"
    ev.mkdir()
    (ev / "live-demo-20261219-101010.log").write_text("=== 15 passed, 0 failed\nLIVE DEMO OK\n")
    out = tmp_path / "EVIDENCE.md"
    assert ei.main(["--evidence", str(ev), "--adr", str(tmp_path / "adr"), "--out", str(out)]) == 0 and "LIVE DEMO OK" in out.read_text()
    assert ei.main(["--evidence", str(tmp_path / "missing"), "--out", str(out)]) == 1
    assert "not found" in capsys.readouterr().err
