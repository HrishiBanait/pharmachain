import pytest
from fastapi.testclient import TestClient

from pharmaback import auth
from pharmaback.admin import admin_router
from pharmaback.app import DevHeaderAuth, create_app
from pharmaback.bridge import BridgeUnavailable, Identity, LedgerRejection
from pharmaback.directory import DbDirectory
from pharmaback.operations import operations_router

ROLES = {"ManufacturerMSP": "manufacturer", "WholesalerMSP": "wholesaler", "DistributorMSP": "distributor",
         "PharmacyMSP": "pharmacy", "AuditorMSP": "auditor"}
MFR = {"X-Org": "ManufacturerMSP", "X-Role": "manufacturer"}
AUD = {"X-Org": "AuditorMSP", "X-Role": "auditor"}
PW = "a-long-enough-password"


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch):
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)
    auth._dummy_hash.cache_clear()


@pytest.fixture
def parts(deps, engine):
    auth.users.create(engine, checkfirst=True)
    directory = DbDirectory(engine, seed=ROLES)
    app = create_app(deps, auth=DevHeaderAuth())
    app.include_router(operations_router(deps.bridge, DevHeaderAuth()))
    app.include_router(admin_router(engine, directory, deps.bridge, DevHeaderAuth()))
    return TestClient(app), deps.bridge, directory
    
def new_user(c, name="mike", org="ManufacturerMSP", role="manufacturer", password=PW):
    return c.post("/admin/users", json={"username": name, "org": org, "role": role, "password": password}, headers=AUD)


def test_history_is_passed_through_for_a_signed_in_caller(parts):
    c, _, _ = parts
    r = c.get("/batches/B1/history", headers=MFR)
    assert r.status_code == 200 and set(r.json()) == {"batchHistory", "transfers"}
    assert r.json()["batchHistory"][0]["value"]["initialQty"] == 10000


def test_history_requires_authentication_and_a_valid_batch_id(parts):
    c, _, _ = parts
    assert c.get("/batches/B1/history").status_code == 401
    assert c.get("/batches/bad%20id/history", headers=MFR).status_code == 422


def test_history_maps_ledger_errors_to_http_statuses(parts):
    c, bridge, _ = parts
    assert c.get("/batches/NOPE/history", headers=MFR).status_code == 404
    for code, status in (("ERR_ROLE_NOT_ALLOWED", 403), ("ERR_NOT_PARTICIPANT", 403), ("ERR_CALLER_NOT_ACTIVE", 403), ("ERR_OTHER", 409)):
        bridge.history_error = LedgerRejection(code, "x")
        assert c.get("/batches/B1/history", headers=MFR).status_code == status, code


def test_history_with_an_unavailable_ledger_is_503(parts):
    c, bridge, _ = parts
    bridge.history_error = BridgeUnavailable("down")
    r = c.get("/batches/B1/history", headers=MFR)
    assert r.status_code == 503 and r.headers.get("retry-after")


def test_role_errors_from_the_ledger_are_403_for_operations_too(parts):
    c, bridge, _ = parts
    bridge.tx_error = LedgerRejection("ERR_ROLE_NOT_ALLOWED", "no")
    body = {"request_id": "r", "product_id": "P1", "name": "n", "strength": "s", "dosage_form": "f"}
    assert c.post("/products", json=body, headers=MFR).status_code == 403


def test_admin_endpoints_are_auditor_only(parts):
    c, bridge, _ = parts
    calls = [("GET", "/admin/users", None), ("GET", "/admin/orgs", None),
             ("POST", "/admin/users", {"username": "x1x", "org": "PharmacyMSP", "role": "pharmacy", "password": PW}),
             ("POST", "/admin/users/mike/active", {"active": False}),
             ("POST", "/admin/participants", {"request_id": "r", "org": "PharmacyMSP", "role": "pharmacy", "status": "REVOKED"})]
    for method, path, body in calls:
        assert c.request(method, path, json=body, headers=MFR).status_code == 403, path
        assert c.request(method, path, json=body).status_code == 401, path
    assert bridge.tx_calls == []


