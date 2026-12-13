import hashlib
import json

import pytest
from sqlalchemy import select

from fakes import StubScorer
from pharmaback.audit import canonical
from pharmaback.bridge import Identity, LedgerRejection
from pharmaback.db import risk_assessments as RA, transfer_log as TL
from pharmaback.service import TransferRequest, record_hash, review_assessment, submit_transfer

MFR, WHL, AUD = Identity("MfrOrg", "manufacturer"), Identity("WhlOrg", "wholesaler"), Identity("AudOrg", "auditor")


def req(i, qty, to="WhlOrg", batch="B1"):
    return TransferRequest(request_id=f"req-{i}", transfer_id=f"T{i}", batch_id=batch, to_org=to, qty=qty)


def assessments(d):
    with d.engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(select(RA).order_by(RA.c.assessment_id))]


def test_normal_transfer_is_scored_stored_and_hash_matches_what_the_ledger_received(deps):
    out = submit_transfer(deps, MFR, req(1, 1000))                      # ratio 0.1 -> LOW
    assert out["risk"]["risk_band"] == "LOW" and not out["flagged_for_review"] and out["advisory"] is True
    sent = deps.bridge.transfers["T1"]
    assert sent["riskHash"] == out["risk"]["record_hash"] and sent["modelVersion"] == "stub-0.1"
    row = assessments(deps)[0]
    assert row["outcome"] == "COMMITTED" and row["review_status"] == "NONE"
    assert record_hash(row) == row["record_hash"] == sent["riskHash"]   # stored record re-hashes to the on-ledger hash
    for field, change in (("features", {**row["features"], "qty": row["features"]["qty"] + 1}), ("risk_score", 0.99), ("model_version", "x")):
        assert record_hash({**row, field: change}) != row["record_hash"], field   # any edit to the stored record is detectable
    assert len(deps.audit.rows()) == 0


def test_high_risk_transfer_still_commits_and_is_flagged_for_review(deps):
    out = submit_transfer(deps, MFR, req(1, 9000))                      # ratio 0.9 -> HIGH
    assert out["risk"]["risk_band"] == "HIGH" and out["flagged_for_review"]
    assert deps.bridge.transfers["T1"]["flagged"] is True and deps.bridge.holdings[("B1", "MfrOrg")] == 1000
    assert assessments(deps)[0]["review_status"] == "PENDING_REVIEW"


def test_ledger_rejection_is_audited_assessment_marked_rejected_and_state_not_updated(deps):
    with pytest.raises(LedgerRejection) as e:
        submit_transfer(deps, MFR, req(1, 20000))                       # more than available
    assert e.value.code == "ERR_INSUFFICIENT_QUANTITY"
    rows = deps.audit.rows()
    assert len(rows) == 1 and rows[0]["reason_code"] == "ERR_INSUFFICIENT_QUANTITY" and rows[0]["actor_org"] == "MfrOrg"
    assert assessments(deps)[0]["outcome"] == "REJECTED"
    assert deps.audit.verify().ok
    with deps.engine.connect() as c:
        assert c.execute(select(TL)).first() is None                    # rejected attempts never enter the feature history
    probe = deps.state.features({"ts": deps.clock(), "from_org": "MfrOrg", "to_org": "WhlOrg", "batch_id": "B1", "qty": 1,
                                 "available_before": 10000, "initial_qty": 10000, "expiry_date": "2027-12-31",
                                 "from_role": "manufacturer", "to_role": "wholesaler"})
    assert probe["pair_novel"] == 1 and probe["sender_tx_60m"] == 0     # the rejected attempt left no trace in live state


def test_unknown_batch_and_replayed_request_are_audited(deps):
    with pytest.raises(LedgerRejection) as e:
        submit_transfer(deps, MFR, req(1, 10, batch="NOPE"))
    assert e.value.code == "ERR_NOT_FOUND"
    submit_transfer(deps, MFR, req(2, 10))
    with pytest.raises(LedgerRejection) as e2:
        submit_transfer(deps, MFR, req(2, 10))
    assert e2.value.code == "ERR_DUPLICATE_REQUEST"
    assert [r["reason_code"] for r in deps.audit.rows()] == ["ERR_NOT_FOUND", "ERR_DUPLICATE_REQUEST"]
    assert [r["seq"] for r in deps.audit.rows()] == [1, 2]


