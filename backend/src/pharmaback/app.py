"""FastAPI layer. Authentication is injected and DENIES by default; there is no built-in login yet."""
from __future__ import annotations

from typing import Callable, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from .bridge import BridgeUnavailable, Identity, LedgerRejection
from .db import risk_assessments as RA
from .service import Deps, TransferRequest, review_assessment, submit_transfer

AuthFn = Callable[[Request], Identity]


def deny_all(request: Request) -> Identity:
    raise HTTPException(503, "authentication is not configured")


class DevHeaderAuth:
    """DEVELOPMENT ONLY: trusts X-Org / X-Role headers. Never use outside local tests."""

    def __call__(self, request: Request) -> Identity:
        org, role = request.headers.get("X-Org"), request.headers.get("X-Role")
        if not org or not role:
            raise HTTPException(401, "missing identity")
        return Identity(org, role)


class ReviewBody(BaseModel):
    decision: Literal["CLEARED", "ESCALATED"]
    note: str = Field(default="", max_length=1000)


def create_app(deps: Deps, auth: AuthFn = deny_all) -> FastAPI:
    app = FastAPI(title="PharmaChain backend", version="0.1.0")

    def who(request: Request) -> Identity:
        return auth(request)

    def auditor(me: Identity = Depends(who)) -> Identity:
        if me.role != "auditor":
            raise HTTPException(403, "auditor role required")
        return me

    @app.exception_handler(BridgeUnavailable)
    async def bridge_unavailable(request: Request, exc: BridgeUnavailable):
        # The request may or may not have reached the ledger; the stored assessment stays PENDING for reconciliation.
        return JSONResponse(status_code=503, content={"detail": "ledger unavailable, retry later"}, headers={"Retry-After": "2"})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/transfers")
    def post_transfer(req: TransferRequest, me: Identity = Depends(who)):
        try:
            return submit_transfer(deps, me, req)
        except LedgerRejection as e:
            raise HTTPException(409, {"code": e.code, "message": e.message})

    @app.get("/verify/{batch_id}")
    def verify_public(batch_id: str):
        """Public tier: registration, product, status, expiry and whether any transfer is flagged. No custody details."""
        try:
            v = deps.bridge.verify_identifier(batch_id)
        except LedgerRejection as e:
            if e.code == "ERR_NOT_FOUND":
                raise HTTPException(404, {"registered": False, "code": e.code})
            raise HTTPException(400, {"code": e.code, "message": e.message})
        return {"registered": True, "product": {k: v["product"].get(k) for k in ("medicineName", "strength", "dosageForm")},
                "batch": {k: v["batch"].get(k) for k in ("batchId", "status", "expiryDate")},
                "expired": v.get("expiredAtTxTime", False), "has_flagged_transfers": bool(v.get("flaggedTransfers"))}

    @app.get("/verify/{batch_id}/full")
    def verify_full(batch_id: str, me: Identity = Depends(who)):
        """Authorized tier: adds custody and flagged transfer ids."""
        try:
            return deps.bridge.verify_identifier(batch_id)
        except LedgerRejection as e:
            raise HTTPException(404 if e.code == "ERR_NOT_FOUND" else 400, {"code": e.code, "message": e.message})

    @app.get("/audit/rejected")
    def audit_rejected(limit: int = 100, offset: int = 0, _: Identity = Depends(auditor)):
        v = deps.audit.verify()
        return {"chain_ok": v.ok, "chain_reason": v.reason, "rows": deps.audit.rows(min(limit, 500), max(offset, 0))}

    @app.get("/assessments/pending")
    def pending(_: Identity = Depends(auditor)):
        with deps.engine.connect() as c:
            rows = c.execute(select(RA).where(RA.c.review_status == "PENDING_REVIEW").order_by(RA.c.created_ts))
            return [dict(r._mapping) for r in rows]

    @app.post("/assessments/{assessment_id}/review")
    def review(assessment_id: str, body: ReviewBody, me: Identity = Depends(auditor)):
        try:
            return review_assessment(deps, me, assessment_id, body.decision, body.note)
        except KeyError:
            raise HTTPException(404, "assessment not found")
        except ValueError as e:
            raise HTTPException(409, str(e))

    return app
