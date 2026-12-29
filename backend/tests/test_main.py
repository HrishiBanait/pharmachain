import json
import uuid

import pytest
from fastapi.testclient import TestClient

from conftest import BRIDGE_TOKEN
from fakes import StubScorer
from pharmaback.main import create

MFR = {"X-Org": "ManufacturerMSP", "X-Role": "manufacturer"}


def body(tag=""):
    """Unique ids per call: the scripted bridge is shared by the whole test session and remembers request ids."""
    u = uuid.uuid4().hex[:8]
    return {"request_id": f"r-{u}{tag}", "transfer_id": f"T-{u}{tag}", "batch_id": "B-OK", "to_org": "WholesalerMSP", "qty": 7}


def env(url, tmp_path, **extra):
    return {"BRIDGE_URL": url, "BRIDGE_TOKEN": BRIDGE_TOKEN, "DATABASE_URL": f"sqlite:///{tmp_path}/t.db", "PHARMACHAIN_DEV_AUTH": "1", **extra}


def test_token_and_model_are_required(tmp_path):
    with pytest.raises(RuntimeError, match="BRIDGE_TOKEN"):
        create({"DATABASE_URL": f"sqlite:///{tmp_path}/x.db"}, scorer=StubScorer())
    with pytest.raises(RuntimeError, match="no trained model"):
        create({"BRIDGE_TOKEN": "t", "MODEL_DIR": str(tmp_path / "nowhere"), "DATABASE_URL": f"sqlite:///{tmp_path}/x.db"})


def test_without_the_dev_switch_every_authenticated_route_is_refused(url, tmp_path):
    e = env(url, tmp_path)
    del e["PHARMACHAIN_DEV_AUTH"]
    client = TestClient(create(e, scorer=StubScorer()))
    assert client.post("/transfers", json=body(), headers=MFR).status_code == 503
    assert client.get("/audit/rejected", headers=MFR).status_code == 503
    assert client.get("/health").status_code == 200


def test_transfer_flows_through_bridge_and_feature_history_survives_a_restart(url, tmp_path):
    s1 = StubScorer()
    c1 = TestClient(create(env(url, tmp_path), scorer=s1))
    assert c1.post("/transfers", json=body(), headers=MFR).status_code == 200
    assert s1.seen[-1]["pair_novel"] == 1
    s2 = StubScorer()                                   # "restart": a new process with the same database
    c2 = TestClient(create(env(url, tmp_path), scorer=s2))
    assert c2.post("/transfers", json=body("b"), headers=MFR).status_code == 200
    assert s2.seen[-1]["pair_novel"] == 0 and s2.seen[-1]["sender_tx_60m"] == 1   # history was restored from the database


def test_organization_roles_can_be_overridden(url, tmp_path):
    s = StubScorer()
    roles = json.dumps({"ManufacturerMSP": "manufacturer"})        # recipient unknown -> nothing to score
    client = TestClient(create(env(url, tmp_path, PHARMACHAIN_ORG_ROLES=roles), scorer=s))
    assert client.post("/transfers", json=body(), headers=MFR).status_code == 200
    assert s.seen == []
