import json

import httpx2 as httpx
import pytest

from pharmaback.bridge import BridgeBusy, BridgeError, BridgeUnavailable, Identity, LedgerRejection
from pharmaback.http_bridge import HttpBridge

MFR = Identity("ManufacturerMSP", "manufacturer")
TRANSFER = {"transferId": "T1", "batchId": "B1", "toOrg": "WholesalerMSP", "qty": 5, "type": "FORWARD", "shipmentRef": "",
            "riskAssessmentId": "A-1", "riskHash": "h", "modelVersion": "m", "riskBand": "LOW"}


def bridge(handler):
    client = httpx.Client(base_url="http://bridge.test", transport=httpx.MockTransport(handler))
    return HttpBridge("http://bridge.test", "tok", client=client)


def reply(status, body):
    return lambda request: httpx.Response(status, json=body)


def test_success_returns_the_result_and_sends_identity_and_token():
    seen = {}

    def handler(request):
        seen.update(method=request.method, path=request.url.path, headers=dict(request.headers), body=json.loads(request.content or b"{}"))
        return httpx.Response(200, json={"result": {"status": "PENDING"}})

    out = bridge(handler).transfer_custody(MFR, "req-1", TRANSFER)
    assert out == {"status": "PENDING"}
    assert seen["method"] == "POST" and seen["path"] == "/v1/transfers"
    assert seen["headers"]["authorization"] == "Bearer tok"
    assert seen["headers"]["x-fabric-org"] == "manufacturer" and seen["headers"]["x-fabric-user"] == "appuser"
    assert seen["body"]["requestId"] == "req-1" and seen["body"]["qty"] == 5


def test_reads_use_the_service_identity():
    seen = {}

    def handler(request):
        seen.update(path=request.url.path, org=request.headers["x-fabric-org"])
        return httpx.Response(200, json={"result": {"registered": True}})

    assert bridge(handler).verify_identifier("B1") == {"registered": True}
    assert seen == {"path": "/v1/batches/B1", "org": "auditor"}


@pytest.mark.parametrize("status", [404, 409])
def test_chaincode_rejections_become_ledger_rejections(status):
    b = bridge(reply(status, {"code": "ERR_INSUFFICIENT_QUANTITY", "message": "requested 9, available 1"}))
    with pytest.raises(LedgerRejection) as e:
        b.transfer_custody(MFR, "r", TRANSFER)
    assert e.value.code == "ERR_INSUFFICIENT_QUANTITY" and "available 1" in e.value.message


def test_persistent_conflict_is_busy_not_a_rejection():
    with pytest.raises(BridgeBusy):
        bridge(reply(503, {"code": "ERR_MVCC_CONFLICT", "message": "retry"})).transfer_custody(MFR, "r", TRANSFER)


def test_infrastructure_errors_are_unavailable():
    with pytest.raises(BridgeUnavailable):
        bridge(reply(502, {"code": "BRIDGE_UNAVAILABLE", "message": "x"})).transfer_custody(MFR, "r", TRANSFER)

    def boom(request):
        raise httpx.ConnectError("refused")
    with pytest.raises(BridgeUnavailable):
        bridge(boom).verify_identifier("B1")


@pytest.mark.parametrize("status", [400, 401])
def test_refused_requests_are_configuration_errors(status):
    with pytest.raises(BridgeError):
        bridge(reply(status, {"code": "UNAUTHORIZED", "message": "bad token"})).verify_identifier("B1")


def test_unclassified_error_codes_are_not_treated_as_rejections():
    with pytest.raises(BridgeUnavailable):  # a 409 without an ERR_ code must not be mistaken for a business rejection
        bridge(reply(409, {"code": "WEIRD", "message": "x"})).transfer_custody(MFR, "r", TRANSFER)


def test_token_is_mandatory():
    with pytest.raises(ValueError):
        HttpBridge("http://x", "")


def test_submit_tx_posts_the_arguments_as_the_callers_role():
    seen = {}

    def handler(request):
        seen.update(path=request.url.path, org=request.headers["x-fabric-org"], body=json.loads(request.content))
        return httpx.Response(200, json={"result": {"ok": True}})

    out = bridge(handler).submit_tx(MFR, "RegisterProduct", ["r", "P1", "n", "s", "f", ""])
    assert out == {"ok": True}
    assert seen == {"path": "/v1/tx/RegisterProduct", "org": "manufacturer", "body": {"args": ["r", "P1", "n", "s", "f", ""]}}


