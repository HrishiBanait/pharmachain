import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "scripts" / "run-evidence.sh"
pytestmark = pytest.mark.skipif(not (ROOT / ".git").exists(), reason="needs the git repository")


def dry(**env):
    return subprocess.run(["bash", str(SCRIPT)], cwd=ROOT, env={**os.environ, "DRY_RUN": "1", **env}, capture_output=True, text=True, timeout=60)


def steps(out):
    return [l[3:].split(":")[0] for l in out.splitlines() if l.startswith("== ") and not l.startswith("== summary")]


def test_dry_run_lists_every_step_in_order_and_runs_nothing():
    r = dry()
    assert r.returncode == 0 and steps(r.stdout) == ["e2e", "demo", "security", "tamper", "bench", "index", "fill", "render"]
    assert "EVIDENCE RUN COMPLETE" in r.stdout and r.stdout.count("DRY   ") == 8 and "benchmarks/plans/quick.json" in r.stdout


def test_skipped_steps_are_neither_planned_nor_run():
    r = dry(SKIP="tamper bench")
    assert steps(r.stdout) == ["e2e", "demo", "security", "index", "fill", "render"]
    assert "SKIP  tamper" in r.stdout and "SKIP  bench" in r.stdout and r.returncode == 0


def test_the_full_plan_changes_the_benchmark_and_the_value_cell():
    r = dry(PLAN="full")
    assert "benchmarks/plans/full.json" in r.stdout and "1000 tx, 16 clients" in r.stdout
    assert "100 tx, 4 clients" in dry().stdout
