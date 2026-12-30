import threading
from datetime import datetime, timedelta

import pytest

from conftest import ROLES
from fakes import DictDirectory, FakeBridge, StubScorer
from pharmaback.audit import AuditLog
from pharmaback.bridge import Identity
from pharmaback.features import OnlineFeatureState
from pharmaback.main import make_engine
from pharmaback.service import Deps, TransferRequest, submit_transfer

MFR = Identity("MfrOrg", "manufacturer")


def make_deps(tmp_path, bridge):
    engine = make_engine(f"sqlite:///{tmp_path}/c.db")
    return Deps(engine=engine, audit=AuditLog(engine), bridge=bridge, scorer=StubScorer(), directory=DictDirectory(ROLES))


def req(i):
    return TransferRequest(request_id=f"c-{i}", transfer_id=f"T{i}", batch_id="B1", to_org="WhlOrg", qty=10)


def run_all(n, fn):
    errors = []

    def wrapped(i):
        try:
            fn(i)
        except Exception as e:  # reported below; a swallowed thread error would look like a short count
            errors.append(repr(e))
    threads = [threading.Thread(target=wrapped, args=(i,)) for i in range(n)]
    [t.start() for t in threads]
    [t.join(timeout=30) for t in threads]
    assert not errors, errors


def test_ledger_calls_of_different_requests_overlap(tmp_path):
    """Both requests must be inside the ledger call at the same moment. If submit_transfer held its lock across that call,
    the barrier would time out because the second request could never enter."""
    barrier = threading.Barrier(2, timeout=5)

    class Slow(FakeBridge):
        def transfer_custody(self, caller, request_id, t):
            barrier.wait()
            return super().transfer_custody(caller, request_id, t)

    bridge = Slow()
    bridge.add_batch("B1", "MfrOrg", 10000)
    deps = make_deps(tmp_path, bridge)
    run_all(2, lambda i: submit_transfer(deps, MFR, req(i)))
    assert len(bridge.transfers) == 2


def test_concurrent_commits_are_all_counted_in_the_live_history(tmp_path):
    bridge = FakeBridge()
    bridge.add_batch("B1", "MfrOrg", 10000)
    deps = make_deps(tmp_path, bridge)
    run_all(8, lambda i: submit_transfer(deps, MFR, req(i)))
    assert len(bridge.transfers) == 8
    n, _, _ = deps.state._sender["MfrOrg"]
    times = deps.state._sender_times["MfrOrg"]
    assert n == 8 and len(times) == 8 and times == sorted(times)


def test_every_concurrent_request_gets_its_own_assessment(tmp_path):
    from sqlalchemy import select
    from pharmaback.db import risk_assessments as RA
    bridge = FakeBridge()
    bridge.add_batch("B1", "MfrOrg", 10000)
    deps = make_deps(tmp_path, bridge)
    run_all(8, lambda i: submit_transfer(deps, MFR, req(i)))
    with deps.engine.connect() as c:
        rows = c.execute(select(RA.c.outcome, RA.c.request_id)).fetchall()
    assert sorted(r.request_id for r in rows) == sorted(f"c-{i}" for i in range(8)) and {r.outcome for r in rows} == {"COMMITTED"}


def test_feature_history_accepts_out_of_order_updates():
    base = datetime(2026, 12, 8, 10, 0, 0)
    row = lambda m: {"ts": base + timedelta(minutes=m), "from_org": "W1", "to_org": "D1", "batch_id": "B1", "qty": 5, "available_before": 100,
                     "initial_qty": 1000, "expiry_date": "2027-12-31", "from_role": "wholesaler", "to_role": "distributor"}
    s = OnlineFeatureState()
    for m in (30, 10, 20):                 # committed in the wrong order
        s.update(row(m))
    probe = row(40)
    f = s.features(probe)
    assert s._sender_times["W1"] == sorted(s._sender_times["W1"])
    assert f["sender_tx_60m"] == 3 and f["partial_count_60m"] == 3 and f["pair_novel"] == 0
    assert s.features(row(200))["sender_tx_60m"] == 0      # all three are more than 60 minutes old by then
