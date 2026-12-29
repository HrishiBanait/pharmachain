"""Serialized packs and QR verification (decision D2/D8).

A serial id is 128 random bits (26 base32 characters). The QR code encodes a URL containing it: an identifier, never a
credential. Only HMAC-SHA256(pepper, serial id) is stored, so a database leak does not reveal usable ids. Every scan
through the public endpoint is counted atomically; a repeat scan marks the pack as a POSSIBLE copy (a flag for
investigation, not proof). Repeat scans are also recorded on the ledger (FlagDuplicateScan, auditor service identity),
best effort: a failure is kept pending (onchain_scan_count < scan_count) and retried by the next sync."""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import logging
import re
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Column, Integer, String, Table, case, func, insert, select, update

from .bridge import BridgeError, BridgeUnavailable, Identity, LedgerRejection
from .db import metadata

log = logging.getLogger("pharmachain")

serials = Table(
    "serials", metadata,
    Column("serial_hash", String(64), primary_key=True),
    Column("batch_id", String(64), nullable=False, index=True),
    Column("created_by", String(64), nullable=False),
    Column("created_ts", String(40), nullable=False),
    Column("first_scan_ts", String(40), nullable=True),
    Column("last_scan_ts", String(40), nullable=True),
    Column("scan_count", Integer, nullable=False),
    Column("duplicate_flag", Boolean, nullable=False),
    Column("onchain_scan_count", Integer, nullable=False, server_default="0"),
)

SERIAL_RE = re.compile(r"^[A-Z2-7]{26}$")
BATCH_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
ALREADY_RECORDED = ("ERR_DUPLICATE_REQUEST", "ERR_STALE_SCAN")


def new_serial_id() -> str:
    return base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")


def serial_hash(serial_id: str, pepper: str) -> str:
    return hmac.new(pepper.encode("utf-8"), serial_id.encode("ascii"), hashlib.sha256).hexdigest()


def qr_svg(data: str) -> str:
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class SerialService:
    def __init__(self, engine, pepper: str, base_url: str, clock=_now):
        if len(pepper) < 32:
            raise ValueError("serial pepper must be at least 32 characters")
        self.engine, self.pepper, self.base, self.clock = engine, pepper, base_url.rstrip("/"), clock
        metadata.create_all(engine, tables=[serials])

    def count_for_batch(self, batch_id: str) -> int:
        with self.engine.connect() as c:
            return c.execute(select(func.count()).select_from(serials).where(serials.c.batch_id == batch_id)).scalar_one()

    def issue(self, batch_id: str, count: int, created_by: str) -> list[dict]:
        ids = [new_serial_id() for _ in range(count)]
        out = [{"serial_id": i, "url": f"{self.base}/v/{i}"} for i in ids]
        for o in out:  # build every QR first so a missing library cannot leave unusable rows behind
            o["qr_svg"] = qr_svg(o["url"])
        now = self.clock()
        with self.engine.begin() as c:
            c.execute(insert(serials), [{"serial_hash": serial_hash(i, self.pepper), "batch_id": batch_id, "created_by": created_by,
                                         "created_ts": now, "first_scan_ts": None, "last_scan_ts": None, "scan_count": 0,
                                         "duplicate_flag": False, "onchain_scan_count": 0} for i in ids])
        return out

    def scan(self, serial_id: str):
        """Counts one verification atomically. Returns None for an unknown serial."""
        h, now = serial_hash(serial_id, self.pepper), self.clock()
        with self.engine.begin() as c:
            res = c.execute(update(serials).where(serials.c.serial_hash == h).values(
                scan_count=serials.c.scan_count + 1, first_scan_ts=func.coalesce(serials.c.first_scan_ts, now),
                last_scan_ts=now, duplicate_flag=(serials.c.scan_count + 1) > 1))
            if res.rowcount == 0:
                return None
            row = c.execute(select(serials).where(serials.c.serial_hash == h)).first()
        return {"batch_id": row.batch_id, "scan_count": row.scan_count, "first_scan_ts": row.first_scan_ts}

    def duplicates(self, limit: int = 100) -> list[dict]:
        with self.engine.connect() as c:
            rows = c.execute(select(serials).where(serials.c.duplicate_flag.is_(True)).order_by(serials.c.last_scan_ts.desc()).limit(limit))
            return [{"serial_ref": r.serial_hash[:12], "batch_id": r.batch_id, "scan_count": r.scan_count,
                     "first_scan_ts": r.first_scan_ts, "last_scan_ts": r.last_scan_ts,
                     "recorded_on_chain": r.onchain_scan_count} for r in rows]

    def sync_onchain(self, bridge, limit: int = 50) -> dict:
        """Records pending duplicate flags on the ledger. An answer meaning 'already recorded' counts as recorded."""
        with self.engine.connect() as c:
            pending = c.execute(select(serials).where(serials.c.duplicate_flag.is_(True), serials.c.scan_count > serials.c.onchain_scan_count)
                                .order_by(serials.c.last_scan_ts).limit(limit)).fetchall()
        recorded = failed = 0
        for r in pending:
            try:
                bridge.flag_duplicate_scan(r.batch_id, r.serial_hash, r.scan_count, r.first_scan_ts)
            except LedgerRejection as e:
                if e.code not in ALREADY_RECORDED:
                    failed += 1
                    continue
            except (BridgeUnavailable, BridgeError):
                failed += 1
                continue
            with self.engine.begin() as c:
                c.execute(update(serials).where(serials.c.serial_hash == r.serial_hash).values(
                    onchain_scan_count=case((serials.c.onchain_scan_count < r.scan_count, r.scan_count), else_=serials.c.onchain_scan_count)))
            recorded += 1
        return {"recorded": recorded, "failed": failed}


