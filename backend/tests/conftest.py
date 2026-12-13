from datetime import datetime, timedelta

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
    return create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})


@pytest.fixture
def deps(engine):
    bridge = FakeBridge()
    bridge.add_batch("B1", "MfrOrg", 10000)
    ids = iter(f"A-{i:04d}" for i in range(1, 10000))
    return Deps(engine=engine, audit=AuditLog(engine), bridge=bridge, scorer=StubScorer(), directory=DictDirectory(ROLES),
                clock=Clock(), new_id=lambda: next(ids))