def test_ml_failure_never_blocks_the_transfer(deps):
    deps.scorer = StubScorer(fail=True)
    out = submit_transfer(deps, MFR, req(1, 500))
    assert out["risk"]["model_version"] == "UNAVAILABLE" and out["risk"]["risk_band"] == "" and not out["flagged_for_review"]
    assert "T1" in deps.bridge.transfers


def test_unregistered_recipient_is_not_scored_and_ledger_decides(deps):
    deps.bridge.transfer_custody = lambda c, r, t: (_ for _ in ()).throw(LedgerRejection("ERR_NOT_PARTICIPANT", "unknown"))
    with pytest.raises(LedgerRejection):
        submit_transfer(deps, MFR, req(1, 100, to="GhostOrg"))
    assert deps.scorer.seen == []                                       # directory had no role, so no scoring attempt
    assert deps.audit.rows()[0]["reason_code"] == "ERR_NOT_PARTICIPANT"


def test_sender_without_stock_is_not_scored(deps):
    with pytest.raises(LedgerRejection):
        submit_transfer(deps, WHL, req(1, 10, to="DistOrg"))            # wholesaler holds nothing
    assert deps.scorer.seen == [] and deps.audit.rows()[0]["reason_code"] == "ERR_INSUFFICIENT_QUANTITY"


def test_live_history_changes_later_scores(deps):
    for i in range(1, 8):
        submit_transfer(deps, MFR, req(i, 100))
    last = deps.scorer.seen[-1]
    assert last["has_history"] == 1 and last["sender_tx_60m"] == 6 and last["partial_count_60m"] == 6 and last["pair_novel"] == 0
    assert deps.scorer.seen[0]["pair_novel"] == 1


def test_review_workflow(deps):
    submit_transfer(deps, MFR, req(1, 9000))
    aid = assessments(deps)[0]["assessment_id"]
    with pytest.raises(PermissionError):
        review_assessment(deps, MFR, aid, "CLEARED", "mine")
    assert review_assessment(deps, AUD, aid, "CLEARED", "checked invoices")["review_status"] == "CLEARED"
    with pytest.raises(ValueError):
        review_assessment(deps, AUD, aid, "ESCALATED", "again")
    with pytest.raises(KeyError):
        review_assessment(deps, AUD, "nope", "CLEARED", "")
    row = assessments(deps)[0]
    assert row["reviewer"] == "AudOrg" and row["review_note"] == "checked invoices"


def test_request_validation_rejects_bad_input():
    from pydantic import ValidationError
    for bad in ({"qty": 0}, {"qty": -5}, {"batch_id": "has space"}, {"request_id": ""}, {"type": "SWAP"}):
        with pytest.raises(ValidationError):
            TransferRequest(**{"request_id": "r1", "transfer_id": "T1", "batch_id": "B1", "to_org": "WhlOrg", "qty": 5, **bad})


def test_bridge_outage_leaves_a_pending_assessment_and_no_audit_row(deps):
    def boom(*a, **k):
        raise ConnectionError("gateway unreachable")
    deps.bridge.transfer_custody = boom
    with pytest.raises(ConnectionError):
        submit_transfer(deps, MFR, req(1, 500))
    rows = assessments(deps)
    assert len(rows) == 1 and rows[0]["outcome"] == "PENDING" and rows[0]["review_status"] == "NONE"   # reconcile against the ledger later
    assert deps.audit.rows() == []                                                                      # an outage is not a rejection
    assert deps.state.features({"ts": deps.clock(), "from_org": "MfrOrg", "to_org": "WhlOrg", "batch_id": "B1", "qty": 1,
                                "available_before": 10000, "initial_qty": 10000, "expiry_date": "2027-12-31",
                                "from_role": "manufacturer", "to_role": "wholesaler"})["pair_novel"] == 1
