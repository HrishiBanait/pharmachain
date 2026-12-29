"""PostgreSQL-only checks. Set TEST_DATABASE_URL to a DEDICATED database whose name contains 'test'. It is WIPED."""
import os
import threading

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text

from conftest import ROLES
from fakes import DictDirectory, FakeBridge, StubScorer
from pharmaback.audit import AuditLog
from pharmaback.bridge import Identity
from pharmaback.db import metadata, risk_assessments as RA
from pharmaback.main import create, make_engine
from pharmaback.migrations_check import alembic_config
from pharmaback.serials import SerialService
from pharmaback.service import Deps, TransferRequest, submit_transfer

URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="set TEST_DATABASE_URL (a dedicated *test* PostgreSQL database)")


def wipe(eng):
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))


@pytest.fixture
def pg_empty():
    assert "test" in URL.rsplit("/", 1)[-1], "refusing to wipe a database whose name does not contain 'test'"
    eng = make_engine(URL)
    wipe(eng)
    yield eng
    wipe(eng)
    eng.dispose()


@pytest.fixture
def pg(pg_empty):
    command.upgrade(alembic_config(URL), "head")
    return pg_empty


def run_threads(n, fn):
    errors = []

    def wrapped(k):
        try:
            fn(k)
        except Exception as e:  # surfaced below; a swallowed thread error would otherwise look like a short count
            errors.append(repr(e))
    ts = [threading.Thread(target=wrapped, args=(k,)) for k in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors, errors


def test_migrated_schema_has_all_tables(pg):
    assert set(inspect(pg).get_table_names()) == set(metadata.tables) | {"alembic_version"}


def test_audit_chain_survives_concurrent_appends(pg):
    log = AuditLog(pg)

    def work(k):
        for i in range(5):
            log.append(ts="2026-12-20T10:00:00Z", actor_org="O", actor_role="r", action="A", request_id=f"c{k}-{i}",
                       request_payload={"k": k, "i": i}, reason_code="ERR_X", detail="d")
    run_threads(8, work)
    v = log.verify()
    assert v.ok and v.checked == 40 and log.head()[0] == 40


def test_concurrent_scans_are_all_counted(pg):
    pytest.importorskip("qrcode")
    svc = SerialService(pg, "p" * 32, "https://v.test")
    sid = svc.issue("B1", 1, "MfrOrg")[0]["serial_id"]
    seen = []
    run_threads(20, lambda k: seen.append(svc.scan(sid)["scan_count"]))
    assert sorted(seen) == list(range(1, 21))
    assert svc.duplicates()[0]["scan_count"] == 20


def test_transfer_roundtrip_with_json_columns(pg):
    bridge = FakeBridge()
    bridge.add_batch("B1", "MfrOrg", 10000)
    deps = Deps(engine=pg, audit=AuditLog(pg), bridge=bridge, scorer=StubScorer(), directory=DictDirectory(ROLES))
    out = submit_transfer(deps, Identity("MfrOrg", "manufacturer"),
                          TransferRequest(request_id="r1", transfer_id="T1", batch_id="B1", to_org="WhlOrg", qty=9000))
    assert out["flagged_for_review"] is True
    with pg.connect() as c:
        row = c.execute(select(RA)).first()
    assert isinstance(row.features, dict) and row.features["qty"] == 9000 and row.reason_codes == ["QTY_DEVIATION"]
    assert row.outcome == "COMMITTED" and row.review_status == "PENDING_REVIEW"


def test_create_refuses_unmigrated_database_then_accepts_it(pg_empty):
    env = {"BRIDGE_TOKEN": "t", "DATABASE_URL": URL, "PHARMACHAIN_DEV_AUTH": "1"}
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        create(env, scorer=StubScorer())
    command.upgrade(alembic_config(URL), "head")
    assert TestClient(create(env, scorer=StubScorer())).get("/health").status_code == 200
