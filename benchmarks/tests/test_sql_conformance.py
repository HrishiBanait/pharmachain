import json
import threading
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select

from benchmarks.sqlledger import SqlLedger, metadata as sl_metadata, batches, holdings
from pharmaback.audit import AuditLog
from pharmaback.bridge import Identity, LedgerRejection
from pharmaback.main import make_engine
from pharmaback.service import Deps, TransferRequest, submit_transfer

VECTORS = json.loads((Path(__file__).resolve().parents[1] / "conformance" / "vectors.json").read_text())
ROLES = VECTORS["participants"]


class Clock:
    def __init__(self):
        self.t = datetime.fromisoformat(VECTORS["start"] + "T10:00:00")

    def now(self):
        return self.t


def who(org):
    return Identity(org, ROLES[org])


def build(tmp_path, preamble=True):
    engine = create_engine(f"sqlite:///{tmp_path}/ledger.db", connect_args={"check_same_thread": False, "timeout": 30})
    clock = Clock()
    ledger = SqlLedger(engine, clock=clock.now)
    for org, role in ROLES.items():
        ledger.register_participant(org, role)
    if preamble:
        counter = [0]
        for s in VECTORS["preamble"]:
            run_step(ledger, clock, s, counter, engine)
    return ledger, engine, clock


def dump(engine):
    with engine.connect() as c:
        return {t.name: sorted(tuple(r) for r in c.execute(select(t))) for t in sl_metadata.sorted_tables}


def assert_conserved(engine):
    with engine.connect() as c:
        for b in c.execute(select(batches)).fetchall():
            total = sum(h.available + h.in_transit_out + h.damaged + h.disputed for h in c.execute(select(holdings).where(holdings.c.batch_id == b.batch_id)))
            assert total == b.initial_qty, f"batch {b.batch_id}: holdings add up to {total}, initial quantity is {b.initial_qty}"
            for h in c.execute(select(holdings).where(holdings.c.batch_id == b.batch_id)):
                assert min(h.available, h.in_transit_out, h.damaged, h.disputed) >= 0


def run_step(ledger, clock, s, counter, engine):
    op = s["op"]
    if op == "advance_days":
        clock.t += timedelta(days=s["days"])
        return
    if op == "check":
        h = ledger.holding(s["batch"], s["org"])
        for key in ("available", "in_transit", "disputed", "damaged"):
            if key in s:
                assert h["in_transit_out" if key == "in_transit" else key] == s[key], f"{key} of {s['org']}/{s['batch']}: {h}"
        return
    counter[0] += 1
    rid = s.get("req") or f"vec-{counter[0]}"
    caller = who(s["by"]) if "by" in s else None
    calls = {
        "register_product": lambda: ledger.register_product(caller, rid, s["product"], "Paracetamol", "500mg", "tablet"),
        "register_batch": lambda: ledger.register_batch(caller, rid, s["batch"], s["product"], s["mfg"], s["exp"], "", s["qty"]),
        "transfer": lambda: ledger.transfer_custody(caller, rid, {"transferId": s["id"], "batchId": s["batch"], "toOrg": s["to"], "qty": s["qty"]}),
        "receive": lambda: ledger.receive_shipment(caller, rid, s["batch"], s["id"], s["qty"]),
        "set_status": lambda: ledger.update_status(
            caller,
            rid,
            s["batch"],
            s["status"],
            s.get("reason", ""),
        ),
        "damaged": lambda: ledger.report_damaged(caller, rid, s["batch"], s["qty"]),
    }
    if "expect" in s:
        before = dump(engine)
        with pytest.raises(LedgerRejection) as e:
            calls[op]()
        assert e.value.code == s["expect"], f"{op} by {s.get('by')}: expected {s['expect']}, got {e.value.code} ({e.value.message})"
        assert dump(engine) == before, "a rejected request must leave no trace"
    else:
        calls[op]()


