"""Orchestration of a custody transfer: validate -> live features -> ML score (advisory) -> ledger.

The ML result never decides acceptance. Only the chaincode (via the bridge) can reject a transfer; every
ledger rejection is written to the hash-chained audit log. If ML scoring fails, the transfer still goes
to the ledger and the assessment is recorded as UNAVAILABLE."""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Literal, Protocol

from pydantic import BaseModel, Field
from sqlalchemy import insert, select, update

from .audit import AuditLog, canonical, sha256_hex
from .bridge import Bridge, Identity, LedgerRejection
from .db import metadata, risk_assessments as RA, transfer_log as TL
from .features import OnlineFeatureState

ID = r"^[A-Za-z0-9._-]{1,64}$"


class TransferRequest(BaseModel):
    request_id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,128}$")
    transfer_id: str = Field(pattern=ID)
    batch_id: str = Field(pattern=ID)
    to_org: str = Field(pattern=ID)
    qty: int = Field(gt=0)
    type: Literal["FORWARD", "RETURN"] = "FORWARD"
    shipment_ref: str = Field(default="", max_length=128)


class Scorer(Protocol):
    threshold: float
    def score(self, feats: dict) -> dict: ...


class Directory(Protocol):
    def role_of(self, org: str) -> str | None: ...


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)  # naive UTC, as in the training data


@dataclass
class Deps:
    engine: object
    audit: AuditLog
    bridge: Bridge
    scorer: Scorer
    directory: Directory
    state: OnlineFeatureState = field(default_factory=OnlineFeatureState)
    clock: Callable[[], datetime] = utc_now
    new_id: Callable[[], str] = lambda: "A-" + uuid.uuid4().hex[:16]
    lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self):
        metadata.create_all(self.engine, tables=[RA, TL])


def iso(ts: datetime) -> str:
    return ts.replace(microsecond=0).isoformat() + "Z"


def risk_band(result: dict, threshold: float) -> str:
    if result["predicted_class"] == "SUSPICIOUS":
        return "HIGH"
    return "MEDIUM" if result["risk_score"] >= threshold / 2 else "LOW"


def parse_verification(v: dict, org: str) -> dict:
    """Pick out what feature computation needs from the chaincode's VerifyIdentifier JSON."""
    mine = next((h for h in v.get("custody", []) if h.get("org") == org), None)
    return {"available": int(mine["availableQty"]) if mine else 0,
            "initial_qty": int(v["batch"]["initialQty"]), "expiry_date": v["batch"]["expiryDate"]}


def record_hash(rec: dict) -> str:
    keys = ("assessment_id", "request_id", "transfer_id", "batch_id", "created_ts", "model_version", "risk_score",
            "predicted_class", "risk_band", "reason_codes", "features")
    return sha256_hex(canonical({k: rec[k] for k in keys}))


