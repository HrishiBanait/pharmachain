import pytest

from pharmaback.bridge import BridgeUnavailable, LedgerRejection
from test_serials import AUD, MFR, issue, make

pytest.importorskip("qrcode")


def setup(engine):
    client, svc, bridge = make(engine)
    sid = issue(client, 1).json()["serials"][0]["serial_id"]
    return client, bridge, sid


def recorded(client):
    return client.get("/serials/duplicates", headers=AUD).json()[0]["recorded_on_chain"]


def test_first_scan_is_not_sent_to_the_ledger(engine):
    client, bridge, sid = setup(engine)
    assert client.get(f"/v/{sid}").json()["scan_count"] == 1 and bridge.flags == []


def test_repeat_scans_are_recorded_with_increasing_counts(engine):
    client, bridge, sid = setup(engine)
    client.get(f"/v/{sid}"), client.get(f"/v/{sid}")
    assert [f["scan_count"] for f in bridge.flags] == [2] and bridge.flags[0]["batch_id"] == "B1"
    assert len(bridge.flags[0]["serial_hash"]) == 64 and sid not in str(bridge.flags)   # only the peppered hash goes on-chain
    assert recorded(client) == 2
    client.get(f"/v/{sid}")
    assert [f["scan_count"] for f in bridge.flags] == [2, 3] and recorded(client) == 3


def test_unavailable_ledger_leaves_the_flag_pending_until_sync(engine):
    client, bridge, sid = setup(engine)
    bridge.flag_error = BridgeUnavailable("down")
    client.get(f"/v/{sid}")
    r = client.get(f"/v/{sid}")
    assert r.status_code == 200 and r.json()["possible_copy"] is True      # the public scan never fails because of the ledger
    assert bridge.flags == [] and recorded(client) == 0
    bridge.flag_error = None
    assert client.post("/serials/sync", headers=AUD).json() == {"recorded": 1, "failed": 0}
    assert [f["scan_count"] for f in bridge.flags] == [2] and recorded(client) == 2
    assert client.post("/serials/sync", headers=AUD).json() == {"recorded": 0, "failed": 0}   # nothing left to do


@pytest.mark.parametrize("code", ["ERR_STALE_SCAN", "ERR_DUPLICATE_REQUEST"])
def test_already_recorded_answers_count_as_recorded(engine, code):
    client, bridge, sid = setup(engine)
    bridge.flag_error = LedgerRejection(code, "already there")
    client.get(f"/v/{sid}"), client.get(f"/v/{sid}")
    assert recorded(client) == 2


def test_other_ledger_rejections_stay_pending(engine):
    client, bridge, sid = setup(engine)
    bridge.flag_error = LedgerRejection("ERR_NOT_FOUND", "batch missing")
    client.get(f"/v/{sid}"), client.get(f"/v/{sid}")
    assert recorded(client) == 0
    assert client.post("/serials/sync", headers=AUD).json() == {"recorded": 0, "failed": 1}


def test_sync_endpoint_is_auditor_only(engine):
    client, bridge, sid = setup(engine)
    assert client.post("/serials/sync", headers=MFR).status_code == 403
    assert client.post("/serials/sync").status_code == 401
