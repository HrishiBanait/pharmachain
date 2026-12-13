import pytest
from fastapi.testclient import TestClient

from pharmaback.app import DevHeaderAuth, create_app

H = lambda org, role: {"X-Org": org, "X-Role": role}
MFR, WHL, AUD = H("MfrOrg", "manufacturer"), H("WhlOrg", "wholesaler"), H("AudOrg", "auditor")
BODY = {"request_id": "r1", "transfer_id": "T1", "batch_id": "B1", "to_org": "WhlOrg", "qty": 100}


@pytest.fixture
def client(deps):
    return TestClient(create_app(deps, auth=DevHeaderAuth()))


def test_authentication_denies_by_default(deps):
    c = TestClient(create_app(deps))
    assert c.get("/health").status_code == 200
    assert c.post("/transfers", json=BODY).status_code == 503
    assert c.get("/audit/rejected").status_code == 503


def test_missing_identity_is_401_and_bad_body_is_422(client):
    assert client.post("/transfers", json=BODY).status_code == 401
    assert client.post("/transfers", json={**BODY, "qty": 0}, headers=MFR).status_code == 422


def test_transfer_success_and_rejection_paths(client):
    ok = client.post("/transfers", json=BODY, headers=MFR)
    assert ok.status_code == 200 and ok.json()["risk"]["risk_band"] == "LOW" and ok.json()["advisory"] is True
    bad = client.post("/transfers", json={**BODY, "request_id": "r2", "transfer_id": "T2", "qty": 10**6}, headers=MFR)
    assert bad.status_code == 409 and bad.json()["detail"]["code"] == "ERR_INSUFFICIENT_QUANTITY"


def test_audit_and_review_are_auditor_only(client):
    client.post("/transfers", json={**BODY, "qty": 10**6}, headers=MFR)
    assert client.get("/audit/rejected", headers=MFR).status_code == 403
    a = client.get("/audit/rejected", headers=AUD).json()
    assert a["chain_ok"] is True and a["rows"][0]["reason_code"] == "ERR_INSUFFICIENT_QUANTITY"
    client.post("/transfers", json={**BODY, "request_id": "r9", "transfer_id": "T9", "qty": 9000}, headers=MFR)
    pending = client.get("/assessments/pending", headers=AUD).json()
    assert len(pending) == 1 and pending[0]["review_status"] == "PENDING_REVIEW"
    aid = pending[0]["assessment_id"]
    assert client.post(f"/assessments/{aid}/review", json={"decision": "CLEARED"}, headers=WHL).status_code == 403
    assert client.post(f"/assessments/{aid}/review", json={"decision": "CLEARED", "note": "ok"}, headers=AUD).status_code == 200
    assert client.post(f"/assessments/{aid}/review", json={"decision": "CLEARED"}, headers=AUD).status_code == 409
    assert client.post("/assessments/missing/review", json={"decision": "CLEARED"}, headers=AUD).status_code == 404
    assert client.post(f"/assessments/{aid}/review", json={"decision": "MAYBE"}, headers=AUD).status_code == 422


def test_audit_endpoint_reports_a_tampered_chain(client, deps):
    from sqlalchemy import text
    client.post("/transfers", json={**BODY, "qty": 10**6}, headers=MFR)
    with deps.engine.begin() as c:
        c.execute(text("UPDATE rejected_attempts SET reason_code='ERR_NONE' WHERE seq=1"))
    assert client.get("/audit/rejected", headers=AUD).json()["chain_ok"] is False


def test_public_verification_hides_custody_and_unknown_is_404(client):
    client.post("/transfers", json={**BODY, "qty": 9000}, headers=MFR)  # flagged
    pub = client.get("/verify/B1").json()
    assert pub["registered"] and pub["has_flagged_transfers"] is True and pub["batch"]["status"] == "ACTIVE"
    assert "custody" not in pub and "flaggedTransfers" not in pub
    assert client.get("/verify/NOPE").status_code == 404
    assert client.get("/verify/B1/full").status_code == 401
    full = client.get("/verify/B1/full", headers=WHL).json()
    assert full["custody"] and full["flaggedTransfers"] == ["T1"]