def test_orgs_users_and_user_creation(parts):
    c, _, _ = parts
    assert {"org": "AuditorMSP", "role": "auditor"} in c.get("/admin/orgs", headers=AUD).json()
    r = new_user(c)
    assert r.status_code == 201 and r.json() == {"username": "mike", "org": "ManufacturerMSP", "role": "manufacturer", "active": True}
    listing = c.get("/admin/users", headers=AUD)
    assert listing.json() == [{"username": "mike", "org": "ManufacturerMSP", "role": "manufacturer", "active": True}]
    assert "password" not in listing.text and "scrypt" not in listing.text and PW not in listing.text


def test_user_creation_validation(parts):
    c, _, _ = parts
    assert new_user(c).status_code == 201
    short = new_user(c, "carol", password="short")
    assert short.status_code == 422 and "at least 12" in short.json()["detail"]
    assert "already exists" in new_user(c).json()["detail"]
    assert "not registered with role" in new_user(c, "dave", role="auditor").json()["detail"]
    assert new_user(c, "erin", org="GhostMSP").status_code == 422
    assert new_user(c, "bad name").status_code == 422
    assert new_user(c, "frank", role="king").status_code == 422


def test_deactivate_reactivate_and_unknown_user(parts):
    c, _, _ = parts
    new_user(c)
    assert c.post("/admin/users/mike/active", json={"active": False}, headers=AUD).json() == {"username": "mike", "active": False}
    assert c.get("/admin/users", headers=AUD).json()[0]["active"] is False
    assert c.post("/admin/users/mike/active", json={"active": True}, headers=AUD).status_code == 200
    assert c.get("/admin/users", headers=AUD).json()[0]["active"] is True
    assert c.post("/admin/users/ghost/active", json={"active": False}, headers=AUD).status_code == 404


def test_the_last_active_auditor_cannot_be_deactivated(parts):
    c, _, _ = parts
    new_user(c, "alice", "AuditorMSP", "auditor")
    r = c.post("/admin/users/alice/active", json={"active": False}, headers=AUD)
    assert r.status_code == 409 and "last active auditor" in r.json()["detail"]
    new_user(c, "bobby", "AuditorMSP", "auditor")
    assert c.post("/admin/users/alice/active", json={"active": False}, headers=AUD).status_code == 200
    assert c.post("/admin/users/bobby/active", json={"active": False}, headers=AUD).status_code == 409


def test_participant_update_submits_to_the_ledger_and_updates_the_directory(parts):
    c, bridge, directory = parts
    body = {"request_id": "pt-1", "org": "NewOrgMSP", "role": "pharmacy", "status": "ACTIVE"}
    assert c.post("/admin/participants", json=body, headers=AUD).status_code == 200
    assert bridge.tx_calls[-1] == (Identity("AuditorMSP", "auditor"), "SetParticipantStatus", ["pt-1", "NewOrgMSP", "pharmacy", "ACTIVE"])
    assert directory.role_of("NewOrgMSP") == "pharmacy"
    assert {"org": "NewOrgMSP", "role": "pharmacy"} in c.get("/admin/orgs", headers=AUD).json()
    assert c.post("/admin/participants", json={**body, "request_id": "pt-2", "org": "OtherMSP", "role": "wholesaler", "status": "REVOKED"}, headers=AUD).status_code == 200
    assert bridge.tx_calls[-1][2] == ["pt-2", "OtherMSP", "wholesaler", "REVOKED"]
    assert directory.role_of("OtherMSP") is None


def test_participant_update_validation_and_ledger_errors(parts):
    c, bridge, _ = parts
    ok = {"request_id": "pt-1", "org": "PharmacyMSP", "role": "pharmacy", "status": "ACTIVE"}
    for bad in ({"status": "DELETED"}, {"role": "king"}, {"org": "bad org"}, {"request_id": ""}):
        assert c.post("/admin/participants", json={**ok, **bad}, headers=AUD).status_code == 422, bad
    assert bridge.tx_calls == []
    bridge.tx_error = LedgerRejection("ERR_ROLE_NOT_ALLOWED", "only an auditor can manage participants")
    r = c.post("/admin/participants", json=ok, headers=AUD)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "ERR_ROLE_NOT_ALLOWED"
