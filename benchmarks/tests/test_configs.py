from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from benchmarks.configs import SPECS, Context, build_target
from benchmarks.loadgen import Op, Workload, run_workload
from benchmarks.sqlledger import holdings
from pharmaback.bridge import LedgerRejection
from pharmaback.db import risk_assessments as RA
from sqlalchemy import inspect


class StubScorer:
    threshold = 0.5

    def score(self, f):
        s = min(1.0, f["qty_ratio"])
        return {"risk_score": s, "predicted_class": "SUSPICIOUS" if s >= 0.5 else "NORMAL", "reason_codes": [], "model_version": "stub"}


class StubBridge:
    def __init__(self):
        self.calls = []

    def submit_tx(self, caller, fn, args):
        self.calls.append((caller.role, fn, list(args)))
        return {"ok": True}

    def verify_identifier(self, b):
        return {"registered": True, "batch": {"initialQty": 1000, "expiryDate": "2099-01-01"}, "custody": [{"org": "ManufacturerMSP", "availableQty": 1000}]}

    def transfer_custody(self, caller, rid, t):
        return {"transferId": t["transferId"], "status": "PENDING"}


def ctx(tmp_path, **kw):
    return Context(db_url=f"sqlite:///{tmp_path}/b.db", scorer=StubScorer(), **kw)


def run(name, c, n=40, conc=4, tag="t1"):
    w = Workload("uniform", n, conc, n_batches=3, warmup=5)
    t = build_target(SPECS[name], c, w, tag)
    return t, run_workload(t, w)


def count(c, table):
    with c.engine(c.db_url).connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar()


def test_the_ablation_mapping():
    assert [(s.name, s.ablation, s.ledger, s.ml) for s in SPECS.values()] == [("A", "V1", "sql", False), ("B", "V2", "fabric", False), ("C", "V3", "sql", True), ("D", "V4", "fabric", True)]


def test_config_a_commits_transfers_and_keeps_no_ml_records(tmp_path):
    c = ctx(tmp_path)
    _, r = run("A", c)
    assert r["transfers_ok"] == 40 and r["failures"] == {}
    with c.engine(c.db_url).connect() as conn:
        assert conn.execute(select(func.sum(holdings.c.in_transit_out))).scalar() == 45     # 5 warm-up + 40 measured, one unit each
    assert not inspect(c.engine(c.db_url)).has_table("risk_assessments")


def test_config_c_stores_one_assessment_per_transfer(tmp_path):
    c = ctx(tmp_path)
    _, r = run("C", c)
    assert r["transfers_ok"] == 40 and count(c, RA) == 45


@pytest.mark.parametrize("name", ["A", "C"])
def test_rejections_are_audited_in_every_configuration(tmp_path, name):
    c = ctx(tmp_path)
    t = build_target(SPECS[name], c, Workload("uniform", 1, 1, n_batches=1), "t2")

    def deny(*a, **k):
        raise LedgerRejection("ERR_INSUFFICIENT_QUANTITY", "no")
    t.ledger.transfer_custody = deny
    with pytest.raises(LedgerRejection):
        t.transfer(Op("transfer", 0, 0))
    assert t.deps.audit.rows()[0]["reason_code"] == "ERR_INSUFFICIENT_QUANTITY"


def test_fabric_configurations_register_participants_once_and_only_d_scores(tmp_path):
    bridge = StubBridge()
    c = ctx(tmp_path, bridge=bridge)
    w = Workload("uniform", 10, 2, n_batches=2, warmup=2)
    b = build_target(SPECS["B"], c, w, "tb")
    assert sum(fn == "SetParticipantStatus" for _, fn, _ in bridge.calls) == 5
    d = build_target(SPECS["D"], c, w, "td")
    assert sum(fn == "SetParticipantStatus" for _, fn, _ in bridge.calls) == 5                   # not repeated
    assert [fn for _, fn, _ in bridge.calls].count("RegisterProduct") == 2 and [fn for _, fn, _ in bridge.calls].count("RegisterBatch") == 4
    rb, rd = run_workload(b, w), run_workload(d, w)
    assert rb["transfers_ok"] == rd["transfers_ok"] == 10 and count(c, RA) == 12                # only D wrote assessments (2 warm-up + 10)


def test_engines_are_cached_per_url(tmp_path):
    c = ctx(tmp_path)
    assert c.engine(c.db_url) is c.engine(c.db_url) and c.engine(c.db_url) is not c.engine(f"sqlite:///{tmp_path}/other.db")
