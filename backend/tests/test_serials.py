import itertools

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from conftest import BRIDGE_TOKEN
from fakes import FakeBridge, StubScorer
from pharmaback.app import DevHeaderAuth
from pharmaback.bridge import BridgeUnavailable
from pharmaback.main import create
from pharmaback.serials import SERIAL_RE, SerialService, serial_hash, serial_router

PEPPER = "p" * 32
BASE = "https://verify.test"
MFR = {"X-Org": "MfrOrg", "X-Role": "manufacturer"}
OTHER = {"X-Org": "Mfr2Org", "X-Role": "manufacturer"}
WHL = {"X-Org": "WhlOrg", "X-Role": "wholesaler"}
AUD = {"X-Org": "AudOrg", "X-Role": "auditor"}


def make(engine, bridge=None):
    bridge = bridge or FakeBridge()
    if "B1" not in bridge.batches:
        bridge.add_batch("B1", "MfrOrg", 1000)
    ticks = itertools.count(1)
    svc = SerialService(engine, PEPPER, BASE, clock=lambda: f"2026-12-20T10:00:{next(ticks):02d}Z")
    app = FastAPI()
    app.include_router(serial_router(svc, bridge, DevHeaderAuth()))
    return TestClient(app), svc, bridge


def issue(client, n=2, batch="B1", headers=MFR):
    return client.post(f"/batches/{batch}/serials", json={"count": n}, headers=headers)


def test_issue_returns_unique_serials_urls_and_qr(engine):
    pytest.importorskip("qrcode")
    client, _, _ = make(engine)
    r = issue(client, 5)
    assert r.status_code == 200
    items = r.json()["serials"]
    assert len({i["serial_id"] for i in items}) == 5
    for i in items:
        assert SERIAL_RE.match(i["serial_id"]) and i["url"] == f"{BASE}/v/{i['serial_id']}" and "<svg" in i["qr_svg"]


def test_database_stores_only_peppered_hashes(engine):
    pytest.importorskip("qrcode")
    client, _, _ = make(engine)
    sid = issue(client, 1).json()["serials"][0]["serial_id"]
    with engine.connect() as c:
        rows = c.execute(text("SELECT * FROM serials")).fetchall()
    blob = " ".join(str(v) for r in rows for v in r)
    assert sid not in blob and serial_hash(sid, PEPPER) in blob
    assert serial_hash(sid, PEPPER) != serial_hash(sid, "q" * 32)


def test_first_scan_then_repeat_scan_flags_possible_copy(engine):
    pytest.importorskip("qrcode")
    client, _, _ = make(engine)
    sid = issue(client, 1).json()["serials"][0]["serial_id"]
    a = client.get(f"/v/{sid}").json()
    assert a["registered"] and a["scan_count"] == 1 and a["possible_copy"] is False and a["batch"]["status"] == "ACTIVE"
    assert a["product"]["medicineName"] == "Paracetamol"
    b = client.get(f"/v/{sid}").json()
    assert b["scan_count"] == 2 and b["possible_copy"] is True and b["first_scan_ts"] == a["first_scan_ts"]
    assert "already verified 1 time" in b["message"]


def test_unknown_and_malformed_serials_look_identical(engine):
    client, _, _ = make(engine)
    unknown, malformed = client.get("/v/" + "A" * 26), client.get("/v/not-a-serial")
    assert unknown.status_code == malformed.status_code == 404 and unknown.json() == malformed.json() == {"detail": {"registered": False}}


def test_issue_authorization_and_limits(engine):
    pytest.importorskip("qrcode")
    bridge = FakeBridge()
    bridge.add_batch("B1", "MfrOrg", 1000)
    bridge.add_batch("B2", "MfrOrg", 5)
    bridge.add_batch("BQ", "MfrOrg", 100)
    bridge.batches["BQ"]["status"] = "QUARANTINED"
    client, _, _ = make(engine, bridge)
    assert issue(client, 1, headers=WHL).status_code == 403
    assert issue(client, 1, headers=OTHER).status_code == 403
    assert client.post("/batches/B1/serials", json={"count": 1}).status_code == 401
    assert issue(client, 1, batch="NOPE").status_code == 404
    assert issue(client, 1, batch="BQ").status_code == 409
    assert issue(client, 3, batch="B2").status_code == 200 and issue(client, 3, batch="B2").status_code == 409
    assert issue(client, 0).status_code == 422 and issue(client, 101).status_code == 422


def test_auditor_duplicate_list_hides_serial_ids(engine):
    pytest.importorskip("qrcode")
    client, _, _ = make(engine)
    ids = [s["serial_id"] for s in issue(client, 2).json()["serials"]]
    client.get(f"/v/{ids[0]}"), client.get(f"/v/{ids[0]}"), client.get(f"/v/{ids[1]}")
    r = client.get("/serials/duplicates", headers=AUD)
    assert r.status_code == 200 and len(r.json()) == 1
    assert r.json()[0]["scan_count"] == 2 and len(r.json()[0]["serial_ref"]) == 12 and not any(i in r.text for i in ids)
    assert client.get("/serials/duplicates", headers=MFR).status_code == 403


def test_scan_still_counts_when_the_ledger_is_unavailable(engine):
    pytest.importorskip("qrcode")
    client, svc, bridge = make(engine)
    sid = issue(client, 1).json()["serials"][0]["serial_id"]

    def down(batch_id):
        raise BridgeUnavailable("down")
    bridge.verify_identifier = down
    r = client.get(f"/v/{sid}")
    assert r.status_code == 200 and r.json()["scan_count"] == 1 and r.json()["ledger"] == "unavailable" and "batch" not in r.json()


def test_composition_root_serves_serials(url, tmp_path):
    pytest.importorskip("qrcode")
    env = {"BRIDGE_URL": url, "BRIDGE_TOKEN": BRIDGE_TOKEN, "DATABASE_URL": f"sqlite:///{tmp_path}/s.db", "PHARMACHAIN_DEV_AUTH": "1",
           "PHARMACHAIN_SERIAL_PEPPER": PEPPER, "PHARMACHAIN_PUBLIC_URL": BASE}
    client = TestClient(create(env, scorer=StubScorer()))
    r = client.post("/batches/B-OK/serials", json={"count": 2}, headers={"X-Org": "ManufacturerMSP", "X-Role": "manufacturer"})
    assert r.status_code == 200 and r.json()["serials"][0]["url"].startswith(BASE + "/v/")
    s = client.get(f"/v/{r.json()['serials'][0]['serial_id']}").json()
    assert s["scan_count"] == 1 and s["batch"]["status"] == "ACTIVE"


def test_pepper_must_be_long_enough(tmp_path):
    with pytest.raises(RuntimeError, match="at least 32"):
        create({"BRIDGE_TOKEN": "t", "DATABASE_URL": f"sqlite:///{tmp_path}/p.db", "PHARMACHAIN_SERIAL_PEPPER": "short"}, scorer=StubScorer())