@pytest.mark.parametrize("scenario", VECTORS["scenarios"], ids=lambda s: s["name"])
def test_shared_vectors(scenario, tmp_path):
    ledger, engine, clock = build(tmp_path)
    counter = [len(VECTORS["preamble"])]
    for i, s in enumerate(scenario["steps"], 1):
        run_step(ledger, clock, s, counter, engine)
        assert_conserved(engine)


def threads(n, fn):
    out, errors = [], []

    def run(i):
        try:
            out.append(fn(i))
        except LedgerRejection as e:
            out.append(e.code)
        except Exception as e:  # a crash must fail the test with a message, not shorten the result list silently
            errors.append(repr(e))
    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join(timeout=60) for t in ts]
    assert not errors, errors
    assert len(out) == n
    return out


def test_concurrent_transfers_never_oversell(tmp_path):
    ledger, engine, _ = build(tmp_path)
    res = threads(20, lambda i: ledger.transfer_custody(who("MfrOrg"), f"c-{i}", {"transferId": f"T{i}", "batchId": "B1", "toOrg": "WhlOrg", "qty": 100}) and "ok")
    assert res.count("ok") == 10 and res.count("ERR_INSUFFICIENT_QUANTITY") == 10
    assert ledger.holding("B1", "MfrOrg") == {"available": 0, "in_transit_out": 1000, "damaged": 0, "disputed": 0}
    assert_conserved(engine)


def test_concurrent_receipts_credit_the_recipient_once(tmp_path):
    ledger, engine, _ = build(tmp_path)
    ledger.transfer_custody(who("MfrOrg"), "r0", {"transferId": "T1", "batchId": "B1", "toOrg": "WhlOrg", "qty": 300})
    res = threads(6, lambda i: ledger.receive_shipment(who("WhlOrg"), f"rc-{i}", "B1", "T1", 300) and "ok")
    assert res.count("ok") == 1 and res.count("ERR_TRANSFER_NOT_PENDING") == 5
    assert ledger.holding("B1", "WhlOrg")["available"] == 300
    assert_conserved(engine)


def test_concurrent_replays_succeed_once(tmp_path):
    ledger, engine, _ = build(tmp_path)
    res = threads(8, lambda i: ledger.transfer_custody(who("MfrOrg"), "same-request", {"transferId": f"T{i}", "batchId": "B1", "toOrg": "WhlOrg", "qty": 100}) and "ok")
    assert res.count("ok") == 1 and res.count("ERR_DUPLICATE_REQUEST") == 7
    assert ledger.holding("B1", "MfrOrg")["available"] == 900


def test_suspended_and_revoked_participants_are_blocked(tmp_path):
    ledger, engine, _ = build(tmp_path)
    ledger.register_participant("WhlOrg", "wholesaler", "REVOKED")
    with pytest.raises(LedgerRejection) as e:
        ledger.transfer_custody(who("MfrOrg"), "a1", {"transferId": "T1", "batchId": "B1", "toOrg": "WhlOrg", "qty": 10})
    assert e.value.code == "ERR_RECIPIENT_NOT_ACTIVE"
    ledger.register_participant("MfrOrg", "manufacturer", "SUSPENDED")
    with pytest.raises(LedgerRejection) as e:
        ledger.transfer_custody(who("MfrOrg"), "a2", {"transferId": "T2", "batchId": "B1", "toOrg": "DistOrg", "qty": 10})
    assert e.value.code == "ERR_CALLER_NOT_ACTIVE"
    assert_conserved(engine)


