"""Contract test: the Python client and service against the REAL Go bridge HTTP layer (scripted ledger).
Skipped when Go or the bridge sources are not available."""
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from fakes import DictDirectory, StubScorer
from pharmaback.app import DevHeaderAuth, create_app
from pharmaback.audit import AuditLog
from pharmaback.bridge import BridgeBusy, BridgeError, BridgeUnavailable, Identity, LedgerRejection
from pharmaback.db import risk_assessments as RA
from pharmaback.http_bridge import HttpBridge
from pharmaback.service import Deps, TransferRequest, submit_transfer

BRIDGE_DIR = Path(__file__).resolve().parents[2] / "bridge"
pytestmark = pytest.mark.skipif(shutil.which("go") is None or not (BRIDGE_DIR / "cmd/fakebridge").exists(),
                                reason="needs Go and the bridge sources")
TOKEN = "contract-test-token"  # matches conftest.BRIDGE_TOKEN
MFR = Identity("ManufacturerMSP", "manufacturer")
ROLES = {"ManufacturerMSP": "manufacturer", "WholesalerMSP": "wholesaler", "AuditorMSP": "auditor"}


def req(i, qty=100, batch="B-OK", prefix="req"):
    return TransferRequest(request_id=f"{prefix}-{i}", transfer_id=f"T{i}", batch_id=batch, to_org="WholesalerMSP", qty=qty)


@pytest.fixture
def deps(url):
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    from conftest import Clock
    return Deps(engine=eng, audit=AuditLog(eng), bridge=HttpBridge(url, TOKEN), scorer=StubScorer(), directory=DictDirectory(ROLES), clock=Clock())


def test_verify_through_real_http(url):
    b = HttpBridge(url, TOKEN)
    v = b.verify_identifier("B-OK")
    assert v["registered"] is True and v["batch"]["initialQty"] == 1000 and v["custody"][0]["org"] == "ManufacturerMSP"
    with pytest.raises(LedgerRejection) as e:
        b.verify_identifier("NOPE")
    assert e.value.code == "ERR_NOT_FOUND"


def test_wrong_token_is_a_configuration_error(url):
    with pytest.raises(BridgeError):
        HttpBridge(url, "wrong").verify_identifier("B-OK")


def test_transfer_signs_as_the_callers_role_and_carries_risk_fields(deps):
    out = submit_transfer(deps, MFR, req(1, qty=600))     # 600/700 -> HIGH with the stub scorer
    t = out["transfer"]
    assert t["fromOrg"] == "ManufacturerMSP" and t["riskBand"] == "HIGH" and t["flagged"] is True
    assert t["riskHash"] == out["risk"]["record_hash"] and t["modelVersion"] == "stub-0.1" and t["status"] == "PENDING"


def test_ledger_rejection_is_audited(deps):
    with pytest.raises(LedgerRejection) as e:
        submit_transfer(deps, MFR, req(2, qty=99999))
    assert e.value.code == "ERR_INSUFFICIENT_QUANTITY"
    assert deps.audit.rows()[0]["reason_code"] == "ERR_INSUFFICIENT_QUANTITY" and deps.audit.verify().ok


def test_duplicate_request_is_a_rejection(deps):
    submit_transfer(deps, MFR, req(3))
    with pytest.raises(LedgerRejection) as e:
        submit_transfer(deps, MFR, req(3))
    assert e.value.code == "ERR_DUPLICATE_REQUEST"


def test_transient_conflicts_are_retried_inside_the_bridge(deps):
    out = submit_transfer(deps, MFR, req(4, prefix="conflict2"))
    assert out["transfer"]["attempts"] == 3               # two conflicts, then success: the backend saw one clean success


def test_persistent_conflict_leaves_a_pending_assessment_and_no_audit_row(deps):
    with pytest.raises(BridgeBusy):
        submit_transfer(deps, MFR, req(5, prefix="conflictN"))
    with deps.engine.connect() as c:
        rows = [dict(r._mapping) for r in c.execute(select(RA))]
    assert [r["outcome"] for r in rows] == ["PENDING"] and deps.audit.rows() == []


def test_infrastructure_failure_is_unavailable(deps):
    with pytest.raises(BridgeUnavailable):
        submit_transfer(deps, MFR, req(6, prefix="infra"))


def test_api_maps_a_busy_ledger_to_503(deps):
    client = TestClient(create_app(deps, auth=DevHeaderAuth()))
    body = {"request_id": "conflictN-9", "transfer_id": "T9", "batch_id": "B-OK", "to_org": "WholesalerMSP", "qty": 10}
    r = client.post("/transfers", json=body, headers={"X-Org": "ManufacturerMSP", "X-Role": "manufacturer"})
    assert r.status_code == 503 and r.headers.get("retry-after")
    ok = client.post("/transfers", json={**body, "request_id": "ok-9", "transfer_id": "T10"}, headers={"X-Org": "ManufacturerMSP", "X-Role": "manufacturer"})
    assert ok.status_code == 200 and ok.json()["transfer"]["fromOrg"] == "ManufacturerMSP"