def test_listings_use_the_callers_identity():
    paths = []

    def handler(request):
        paths.append((request.url.path, request.headers["x-fabric-org"]))
        return httpx.Response(200, json={"result": [{"batchId": "B1"}]})

    b = bridge(handler)
    assert b.list_holdings(MFR) == [{"batchId": "B1"}]
    assert b.list_incoming(Identity("WholesalerMSP", "wholesaler")) == [{"batchId": "B1"}]
    assert paths == [("/v1/holdings", "manufacturer"), ("/v1/incoming", "wholesaler")]


def test_submit_tx_maps_chaincode_rejections():
    with pytest.raises(LedgerRejection) as e:
        bridge(reply(409, {"code": "ERR_ROLE_NOT_ALLOWED", "message": "no"})).submit_tx(MFR, "RegisterProduct", [])
    assert e.value.code == "ERR_ROLE_NOT_ALLOWED"


def test_submit_tx_posts_the_arguments_as_the_callers_role():
    seen = {}

    def handler(request):
        seen.update(path=request.url.path, org=request.headers["x-fabric-org"], body=json.loads(request.content))
        return httpx.Response(200, json={"result": {"ok": True}})

    out = bridge(handler).submit_tx(MFR, "RegisterProduct", ["r", "P1", "n", "s", "f", ""])
    assert out == {"ok": True}
    assert seen == {"path": "/v1/tx/RegisterProduct", "org": "manufacturer", "body": {"args": ["r", "P1", "n", "s", "f", ""]}}


def test_listings_use_the_callers_identity():
    paths = []

    def handler(request):
        paths.append((request.url.path, request.headers["x-fabric-org"]))
        return httpx.Response(200, json={"result": [{"batchId": "B1"}]})

    b = bridge(handler)
    assert b.list_holdings(MFR) == [{"batchId": "B1"}]
    assert b.list_incoming(Identity("WholesalerMSP", "wholesaler")) == [{"batchId": "B1"}]
    assert paths == [("/v1/holdings", "manufacturer"), ("/v1/incoming", "wholesaler")]


def test_submit_tx_maps_chaincode_rejections():
    with pytest.raises(LedgerRejection) as e:
        bridge(reply(409, {"code": "ERR_ROLE_NOT_ALLOWED", "message": "no"})).submit_tx(MFR, "RegisterProduct", [])
    assert e.value.code == "ERR_ROLE_NOT_ALLOWED"


def test_get_history_uses_the_callers_identity():
    seen = {}

    def handler(request):
        seen.update(path=request.url.path, org=request.headers["x-fabric-org"])
        return httpx.Response(200, json={"result": {"batchHistory": [], "transfers": []}})

    assert bridge(handler).get_history(Identity("PharmacyMSP", "pharmacy"), "B1") == {"batchHistory": [], "transfers": []}
    assert seen == {"path": "/v1/batches/B1/history", "org": "pharmacy"}


def test_submit_tx_posts_the_arguments_as_the_callers_role():
    seen = {}

    def handler(request):
        seen.update(path=request.url.path, org=request.headers["x-fabric-org"], body=json.loads(request.content))
        return httpx.Response(200, json={"result": {"ok": True}})

    out = bridge(handler).submit_tx(MFR, "RegisterProduct", ["r", "P1", "n", "s", "f", ""])
    assert out == {"ok": True}
    assert seen == {"path": "/v1/tx/RegisterProduct", "org": "manufacturer", "body": {"args": ["r", "P1", "n", "s", "f", ""]}}


def test_listings_use_the_callers_identity():
    paths = []

    def handler(request):
        paths.append((request.url.path, request.headers["x-fabric-org"]))
        return httpx.Response(200, json={"result": [{"batchId": "B1"}]})

    b = bridge(handler)
    assert b.list_holdings(MFR) == [{"batchId": "B1"}]
    assert b.list_incoming(Identity("WholesalerMSP", "wholesaler")) == [{"batchId": "B1"}]
    assert paths == [("/v1/holdings", "manufacturer"), ("/v1/incoming", "wholesaler")]


def test_submit_tx_maps_chaincode_rejections():
    with pytest.raises(LedgerRejection) as e:
        bridge(reply(409, {"code": "ERR_ROLE_NOT_ALLOWED", "message": "no"})).submit_tx(MFR, "RegisterProduct", [])
    assert e.value.code == "ERR_ROLE_NOT_ALLOWED"


def test_get_history_uses_the_callers_identity():
    seen = {}

    def handler(request):
        seen.update(path=request.url.path, org=request.headers["x-fabric-org"])
        return httpx.Response(200, json={"result": {"batchHistory": [], "transfers": []}})

    assert bridge(handler).get_history(Identity("PharmacyMSP", "pharmacy"), "B1") == {"batchHistory": [], "transfers": []}
    assert seen == {"path": "/v1/batches/B1/history", "org": "pharmacy"}
