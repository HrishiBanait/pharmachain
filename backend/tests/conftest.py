import re
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from fakes import DictDirectory, FakeBridge, StubScorer
from pharmaback.audit import AuditLog
from pharmaback.service import Deps

ROLES = {"MfrOrg": "manufacturer", "WhlOrg": "wholesaler", "DistOrg": "distributor", "PharmOrg": "pharmacy", "AudOrg": "auditor"}


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 8, 10, 0, 0)

    def __call__(self):
        self.t += timedelta(minutes=5)
        return self.t


@pytest.fixture
def engine():
    from pharmaback.auth import users
    from pharmaback.db import metadata

    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    metadata.create_all(engine, tables=[users])
    return engine

@pytest.fixture
def deps(engine):
    bridge = FakeBridge()
    bridge.add_batch("B1", "MfrOrg", 10000)
    ids = iter(f"A-{i:04d}" for i in range(1, 10000))
    return Deps(engine=engine, audit=AuditLog(engine), bridge=bridge, scorer=StubScorer(), directory=DictDirectory(ROLES),
                clock=Clock(), new_id=lambda: next(ids))


BRIDGE_DIR = Path(__file__).resolve().parents[2] / "bridge"
BRIDGE_TOKEN = "contract-test-token"


@pytest.fixture(scope="session")
def url(tmp_path_factory):
    """Starts the REAL Go bridge HTTP layer over a scripted ledger (skips the test when Go or the sources are missing)."""
    if shutil.which("go") is None or not (BRIDGE_DIR / "cmd/fakebridge").exists():
        pytest.skip("needs Go and the bridge sources")
    exe = tmp_path_factory.mktemp("bin") / "fakebridge"
    subprocess.run(["go", "build", "-o", str(exe), "./cmd/fakebridge"], cwd=BRIDGE_DIR, check=True, capture_output=True)
    proc = subprocess.Popen([str(exe), "-token", BRIDGE_TOKEN], stdout=subprocess.PIPE, text=True)
    m = re.match(r"listening (\S+)", proc.stdout.readline())
    assert m, "fake bridge did not start"
    yield f"http://{m.group(1)}"
    proc.terminate()
    proc.wait(timeout=5)
