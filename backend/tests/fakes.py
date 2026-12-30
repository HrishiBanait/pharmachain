"""Test doubles. FakeBridge mimics the chaincode's JSON shapes and a few of its rules."""
from __future__ import annotations

from pharmaback.bridge import Identity, LedgerRejection


class FakeBridge:
    def __init__(self):
        self.batches, self.holdings, self.requests, self.transfers = {}, {}, set(), {}
        self.flags, self.flag_error = [], None
        self.tx_calls, self.tx_error = [], None
        self.history_error = None
        self.calls = 0

    def add_batch(self, batch_id, mfr, initial_qty, expiry="2027-12-31"):
        self.batches[batch_id] = {"batchId": batch_id, "initialQty": initial_qty, "expiryDate": expiry, "status": "ACTIVE",
                                  "manufacturerOrg": mfr}
        self.holdings[(batch_id, mfr)] = initial_qty

    def verify_identifier(self, batch_id):
        if batch_id not in self.batches:
            raise LedgerRejection("ERR_NOT_FOUND", f"batch {batch_id} is not registered")
        custody = [{"batchId": b, "org": o, "availableQty": q, "inTransitOutQty": 0} for (b, o), q in self.holdings.items() if b == batch_id]
        return {"registered": True, "product": {"medicineName": "Paracetamol", "strength": "500mg", "dosageForm": "tablet"},
                "batch": dict(self.batches[batch_id]), "expiredAtTxTime": False, "custody": custody,
                "pendingTransfers": len(self.transfers),
                "flaggedTransfers": [t["transferId"] for t in self.transfers.values() if t["flagged"]]}

    def flag_duplicate_scan(self, batch_id, serial_hash, scan_count, first_scan_ts):
        if self.flag_error is not None:
            raise self.flag_error
        self.flags.append({"batch_id": batch_id, "serial_hash": serial_hash, "scan_count": scan_count, "first_scan_ts": first_scan_ts})
        return {"ok": True}

    def submit_tx(self, caller, function, args):
        self.tx_calls.append((caller, function, list(args)))
        if self.tx_error is not None:
            raise self.tx_error
        return {"ok": True, "function": function}

    def get_history(self, caller, batch_id):
        if self.history_error is not None:
            raise self.history_error
        if batch_id not in self.batches:
            raise LedgerRejection("ERR_NOT_FOUND", f"batch {batch_id} is not registered")
        return {"batchHistory": [{"txId": "tx1", "timestamp": "2026-12-01T10:00:00Z", "isDelete": False,
                                  "value": {"status": "ACTIVE", "initialQty": self.batches[batch_id]["initialQty"]}}],
                "transfers": [t for t in self.transfers.values() if t["batchId"] == batch_id]}

    def list_holdings(self, caller):
        return [{"batchId": b, "org": o, "availableQty": q, "inTransitOutQty": 0, "damagedQty": 0, "disputedQty": 0,
                 "receivedTotal": 0, "returnedOutTotal": 0} for (b, o), q in sorted(self.holdings.items()) if o == caller.org]

    def list_incoming(self, caller):
        return [t for t in self.transfers.values() if t["toOrg"] == caller.org and t["status"] == "PENDING"]

    def transfer_custody(self, caller: Identity, request_id, t):
        self.calls += 1
        if request_id in self.requests:
            raise LedgerRejection("ERR_DUPLICATE_REQUEST", f"request {request_id} was already processed")
        avail = self.holdings.get((t["batchId"], caller.org), 0)
        if t["qty"] > avail:
            raise LedgerRejection("ERR_INSUFFICIENT_QUANTITY", f"requested {t['qty']}, available {avail}")
        self.requests.add(request_id)
        self.holdings[(t["batchId"], caller.org)] = avail - t["qty"]
        out = {**t, "fromOrg": caller.org, "status": "PENDING", "flagged": t["riskBand"] == "HIGH"}
        self.transfers[t["transferId"]] = out
        return out


class StubScorer:
    """Scores by quantity ratio so tests control the outcome."""
    threshold = 0.5

    def __init__(self, fail=False):
        self.fail, self.seen = fail, []

    def score(self, feats):
        if self.fail:
            raise RuntimeError("ML service down")
        self.seen.append(feats)
        s = min(1.0, feats["qty_ratio"])
        return {"risk_score": s, "predicted_class": "SUSPICIOUS" if s >= self.threshold else "NORMAL",
                "reason_codes": ["QTY_DEVIATION"] if s >= self.threshold else [], "model_version": "stub-0.1", "threshold": self.threshold}


class DictDirectory:
    def __init__(self, roles):
        self.roles = roles

    def role_of(self, org):
        return self.roles.get(org)