def test_submit_tx_uses_the_chaincode_argument_order(tmp_path):
    ledger, engine, _ = build(tmp_path, preamble=False)
    m = who("MfrOrg")
    ledger.submit_tx(m, "RegisterProduct", ["r1", "P9", "Aspirin", "100mg", "tablet", ""])
    ledger.submit_tx(m, "RegisterBatch", ["r2", "B9", "P9", "2026-11-01", "2027-12-31", "", "50"])
    ledger.transfer_custody(m, "r3", {"transferId": "T9", "batchId": "B9", "toOrg": "WhlOrg", "qty": 20})
    ledger.submit_tx(who("WhlOrg"), "ReceiveShipment", ["r4", "B9", "T9", "20"])
    ledger.submit_tx(m, "ReportDamaged", ["r5", "B9", "5"])
    ledger.submit_tx(who("AudOrg"), "UpdateStatus", ["r6", "B9", "QUARANTINED", "lab check"])
    assert ledger.holding("B9", "MfrOrg")["available"] == 25 and ledger.holding("B9", "WhlOrg")["available"] == 20
    assert ledger.verify_identifier("B9")["batch"]["status"] == "QUARANTINED"
    with pytest.raises(LedgerRejection):
        ledger.submit_tx(m, "RegisterProduct", ["r7"])
    with pytest.raises(ValueError):
        ledger.submit_tx(m, "FlagDuplicateScan", [])
    assert_conserved(engine)


def test_verify_and_listings_have_the_shapes_the_backend_expects(tmp_path):
    ledger, engine, _ = build(tmp_path)
    ledger.transfer_custody(who("MfrOrg"), "r1", {"transferId": "T1", "batchId": "B1", "toOrg": "WhlOrg", "qty": 300, "riskBand": "HIGH"})
    v = ledger.verify_identifier("B1")
    assert v["registered"] and v["batch"]["initialQty"] == 1000 and v["batch"]["expiryDate"] == "2027-12-31" and v["product"]["medicineName"] == "Paracetamol"
    assert v["custody"][0]["org"] == "MfrOrg" and v["custody"][0]["availableQty"] == 700 and v["custody"][0]["inTransitOutQty"] == 300
    assert v["pendingTransfers"] == 1 and v["flaggedTransfers"] == ["T1"] and v["expiredAtTxTime"] is False
    assert [x["transferId"] for x in ledger.list_incoming(who("WhlOrg"))] == ["T1"] and ledger.list_incoming(who("DistOrg")) == []
    assert [h["batchId"] for h in ledger.list_holdings(who("MfrOrg"))] == ["B1"]
    with pytest.raises(LedgerRejection) as e:
        ledger.verify_identifier("NOPE")
    assert e.value.code == "ERR_NOT_FOUND"
    with pytest.raises(LedgerRejection) as e:
        ledger.list_holdings(who("AudOrg"))
    assert e.value.code == "ERR_ROLE_NOT_ALLOWED"


def test_the_backend_service_runs_on_the_sql_ledger_unchanged(tmp_path):
    ledger, engine, _ = build(tmp_path)
    app = make_engine(f"sqlite:///{tmp_path}/app.db")

    class Scorer:
        threshold = 0.5

        def score(self, f):
            s = min(1.0, f["qty_ratio"])
            return {"risk_score": s, "predicted_class": "SUSPICIOUS" if s >= 0.5 else "NORMAL", "reason_codes": [], "model_version": "bench-stub"}

    class Directory:
        def role_of(self, org):
            return ROLES.get(org)

    deps = Deps(engine=app, audit=AuditLog(app), bridge=ledger, scorer=Scorer(), directory=Directory())
    ok = submit_transfer(deps, who("MfrOrg"), TransferRequest(request_id="s1", transfer_id="ST1", batch_id="B1", to_org="WhlOrg", qty=900))
    assert ok["flagged_for_review"] is True and ok["transfer"]["riskBand"] == "HIGH" and ledger.holding("B1", "MfrOrg")["available"] == 100
    with pytest.raises(LedgerRejection) as e:
        submit_transfer(deps, who("MfrOrg"), TransferRequest(request_id="s2", transfer_id="ST2", batch_id="B1", to_org="WhlOrg", qty=5000))
    assert e.value.code == "ERR_INSUFFICIENT_QUANTITY" and deps.audit.rows()[0]["reason_code"] == "ERR_INSUFFICIENT_QUANTITY"
    assert_conserved(engine)
