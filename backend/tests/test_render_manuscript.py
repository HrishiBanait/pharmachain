import importlib.util
import json
import sys
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("render_manuscript", Path(__file__).resolve().parents[1] / "scripts" / "render_manuscript.py")
rm = importlib.util.module_from_spec(spec)
sys.modules["render_manuscript"] = rm
spec.loader.exec_module(rm)

ML = {"best_family": "random_forest", "test": {"random_forest": {"f1": 0.91743, "name": "rf"}}, "ci": {"rf": {"pr_auc": [0.8921, 0.9673]}}}


def fill(text, ml=ML, values=None, root=Path(".")):
    return rm.render(text, ml, values or {}, root)


def test_metrics_values_are_formatted_and_list_items_are_indexed():
    out, pending, n = fill("F1 {{ml.test.random_forest.f1:.3f}}, CI [{{ml.ci.rf.pr_auc.0:.2f}}, {{ ml.ci.rf.pr_auc.1:.2f }}], family {{ml.best_family}}")
    assert out == "F1 0.917, CI [0.89, 0.97], family random_forest" and pending == [] and n == 4


def test_missing_keys_structures_and_bad_formats_become_pending_markers():
    out, pending, n = fill("{{ml.test.xgboost.f1}} {{ml.ci.rf.pr_auc}} {{ml.test.random_forest.name:.3f}} {{ml.ci.rf.pr_auc.5}} {{zz.a}}")
    assert out.count("[PENDING:") == 5 and n == 0
    assert any("no key xgboost" in p for p in pending) and any("structure" in p for p in pending) and any("cannot format" in p for p in pending)
    assert any("no list item 5" in p for p in pending) and any("unknown namespace" in p for p in pending)


def test_metrics_file_missing_is_reported_not_raised():
    out, pending, n = rm.render("{{ml.best_family}}", None, {}, Path("."))
    assert out == "[PENDING: ml.best_family]" and "not available" in pending[0]


def test_manual_values_need_an_existing_source_file(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "report.md").write_text("x")
    values = {"bench": {"ok": {"value": "2.1", "source": "docs/report.md#table-1"}, "nosrc": {"value": "1"}, "gone": {"value": "3", "source": "docs/missing.md"}}}
    out, pending, n = fill("{{v.bench.ok}} {{v.bench.nosrc}} {{v.bench.gone}} {{v.bench.nothing}} {{v.bench}}", values=values, root=tmp_path)
    assert out.startswith("2.1 [PENDING: v.bench.nosrc] [PENDING: v.bench.gone]") and n == 1
    assert any("no source file" in p for p in pending) and any("docs/missing.md not found" in p for p in pending) and len(pending) == 4


def test_includes_work_and_cannot_escape_the_manuscript_folder(tmp_path):
    base = tmp_path / "m"
    base.mkdir()
    (base / "lim.md").write_text("LIMITS")
    (tmp_path / "secret.md").write_text("SECRET")
    assert rm.expand_includes("a {{include:lim.md}} b", base) == "a LIMITS b"
    for bad in ("{{include:../secret.md}}", "{{include:nope.md}}"):
        with pytest.raises(ValueError):
            rm.expand_includes(bad, base)


def project(tmp_path, body, todo=False):
    sec = tmp_path / "docs" / "manuscript" / "sections"
    sec.mkdir(parents=True)
    (sec / "01.md").write_text(body)
    (tmp_path / "metrics.json").write_text(json.dumps(ML))
    return ["--sections", str(sec), "--metrics", str(tmp_path / "metrics.json"), "--values", str(tmp_path / "none.json"),
            "--out", str(tmp_path / "out.md"), "--root", str(tmp_path)]


def test_draft_mode_succeeds_with_pending_values_and_todos_but_final_mode_fails(tmp_path, capsys):
    args = project(tmp_path, "F1 {{ml.test.random_forest.f1:.2f}} and {{v.bench.x}}. TODO write this.")
    assert rm.main(args) == 0
    out = capsys.readouterr().out
    assert "1 values filled, 1 pending, 1 TODO marker(s)" in out and "pending: v.bench.x" in out
    assert (tmp_path / "out.md").read_text().startswith("F1 0.92 and [PENDING: v.bench.x]. TODO")
    assert rm.main(args + ["--final"]) == 1
    assert "FINAL CHECK FAILED" in capsys.readouterr().err


def test_final_mode_passes_when_everything_is_resolved_and_input_errors_return_2(tmp_path, capsys):
    args = project(tmp_path, "F1 {{ml.test.random_forest.f1:.3f}}.")
    assert rm.main(args + ["--final"]) == 0
    assert (tmp_path / "out.md").read_text().strip() == "F1 0.917."
    assert rm.main(["--sections", str(tmp_path / "nowhere")]) == 2
    assert rm.main(project(tmp_path / "x", "{{include:../etc.md}}")) == 2
