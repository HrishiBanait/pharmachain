"""Central-database ledger used by benchmark configurations A and C. It implements the same business rules, error codes, JSON shapes and
argument order as the Fabric chaincode (the shared conformance vectors check this), but on a plain SQL database with no consensus,
no endorsement and no tamper-evident history. It exposes the same methods as the bridge client, so the backend service runs on it unchanged.

Races are handled without locks or savepoints: conditional UPDATEs (WHERE available >= qty, WHERE status = 'PENDING') and primary-key
violations decide the winner, which behaves the same on SQLite and PostgreSQL.
Where several rules apply to one request, this ledger checks them in the order documented in the comments; the conformance vectors only
pin the order where it is observable (a wrong route is reported before an insufficient quantity)."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Callable

from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table, Text, insert, select, update
from sqlalchemy.exc import IntegrityError

from pharmaback.bridge import Identity, LedgerRejection

metadata = MetaData()
participants = Table("sl_participants", metadata, Column("org", String(64), primary_key=True),
                     Column("role", String(32), nullable=False), Column("status", String(16), nullable=False))
products = Table("sl_products", metadata, Column("product_id", String(64), primary_key=True), Column("name", String(120), nullable=False),
                 Column("strength", String(40), nullable=False), Column("dosage_form", String(40), nullable=False),
                 Column("manufacturer_org", String(64), nullable=False))
batches = Table("sl_batches", metadata, Column("batch_id", String(64), primary_key=True), Column("product_id", String(64), nullable=False),
                Column("manufacturer_org", String(64), nullable=False), Column("mfg_date", String(10), nullable=False),
                Column("expiry_date", String(10), nullable=False), Column("initial_qty", Integer, nullable=False),
                Column("status", String(16), nullable=False), Column("status_reason", Text, nullable=False), Column("doc_hash", String(64), nullable=False))
holdings = Table("sl_holdings", metadata, Column("batch_id", String(64), primary_key=True), Column("org", String(64), primary_key=True),
                 Column("available", Integer, nullable=False), Column("in_transit_out", Integer, nullable=False), Column("damaged", Integer, nullable=False),
                 Column("disputed", Integer, nullable=False), Column("received_total", Integer, nullable=False), Column("returned_out_total", Integer, nullable=False))
transfers = Table("sl_transfers", metadata, Column("batch_id", String(64), primary_key=True), Column("transfer_id", String(64), primary_key=True),
                  Column("from_org", String(64), nullable=False), Column("to_org", String(64), nullable=False), Column("type", String(8), nullable=False),
                  Column("qty", Integer, nullable=False), Column("shipment_ref", String(128), nullable=False), Column("status", String(16), nullable=False),
                  Column("request_id", String(128), nullable=False), Column("risk_assessment_id", String(64), nullable=False),
                  Column("risk_hash", String(64), nullable=False), Column("model_version", String(64), nullable=False),
                  Column("risk_band", String(8), nullable=False), Column("flagged", Boolean, nullable=False), Column("created_ts", String(40), nullable=False),
                  Column("received_qty", Integer, nullable=False), Column("received_ts", String(40), nullable=True))
requests = Table("sl_requests", metadata, Column("request_id", String(128), primary_key=True))

ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
REQ_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HOLDERS = ("manufacturer", "wholesaler", "distributor", "pharmacy")
ALL_ROLES = HOLDERS + ("auditor",)
FORWARD = {("manufacturer", "wholesaler"), ("manufacturer", "distributor"), ("wholesaler", "distributor"), ("distributor", "pharmacy")}
ROUTES = {"FORWARD": FORWARD, "RETURN": {(b, a) for a, b in FORWARD}}
TRANSITIONS = {("ACTIVE", "QUARANTINED"), ("ACTIVE", "RECALLED"), ("QUARANTINED", "RECALLED"), ("QUARANTINED", "ACTIVE"),
               ("ACTIVE", "EXPIRED"), ("QUARANTINED", "EXPIRED")}
ARG_COUNTS = {"RegisterProduct": 6, "RegisterBatch": 7, "ReceiveShipment": 4, "UpdateStatus": 4, "ReportDamaged": 3}


def fail(code: str, message: str = "") -> None:
    raise LedgerRejection(code, message or code)


def _int(x) -> int:
    try:
        return int(x)
    except (TypeError, ValueError):
        fail("ERR_INVALID_INPUT", "a numeric argument is not a whole number")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso(ts: datetime) -> str:
    return ts.replace(microsecond=0).isoformat() + "Z"


def _date(s: str) -> date:
    if not isinstance(s, str) or not DATE_RE.match(s):
        fail("ERR_INVALID_DATES", f"date {s!r} must be YYYY-MM-DD")
    try:
        return date.fromisoformat(s)
    except ValueError:
        fail("ERR_INVALID_DATES", f"date {s!r} is not a real date")


class SqlLedger:
    def __init__(self, engine, clock: Callable[[], datetime] | None = None):
        self.engine, self.clock = engine, clock or _utc_now
        metadata.create_all(engine)

    # ------------------------------------------------------------------ setup (not rule-checked)
    def register_participant(self, org: str, role: str, status: str = "ACTIVE") -> None:
        with self.engine.begin() as c:
            if c.execute(update(participants).where(participants.c.org == org).values(role=role, status=status)).rowcount == 0:
                c.execute(insert(participants).values(org=org, role=role, status=status))

    # ------------------------------------------------------------------ shared checks
    def _auth(self, c, who: Identity, allowed):
        if not who.org or not who.role:
            fail("ERR_NOT_PARTICIPANT", "caller identity is incomplete")
        p = c.execute(select(participants).where(participants.c.org == who.org)).first()
        if p is None:
            fail("ERR_NOT_PARTICIPANT", f"organization {who.org} is not registered")
        if p.role != who.role or who.role not in allowed:
            fail("ERR_ROLE_NOT_ALLOWED", f"role {who.role} may not perform this operation")
        if p.status != "ACTIVE":
            fail("ERR_CALLER_NOT_ACTIVE", f"participant {who.org} is {p.status}")
        return p

    @staticmethod
    def _valid_id(name: str, v) -> None:
        if not isinstance(v, str) or not ID_RE.match(v):
            fail("ERR_INVALID_INPUT", f"{name} must match [A-Za-z0-9._-]{{1,64}}")

    @staticmethod
    def _use_request(c, request_id) -> None:
        if not isinstance(request_id, str) or not REQ_RE.match(request_id):
            fail("ERR_INVALID_INPUT", "requestId must match [A-Za-z0-9._-]{1,128}")
        if c.execute(select(requests.c.request_id).where(requests.c.request_id == request_id)).first() is not None:
            fail("ERR_DUPLICATE_REQUEST", f"request {request_id} was already processed")
        try:
            c.execute(insert(requests).values(request_id=request_id))
        except IntegrityError:  # a concurrent identical request won the race
            fail("ERR_DUPLICATE_REQUEST", f"request {request_id} was already processed")

    @staticmethod
    def _batch(c, batch_id):
        b = c.execute(select(batches).where(batches.c.batch_id == batch_id)).first()
        if b is None:
            fail("ERR_NOT_FOUND", f"batch {batch_id} is not registered")
        return b

    @staticmethod
    def _expired(now: datetime, batch) -> bool:
        return now.date() >= date.fromisoformat(batch.expiry_date)

    @staticmethod
    def _ensure_holding(c, batch_id: str, org: str) -> None:
        vals = dict(batch_id=batch_id, org=org, available=0, in_transit_out=0, damaged=0, disputed=0, received_total=0, returned_out_total=0)
        d = c.dialect.name
        if d == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as dialect_insert
            c.execute(dialect_insert(holdings).values(**vals).on_conflict_do_nothing())
        elif d == "sqlite":
            from sqlalchemy.dialects.sqlite import insert as dialect_insert
            c.execute(dialect_insert(holdings).values(**vals).on_conflict_do_nothing())
        elif c.execute(select(holdings.c.org).where(holdings.c.batch_id == batch_id, holdings.c.org == org)).first() is None:
            c.execute(insert(holdings).values(**vals))

    @staticmethod
    def _held(c, batch_id: str, org: str) -> int:
        v = c.execute(select(holdings.c.available).where(holdings.c.batch_id == batch_id, holdings.c.org == org)).scalar()
        return 0 if v is None else v

    # ------------------------------------------------------------------ registration
    def register_product(self, caller, request_id, product_id, name, strength, dosage_form, approved_ref=""):
        with self.engine.begin() as c:
            self._auth(c, caller, ("manufacturer",))
            self._valid_id("productId", product_id)
            if not name or not strength or not dosage_form:
                fail("ERR_INVALID_INPUT", "medicineName, strength and dosageForm are required")
            self._use_request(c, request_id)
            try:
                c.execute(insert(products).values(product_id=product_id, name=name, strength=strength, dosage_form=dosage_form, manufacturer_org=caller.org))
            except IntegrityError:
                fail("ERR_ALREADY_EXISTS", f"product {product_id} already exists")
            return {"productId": product_id, "medicineName": name, "strength": strength, "dosageForm": dosage_form, "manufacturerOrg": caller.org}

    def register_batch(self, caller, request_id, batch_id, product_id, mfg_date, expiry_date, doc_hash, initial_qty):
        with self.engine.begin() as c:
            self._auth(c, caller, ("manufacturer",))
            self._valid_id("batchId", batch_id)
            qty = _int(initial_qty)
            if qty <= 0:
                fail("ERR_INVALID_QUANTITY", f"initial quantity must be positive, got {qty}")
            if doc_hash and not HEX_RE.match(doc_hash):
                fail("ERR_INVALID_INPUT", "docHash must be a 64-character hex SHA-256")
            mfg, exp, now = _date(mfg_date), _date(expiry_date), self.clock()
            if exp <= mfg or mfg > now.date():
                fail("ERR_INVALID_DATES", "expiry must be after manufacture, and manufacture must not be in the future")
            if now.date() >= exp:
                fail("ERR_BATCH_EXPIRED", "the batch is already expired")
            self._use_request(c, request_id)
            prod = c.execute(select(products).where(products.c.product_id == product_id)).first()
            if prod is None:
                fail("ERR_NOT_FOUND", f"product {product_id} is not registered")
            if prod.manufacturer_org != caller.org:
                fail("ERR_NOT_OWNER", f"product {product_id} belongs to another manufacturer")
            try:
                c.execute(insert(batches).values(batch_id=batch_id, product_id=product_id, manufacturer_org=caller.org, mfg_date=mfg_date,
                                                 expiry_date=expiry_date, initial_qty=qty, status="ACTIVE", status_reason="", doc_hash=doc_hash or ""))
            except IntegrityError:
                fail("ERR_ALREADY_EXISTS", f"batch {batch_id} already exists")
            self._ensure_holding(c, batch_id, caller.org)
            c.execute(update(holdings).where(holdings.c.batch_id == batch_id, holdings.c.org == caller.org).values(available=qty))
            return {"batchId": batch_id, "productId": product_id, "manufacturerOrg": caller.org, "initialQty": qty, "status": "ACTIVE"}

    # ------------------------------------------------------------------ transfers
    def transfer_custody(self, caller: Identity, request_id: str, t: dict) -> dict:
        with self.engine.begin() as c:
            self._auth(c, caller, HOLDERS)
            tid, bid, to = t.get("transferId"), t.get("batchId"), t.get("toOrg")
            for name, v in (("transferId", tid), ("batchId", bid), ("toOrg", to)):
                self._valid_id(name, v)
            typ = t.get("type") or "FORWARD"
            band, rhash, rid = t.get("riskBand", "") or "", t.get("riskHash", "") or "", t.get("riskAssessmentId", "") or ""
            if typ not in ROUTES or band not in ("", "LOW", "MEDIUM", "HIGH") or (rhash and not HEX_RE.match(rhash)) or (rid and not ID_RE.match(rid)) \
                    or len(t.get("modelVersion", "") or "") > 64:
                fail("ERR_INVALID_INPUT" if typ not in ROUTES else "ERR_INVALID_RISK_FIELDS", "invalid transfer type or risk fields")
            self._use_request(c, request_id)
            recipient = c.execute(select(participants).where(participants.c.org == to)).first()
            if recipient is None:
                fail("ERR_NOT_PARTICIPANT", f"recipient {to} is not registered")
            batch = self._batch(c, bid)
            if c.execute(select(transfers.c.transfer_id).where(transfers.c.batch_id == bid, transfers.c.transfer_id == tid)).first() is not None:
                fail("ERR_ALREADY_EXISTS", f"transfer {tid} already exists")
            qty, now = _int(t.get("qty")), self.clock()
            # rule order: recipient credential, positive quantity, route, batch status, expiry, available quantity
            if recipient.status != "ACTIVE":
                fail("ERR_RECIPIENT_NOT_ACTIVE", f"recipient {to} is {recipient.status}")
            if qty <= 0:
                fail("ERR_INVALID_QUANTITY", f"quantity must be positive, got {qty}")
            if (caller.role, recipient.role) not in ROUTES[typ]:
                fail("ERR_INVALID_ROUTE", f"{typ} transfer {caller.role} -> {recipient.role} is not allowed")
            if batch.status != "ACTIVE":
                fail("ERR_BATCH_NOT_ACTIVE", f"batch is {batch.status}")
            if self._expired(now, batch):
                fail("ERR_BATCH_EXPIRED", "the batch is expired")
            available = self._held(c, bid, caller.org)
            if qty > available:
                fail("ERR_INSUFFICIENT_QUANTITY", f"requested {qty}, available {available}")
            ret = qty if typ == "RETURN" else 0
            got = c.execute(update(holdings).where(holdings.c.batch_id == bid, holdings.c.org == caller.org, holdings.c.available >= qty).values(
                available=holdings.c.available - qty, in_transit_out=holdings.c.in_transit_out + qty,
                returned_out_total=holdings.c.returned_out_total + ret)).rowcount
            if got != 1:  # another request took the stock between the check and the update
                fail("ERR_INSUFFICIENT_QUANTITY", "the available quantity changed concurrently")
            row = dict(batch_id=bid, transfer_id=tid, from_org=caller.org, to_org=to, type=typ, qty=qty, shipment_ref=t.get("shipmentRef", "") or "",
                       status="PENDING", request_id=request_id, risk_assessment_id=rid, risk_hash=rhash, model_version=t.get("modelVersion", "") or "",
                       risk_band=band, flagged=band == "HIGH", created_ts=_iso(now), received_qty=0, received_ts=None)
            try:
                c.execute(insert(transfers).values(**row))
            except IntegrityError:
                fail("ERR_ALREADY_EXISTS", f"transfer {tid} already exists")
            return _transfer_json(row)

    def receive_shipment(self, caller, request_id, batch_id, transfer_id, received_qty):
        with self.engine.begin() as c:
            self._auth(c, caller, HOLDERS)
            self._valid_id("batchId", batch_id)
            self._valid_id("transferId", transfer_id)
            self._use_request(c, request_id)
            tr = c.execute(select(transfers).where(transfers.c.batch_id == batch_id, transfers.c.transfer_id == transfer_id)).first()
            if tr is None:
                fail("ERR_NOT_FOUND", f"transfer {transfer_id} not found for batch {batch_id}")
            batch, got, now = self._batch(c, batch_id), _int(received_qty), self.clock()
            # rule order: recipient, pending, received range, batch status, expiry
            if caller.org != tr.to_org:
                fail("ERR_NOT_RECIPIENT", "the caller is not the addressed recipient")
            if tr.status != "PENDING":
                fail("ERR_TRANSFER_NOT_PENDING", f"transfer is {tr.status}")
            if got < 0 or got > tr.qty:
                fail("ERR_RECEIVED_EXCEEDS_SENT", f"received {got} of {tr.qty} shipped")
            if batch.status != "ACTIVE":
                fail("ERR_BATCH_NOT_ACTIVE", f"batch is {batch.status}")
            if self._expired(now, batch):
                fail("ERR_BATCH_EXPIRED", "the batch is expired")
            status = "RECEIVED" if got == tr.qty else "DISCREPANCY"
            claimed = c.execute(update(transfers).where(transfers.c.batch_id == batch_id, transfers.c.transfer_id == transfer_id,
                                                        transfers.c.status == "PENDING").values(status=status, received_qty=got, received_ts=_iso(now))).rowcount
            if claimed != 1:  # a concurrent receipt won
                fail("ERR_TRANSFER_NOT_PENDING", "transfer is no longer pending")
            self._ensure_holding(c, batch_id, tr.to_org)
            deltas = {tr.from_org: dict(in_transit_out=holdings.c.in_transit_out - tr.qty, disputed=holdings.c.disputed + (tr.qty - got)),
                      tr.to_org: dict(available=holdings.c.available + got, received_total=holdings.c.received_total + got)}
            for org in sorted(deltas):  # a fixed update order keeps two crossing receipts from deadlocking on PostgreSQL
                c.execute(update(holdings).where(holdings.c.batch_id == batch_id, holdings.c.org == org).values(**deltas[org]))
            out = c.execute(select(transfers).where(transfers.c.batch_id == batch_id, transfers.c.transfer_id == transfer_id)).first()
            return _transfer_json(dict(out._mapping))

    # ------------------------------------------------------------------ lifecycle and stock
    def update_status(self, caller, request_id, batch_id, new_status, reason):
        with self.engine.begin() as c:
            self._auth(c, caller, ALL_ROLES)
            self._valid_id("batchId", batch_id)
            self._use_request(c, request_id)
            batch = self._batch(c, batch_id)
            if caller.role == "manufacturer" and batch.manufacturer_org != caller.org:
                fail("ERR_NOT_OWNER", f"batch {batch_id} belongs to another manufacturer")
            # rule order: valid transition, role, reason, expiry
            if (batch.status, new_status) not in TRANSITIONS:
                fail("ERR_INVALID_TRANSITION", f"{batch.status} -> {new_status} is not allowed")
            allowed = {"QUARANTINED": ("manufacturer", "auditor"), "RECALLED": ("manufacturer", "auditor"), "ACTIVE": ("auditor",), "EXPIRED": ALL_ROLES}[new_status]
            if caller.role not in allowed:
                fail("ERR_ROLE_NOT_ALLOWED", f"role {caller.role} may not set status {new_status}")
            if new_status != "EXPIRED" and not (reason or "").strip():
                fail("ERR_REASON_REQUIRED", "a reason is required")
            if new_status == "EXPIRED" and not self._expired(self.clock(), batch):
                fail("ERR_NOT_YET_EXPIRED", "the batch has not reached its expiry date")
            if c.execute(update(batches).where(batches.c.batch_id == batch_id, batches.c.status == batch.status).values(
                    status=new_status, status_reason=reason or "")).rowcount != 1:
                fail("ERR_INVALID_TRANSITION", "the batch status changed concurrently")
            return {"batchId": batch_id, "status": new_status, "statusReason": reason or ""}

    def report_damaged(self, caller, request_id, batch_id, qty):
        with self.engine.begin() as c:
            self._auth(c, caller, HOLDERS)
            self._valid_id("batchId", batch_id)
            self._use_request(c, request_id)
            self._batch(c, batch_id)
            n = _int(qty)
            if n <= 0:
                fail("ERR_INVALID_QUANTITY", f"quantity must be positive, got {n}")
            if c.execute(update(holdings).where(holdings.c.batch_id == batch_id, holdings.c.org == caller.org, holdings.c.available >= n).values(
                    available=holdings.c.available - n, damaged=holdings.c.damaged + n)).rowcount != 1:
                fail("ERR_INSUFFICIENT_QUANTITY", f"requested {n}, available {self._held(c, batch_id, caller.org)}")
            return {"batchId": batch_id, "org": caller.org, "damagedQty": n}

    # ------------------------------------------------------------------ bridge-compatible surface
    def submit_tx(self, caller, function: str, args) -> dict:
        a = list(args)
        if function not in ARG_COUNTS:
            raise ValueError(f"SqlLedger does not implement {function}")
        if len(a) != ARG_COUNTS[function]:
            fail("ERR_INVALID_INPUT", f"{function} takes {ARG_COUNTS[function]} arguments, got {len(a)}")
        method = {"RegisterProduct": self.register_product, "RegisterBatch": self.register_batch, "ReceiveShipment": self.receive_shipment,
                  "UpdateStatus": self.update_status, "ReportDamaged": self.report_damaged}[function]
        return method(caller, *a)

    def verify_identifier(self, batch_id: str) -> dict:
        self._valid_id("batchId", batch_id)
        with self.engine.connect() as c:
            b = self._batch(c, batch_id)
            prod = c.execute(select(products).where(products.c.product_id == b.product_id)).first()
            held = c.execute(select(holdings).where(holdings.c.batch_id == batch_id).order_by(holdings.c.org)).fetchall()
            trs = c.execute(select(transfers.c.transfer_id, transfers.c.status, transfers.c.flagged).where(transfers.c.batch_id == batch_id)
                            .order_by(transfers.c.created_ts, transfers.c.transfer_id)).fetchall()
        return {"registered": True,
                "product": {"productId": prod.product_id, "medicineName": prod.name, "strength": prod.strength, "dosageForm": prod.dosage_form,
                            "manufacturerOrg": prod.manufacturer_org},
                "batch": {"batchId": b.batch_id, "productId": b.product_id, "manufacturerOrg": b.manufacturer_org, "mfgDate": b.mfg_date,
                          "expiryDate": b.expiry_date, "initialQty": b.initial_qty, "status": b.status, "statusReason": b.status_reason, "docHash": b.doc_hash},
                "expiredAtTxTime": self._expired(self.clock(), b), "custody": [_holding_json(h) for h in held],
                "pendingTransfers": sum(1 for t in trs if t.status == "PENDING"), "flaggedTransfers": [t.transfer_id for t in trs if t.flagged]}

    def list_holdings(self, caller) -> list:
        with self.engine.connect() as c:
            self._auth(c, caller, HOLDERS)
            rows = c.execute(select(holdings).where(holdings.c.org == caller.org).order_by(holdings.c.batch_id)).fetchall()
        return [_holding_json(r) for r in rows]

    def list_incoming(self, caller) -> list:
        with self.engine.connect() as c:
            self._auth(c, caller, HOLDERS)
            rows = c.execute(select(transfers).where(transfers.c.to_org == caller.org, transfers.c.status == "PENDING")
                             .order_by(transfers.c.created_ts, transfers.c.transfer_id)).fetchall()
        return [_transfer_json(dict(r._mapping)) for r in rows]

    def get_history(self, caller, batch_id: str) -> dict:
        """A plain database keeps no per-record history: only the current batch state and its transfers are available."""
        with self.engine.connect() as c:
            self._auth(c, caller, ALL_ROLES)
            b = self._batch(c, batch_id)
            rows = c.execute(select(transfers).where(transfers.c.batch_id == batch_id).order_by(transfers.c.created_ts, transfers.c.transfer_id)).fetchall()
        return {"batchHistory": [{"txId": "", "timestamp": "", "isDelete": False, "value": {"status": b.status, "initialQty": b.initial_qty,
                                                                                         "expiryDate": b.expiry_date, "manufacturerOrg": b.manufacturer_org}}],
                "transfers": [_transfer_json(dict(r._mapping)) for r in rows]}

    def holding(self, batch_id: str, org: str) -> dict:
        with self.engine.connect() as c:
            h = c.execute(select(holdings).where(holdings.c.batch_id == batch_id, holdings.c.org == org)).first()
        return {"available": 0, "in_transit_out": 0, "damaged": 0, "disputed": 0} if h is None else \
            {"available": h.available, "in_transit_out": h.in_transit_out, "damaged": h.damaged, "disputed": h.disputed}


def _holding_json(h) -> dict:
    return {"batchId": h.batch_id, "org": h.org, "availableQty": h.available, "inTransitOutQty": h.in_transit_out, "damagedQty": h.damaged,
            "disputedQty": h.disputed, "receivedTotal": h.received_total, "returnedOutTotal": h.returned_out_total}


def _transfer_json(r: dict) -> dict:
    return {"transferId": r["transfer_id"], "batchId": r["batch_id"], "fromOrg": r["from_org"], "toOrg": r["to_org"], "type": r["type"], "qty": r["qty"],
            "shipmentRef": r["shipment_ref"], "status": r["status"], "requestId": r["request_id"], "riskAssessmentId": r["risk_assessment_id"],
            "riskHash": r["risk_hash"], "modelVersion": r["model_version"], "riskBand": r["risk_band"], "flagged": r["flagged"],
            "createdTs": r["created_ts"], "receivedQty": r["received_qty"], "receivedTs": r["received_ts"]}