def submit_transfer(d: Deps, caller: Identity, req: TransferRequest) -> dict:
    # The lock guards only the clock and the live feature history. It is NOT held during ledger calls: holding it there
    # would serialize every transfer and make any concurrency measurement meaningless.
    with d.lock:
        now = d.clock()
    payload = req.model_dump()
    try:
        info = parse_verification(d.bridge.verify_identifier(req.batch_id), caller.org)
    except LedgerRejection as e:
        _audit(d, now, caller, req, payload, e)
        raise

    feats, scored = None, {"risk_score": None, "predicted_class": "UNSCORED", "reason_codes": [],
                           "model_version": "UNAVAILABLE"}
    to_role = d.directory.role_of(req.to_org)
    row = {"ts": now, "from_org": caller.org, "to_org": req.to_org, "batch_id": req.batch_id, "qty": req.qty,
           "available_before": info["available"], "initial_qty": info["initial_qty"], "expiry_date": info["expiry_date"],
           "from_role": caller.role, "to_role": to_role}
    if info["available"] > 0 and to_role is not None:  # otherwise the ledger will reject; nothing meaningful to score
        try:
            with d.lock:
                feats = d.state.features(row)
            scored = d.scorer.score(feats)
        except Exception:  # ML is advisory: never block the transfer because scoring failed
            feats, scored = None, {**scored, "predicted_class": "UNSCORED", "model_version": "UNAVAILABLE"}
    band = risk_band(scored, d.scorer.threshold) if scored["risk_score"] is not None else ""
    rec = {"assessment_id": d.new_id(), "request_id": req.request_id, "transfer_id": req.transfer_id, "batch_id": req.batch_id,
           "created_ts": iso(now), "model_version": scored["model_version"], "risk_score": scored["risk_score"],
           "predicted_class": scored["predicted_class"], "risk_band": band,
           "reason_codes": list(scored["reason_codes"]), "features": feats or {}}
    rec["record_hash"] = record_hash(rec)
    _store(d, rec, "PENDING", "NONE")  # written BEFORE the ledger call, so any hash on the ledger has a stored record

    try:
        transfer = d.bridge.transfer_custody(caller, req.request_id, {
            "transferId": req.transfer_id, "batchId": req.batch_id, "toOrg": req.to_org, "qty": req.qty,
            "type": req.type, "shipmentRef": req.shipment_ref, "riskAssessmentId": rec["assessment_id"],
            "riskHash": rec["record_hash"], "modelVersion": rec["model_version"], "riskBand": band})
    except LedgerRejection as e:
        _finish(d, rec["assessment_id"], "REJECTED", "NONE")
        _audit(d, now, caller, req, payload, e)
        raise
    flagged = band == "HIGH"
    _finish(d, rec["assessment_id"], "COMMITTED", "PENDING_REVIEW" if flagged else "NONE")
    if feats is not None:
        with d.lock:
            d.state.update(row)
        with d.engine.begin() as c:
            c.execute(insert(TL).values(transfer_id=req.transfer_id, ts=iso(now), batch_id=req.batch_id, from_org=caller.org,
                                        to_org=req.to_org, from_role=caller.role, to_role=to_role, qty=req.qty,
                                        available_before=info["available"], initial_qty=info["initial_qty"],
                                        expiry_date=info["expiry_date"]))
    return {"transfer": transfer, "risk": {k: rec[k] for k in ("assessment_id", "risk_band", "risk_score", "predicted_class",
                                                               "reason_codes", "model_version", "record_hash")},
            "flagged_for_review": flagged, "advisory": True}

def _audit(d, now, caller, req, payload, err: LedgerRejection):
    d.audit.append(ts=iso(now), actor_org=caller.org, actor_role=caller.role, action="TransferCustody",
                   request_id=req.request_id, request_payload=payload, reason_code=err.code, detail=err.message[:500])


def _store(d, rec, outcome, review_status):
    with d.engine.begin() as c:
        c.execute(insert(RA).values(**{k: rec[k] for k in rec}, outcome=outcome, review_status=review_status))


def _finish(d, assessment_id, outcome, review_status):
    with d.engine.begin() as c:
        c.execute(update(RA).where(RA.c.assessment_id == assessment_id).values(outcome=outcome, review_status=review_status))


def review_assessment(d: Deps, reviewer: Identity, assessment_id: str, decision: Literal["CLEARED", "ESCALATED"], note: str) -> dict:
    if reviewer.role != "auditor":
        raise PermissionError("only an auditor can review risk assessments")
    with d.engine.begin() as c:
        row = c.execute(select(RA).where(RA.c.assessment_id == assessment_id)).first()
        if row is None:
            raise KeyError(assessment_id)
        if row.review_status != "PENDING_REVIEW":
            raise ValueError(f"assessment is {row.review_status}, not PENDING_REVIEW")
        c.execute(update(RA).where(RA.c.assessment_id == assessment_id).values(
            review_status=decision, reviewer=reviewer.org, reviewed_ts=iso(d.clock()), review_note=note[:1000]))
    return {"assessment_id": assessment_id, "review_status": decision}
