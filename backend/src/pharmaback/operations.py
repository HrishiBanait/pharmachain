
"""Operational endpoints behind the role dashboards: registration, receiving, status changes, stock and incoming shipments.
Permissions are enforced by the chaincode; the role checks here only give early, clear errors."""
from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .bridge import BridgeUnavailable, Identity, LedgerRejection

ID = r"^[A-Za-z0-9._-]{1,64}$"
REQ = r"^[A-Za-z0-9._-]{1,128}$"
DATE = r"^\d{4}-\d{2}-\d{2}$"
HOLDERS = ("manufacturer", "wholesaler", "distributor", "pharmacy")


def ledger_status(code: str) -> int:
    if code == "ERR_NOT_FOUND":
        return 404
    if code in {
        "ERR_ROLE_NOT_ALLOWED",
        "ERR_NOT_PARTICIPANT",
        "ERR_CALLER_NOT_ACTIVE",
    }:
        return 403
    return 409


class ProductBody(BaseModel):
    request_id: str = Field(pattern=REQ)
    product_id: str = Field(pattern=ID)
    name: str = Field(min_length=1, max_length=120)
    strength: str = Field(min_length=1, max_length=40)
    dosage_form: str = Field(min_length=1, max_length=40)
    approved_ref: str = Field(default="", max_length=64)


class BatchBody(BaseModel):
    request_id: str = Field(pattern=REQ)
    batch_id: str = Field(pattern=ID)
    product_id: str = Field(pattern=ID)
    mfg_date: str = Field(pattern=DATE)
    expiry_date: str = Field(pattern=DATE)
    initial_qty: int = Field(gt=0, le=10**9)
    doc_hash: str = Field(default="", pattern=r"^([0-9a-fA-F]{64})?$")


class ReceiveBody(BaseModel):
    request_id: str = Field(pattern=REQ)
    transfer_id: str = Field(pattern=ID)
    received_qty: int = Field(ge=0, le=10**9)


class StatusBody(BaseModel):
    request_id: str = Field(pattern=REQ)
    status: Literal["ACTIVE", "QUARANTINED", "RECALLED", "EXPIRED"]
    reason: str = Field(default="", max_length=500)


class DamagedBody(BaseModel):
    request_id: str = Field(pattern=REQ)
    qty: int = Field(gt=0, le=10**9)


def operations_router(bridge, auth) -> APIRouter:
    router = APIRouter()

    def who(request: Request) -> Identity:
        return auth(request)

    def need(me: Identity, *roles: str) -> None:
        if me.role not in roles:
            raise HTTPException(403, f"requires one of: {', '.join(roles)}")

    def fail(e: LedgerRejection):
        raise HTTPException(
            ledger_status(e.code),
            {"code": e.code, "message": e.message},
        )

    def submit(me: Identity, fn: str, args: list[str]):
        try:
            return bridge.submit_tx(me, fn, args)
        except LedgerRejection as e:
            fail(e)

    @router.post("/products")
    def register_product(b: ProductBody, me: Identity = Depends(who)):
        need(me, "manufacturer")
        return submit(me, "RegisterProduct", [b.request_id, b.product_id, b.name, b.strength, b.dosage_form, b.approved_ref])

    @router.post("/batches")
    def register_batch(b: BatchBody, me: Identity = Depends(who)):
        need(me, "manufacturer")
        return submit(me, "RegisterBatch", [b.request_id, b.batch_id, b.product_id, b.mfg_date, b.expiry_date, b.doc_hash, str(b.initial_qty)])

    @router.post("/batches/{batch_id}/receive")
    def receive(batch_id: str, b: ReceiveBody, me: Identity = Depends(who)):
        need(me, *HOLDERS)
        return submit(me, "ReceiveShipment", [b.request_id, batch_id, b.transfer_id, str(b.received_qty)])

    @router.post("/batches/{batch_id}/status")
    def set_status(batch_id: str, b: StatusBody, me: Identity = Depends(who)):
        return submit(me, "UpdateStatus", [b.request_id, batch_id, b.status, b.reason])

    @router.post("/batches/{batch_id}/damaged")
    def damaged(batch_id: str, b: DamagedBody, me: Identity = Depends(who)):
        need(me, *HOLDERS)
        return submit(me, "ReportDamaged", [b.request_id, batch_id, str(b.qty)])

    @router.get("/batches/{batch_id}/history")
    def batch_history(batch_id: str, me: Identity = Depends(who)):
        if not re.fullmatch(ID, batch_id):
            raise HTTPException(422, "invalid batch ID")
        try:
            return bridge.get_history(me, batch_id)
        except LedgerRejection as e:
            fail(e)

    @router.get("/inventory")
    def inventory(me: Identity = Depends(who)):
        need(me, *HOLDERS)
        try:
            holdings = bridge.list_holdings(me)
        except LedgerRejection as e:
            fail(e)
        out = []
        for h in holdings[:100]:
            item = dict(h)
            try:  # enrich with product and batch details; the listing still works if this fails
                v = bridge.verify_identifier(h["batchId"])
                item["product"] = {k: v["product"].get(k) for k in ("medicineName", "strength", "dosageForm")}
                item["batch"] = {k: v["batch"].get(k) for k in ("status", "expiryDate")}
            except (LedgerRejection, BridgeUnavailable):
                pass
            out.append(item)
        return out

    @router.get("/incoming")
    def incoming(me: Identity = Depends(who)):
        need(me, *HOLDERS)
        try:
            return bridge.list_incoming(me)
        except LedgerRejection as e:
            fail(e)

    return router