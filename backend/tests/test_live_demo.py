"""Runs the live demo scenario against the composition root, the real Go HTTP layer and a scripted ledger."""
import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from conftest import BRIDGE_TOKEN
from fakes import StubScorer
from pharmaback.main import create

spec = importlib.util.spec_from_file_location("live_demo", Path(__file__).resolve().parents[1] / "scripts" / "live_demo.py")
live_demo = importlib.util.module_from_spec(spec)
sys.modules["live_demo"] = live_demo
spec.loader.exec_module(live_demo)


def test_demo_scenario_passes_end_to_end(url, tmp_path):
    env = {"BRIDGE_URL": url, "BRIDGE_TOKEN": BRIDGE_TOKEN, "DATABASE_URL": f"sqlite:///{tmp_path}/d.db", "PHARMACHAIN_DEV_AUTH": "1"}
    lines = []
    rc = live_demo.run_demo(TestClient(create(env, scorer=StubScorer())), "B-OK", out=lines.append)
    assert rc == 0, "\n".join(lines)
    assert any("flagged: True" in l for l in lines) and lines[-1] == "LIVE DEMO OK"
    assert sum(l.startswith("FAIL") for l in lines) == 0
