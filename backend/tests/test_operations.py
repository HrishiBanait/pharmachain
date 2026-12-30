import pytest
from fastapi.testclient import TestClient

from pharmaback.app import DevHeaderAuth, create_app
from pharmaback.bridge import BridgeUnavailable, Identity, LedgerRejection
from pharmaback.operations import operations_router

MFR = {"X-Org": "MfrOrg", "X-Role": "manufacturer"}
WHL = {"X-Org": "WhlOrg", "X-Role": "wholesaler"}
AUD = {"X-Org": "AudOrg", "X-Role": "auditor"}
PRODUCT = {"request_id": "r-p1", "product_id": "P1", "name": "Paracetamol", "strength": "500mg", "dosage_form": "tablet"}
BATCH = {"request_id": "r-b1", "batch_id": "B2", "product_id": "P1", "mfg_date": "2026-11-01", "expiry_date": "2028-06-30", "initial_qty": 500, "doc_hash": ""}


@pytest.fixture
def client(deps):
    app = create_app(deps, auth=DevHeaderAuth())
    app.include_router(operations_router(deps.bridge, DevHeaderAuth()))
    return TestClient(app), deps.bridge


def test_product_and_batch_arguments_reach_the_ledger_in_chaincode_order(client):
    c, bridge = client
    assert c.post("/products", json=PRODUCT, headers=MFR).status_code == 200
    assert c.post("/batches", json={**BATCH, "doc_hash": "ab" * 32}, headers=MFR).status_code == 200
    who = Identity("MfrOrg", "manufacturer")
    assert bridge.tx_calls[0] == (who, "RegisterProduct", ["r-p1", "P1", "Paracetamol", "500mg", "tablet", ""])
    assert bridge.tx_calls[1] == (who, "RegisterBatch", ["r-b1", "B2", "P1", "2026-11-01", "2028-06-30", "ab" * 32, "500"])


def test_receive_status_and_damaged_arguments(client):
    c, bridge = client
    assert c.post("/batches/B1/receive", json={"request_id": "r1", "transfer_id": "T1", "received_qty": 280}, headers=WHL).status_code == 200
    assert c.post("/batches/B1/status", json={"request_id": "r2", "status": "QUARANTINED", "reason": "lab check"}, headers=AUD).status_code == 200
    assert c.post("/batches/B1/damaged", json={"request_id": "r3", "qty": 4}, headers=WHL).status_code == 200
    assert [(fn, args) for _, fn, args in bridge.tx_calls] == [
        ("ReceiveShipment", ["r1", "B1", "T1", "280"]),
        ("UpdateStatus", ["r2", "B1", "QUARANTINED", "lab check"]),
        ("ReportDamaged", ["r3", "B1", "4"]),
    ]


def test_roles_are_checked_before_anything_reaches_the_ledger(client):
    c, bridge = client
    assert c.post("/products", json=PRODUCT, headers=WHL).status_code == 403
    assert c.post("/batches", json=BATCH, headers=AUD).status_code == 403
    assert c.post("/batches/B1/receive", json={"request_id": "r", "transfer_id": "T1", "received_qty": 1}, headers=AUD).status_code == 403
    assert c.post("/batches/B1/damaged", json={"request_id": "r", "qty": 1}, headers=AUD).status_code == 403
    assert c.get("/inventory", headers=AUD).status_code == 403
    assert c.get("/incoming", headers=AUD).status_code == 403
    assert bridge.tx_calls == []


def test_unauthenticated_requests_are_refused(client):
    c, bridge = client
    assert c.post("/products", json=PRODUCT).status_code == 401
    assert c.get("/inventory").status_code == 401
    assert c.get("/incoming").status_code == 401
    assert bridge.tx_calls == []


def test_invalid_input_is_refused_before_the_ledger(client):
    c, bridge = client
    for bad in ({"mfg_date": "2026/11/01"}, {"expiry_date": "tomorrow"}, {"initial_qty": 0}, {"initial_qty": -5}, {"doc_hash": "xyz"},
                {"batch_id": "has space"}, {"product_id": ""}, {"request_id": ""}):
        assert c.post("/batches", json={**BATCH, **bad}, headers=MFR).status_code == 422, bad
    assert c.post("/products", json={k: v for k, v in PRODUCT.items() if k != "name"}, headers=MFR).status_code == 422
    assert c.post("/batches/B1/receive", json={"request_id": "r", "transfer_id": "T1", "received_qty": -1}, headers=WHL).status_code == 422
    assert c.post("/batches/B1/status", json={"request_id": "r", "status": "DESTROYED"}, headers=AUD).status_code == 422
    assert bridge.tx_calls == []


def test_ledger_rejections_become_409_and_not_found_becomes_404(client):
    c, bridge = client
    bridge.tx_error = LedgerRejection("ERR_ALREADY_EXISTS", "product P1 already exists")
    r = c.post("/products", json=PRODUCT, headers=MFR)
    assert r.status_code == 409 and r.json()["detail"] == {"code": "ERR_ALREADY_EXISTS", "message": "product P1 already exists"}
    bridge.tx_error = LedgerRejection("ERR_NOT_FOUND", "batch NOPE is not registered")
    assert c.post("/batches/NOPE/damaged", json={"request_id": "r", "qty": 1}, headers=WHL).status_code == 404


def test_an_unavailable_ledger_is_a_503_with_a_retry_hint(client):
    c, bridge = client
    bridge.tx_error = BridgeUnavailable("down")
    r = c.post("/products", json=PRODUCT, headers=MFR)
    assert r.status_code == 503 and r.headers.get("retry-after")


def test_inventory_is_scoped_to_the_caller_and_enriched(client):
    c, bridge = client
    rows = c.get("/inventory", headers=MFR).json()
    assert len(rows) == 1 and rows[0]["batchId"] == "B1" and rows[0]["availableQty"] == 10000
    assert rows[0]["product"]["medicineName"] == "Paracetamol" and rows[0]["batch"]["status"] == "ACTIVE"
    assert c.get("/inventory", headers=WHL).json() == []


def test_inventory_still_lists_when_enrichment_fails(client):
    c, bridge = client
    bridge.verify_identifier = lambda b: (_ for _ in ()).throw(BridgeUnavailable("down"))
    rows = c.get("/inventory", headers=MFR).json()
    assert len(rows) == 1 and "product" not in rows[0]


def test_incoming_lists_pending_shipments_for_the_callers_organization(client):
    c, bridge = client
    t = {"transferId": "T1", "batchId": "B1", "toOrg": "WhlOrg", "qty": 50, "type": "FORWARD", "shipmentRef": "",
         "riskAssessmentId": "", "riskHash": "", "modelVersion": "", "riskBand": "LOW"}
    bridge.transfer_custody(Identity("MfrOrg", "manufacturer"), "r-in", t)
    assert [x["transferId"] for x in c.get("/incoming", headers=WHL).json()] == ["T1"]
    assert c.get("/incoming", headers=MFR).json() == []