def _background_sync(svc: SerialService, bridge) -> None:
    try:
        svc.sync_onchain(bridge, limit=20)
    except Exception:  # never let a background failure surface in a public scan
        log.exception("on-chain duplicate-scan sync failed")


class IssueBody(BaseModel):
    count: int = Field(ge=1, le=100)


def serial_router(svc: SerialService, bridge, auth) -> APIRouter:
    router = APIRouter()

    def who(request: Request) -> Identity:
        return auth(request)

    @router.post("/batches/{batch_id}/serials")
    def issue(batch_id: str, body: IssueBody, me: Identity = Depends(who)):
        if me.role != "manufacturer":
            raise HTTPException(403, "manufacturer role required")
        if not BATCH_RE.match(batch_id):
            raise HTTPException(400, "malformed batch id")
        try:
            v = bridge.verify_identifier(batch_id)
        except LedgerRejection as e:
            raise HTTPException(404 if e.code == "ERR_NOT_FOUND" else 400, {"code": e.code})
        if v["batch"]["manufacturerOrg"] != me.org:
            raise HTTPException(403, "you are not the manufacturer of this batch")
        if v["batch"]["status"] != "ACTIVE":
            raise HTTPException(409, "the batch is not active")
        if svc.count_for_batch(batch_id) + body.count > int(v["batch"]["initialQty"]):
            raise HTTPException(409, "more serials than the batch quantity")
        return {"batch_id": batch_id, "serials": svc.issue(batch_id, body.count, me.org)}

    @router.get("/v/{serial_id}")
    def scan(serial_id: str, tasks: BackgroundTasks):
        """Public. The QR code of a pack resolves here."""
        res = svc.scan(serial_id) if SERIAL_RE.match(serial_id) else None
        if res is None:
            raise HTTPException(404, {"registered": False})
        n = res["scan_count"]
        out = {"registered": True, "scan_count": n, "first_scan_ts": res["first_scan_ts"], "possible_copy": n > 1,
               "message": "First verification of this pack." if n == 1 else
               f"This pack was already verified {n - 1} time(s) before, first on {res['first_scan_ts']}. "
               "This can mean a copied code: check the physical pack."}
        try:
            v = bridge.verify_identifier(res["batch_id"])
            out["batch"] = {k: v["batch"].get(k) for k in ("batchId", "status", "expiryDate")}
            out["product"] = {k: v["product"].get(k) for k in ("medicineName", "strength", "dosageForm")}
            out["expired"] = v.get("expiredAtTxTime", False)
        except (LedgerRejection, BridgeUnavailable):
            out["ledger"] = "unavailable"  # the scan is still counted
        if n > 1:
            tasks.add_task(_background_sync, svc, bridge)
        return out

    @router.get("/serials/duplicates")
    def duplicates(me: Identity = Depends(who)):
        if me.role != "auditor":
            raise HTTPException(403, "auditor role required")
        return svc.duplicates()

    @router.post("/serials/sync")
    def sync(me: Identity = Depends(who)):
        if me.role != "auditor":
            raise HTTPException(403, "auditor role required")
        return svc.sync_onchain(bridge, limit=100)

    return router
