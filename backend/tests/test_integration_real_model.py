"""One end-to-end check with the REAL trained model and real live features (fake ledger only)."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from datagen.cli import generate
from datagen.simulate import Config
from fakes import DictDirectory, FakeBridge
from pharmaback.audit import AuditLog
from pharmaback.bridge import Identity
from pharmaback.service import Deps, TransferRequest, submit_transfer
from riskml.infer import RiskScorer
from riskml.rules import REASON_CODES
from riskml.train import run_pipeline
from conftest import Clock, ROLES


@pytest.fixture(scope="module")
def scorer(tmp_path_factory):
    out = tmp_path_factory.mktemp("model")
    main, stress, _ = generate(Config(n_batches=150), tmp_path_factory.mktemp("data"))
    run_pipeline(main, stress, seed=42, out_dir=out, quick=True, n_seed_repeats=1)
    return RiskScorer(out / "models")


def test_real_model_scores_live_transfers_end_to_end(scorer):
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    bridge = FakeBridge()
    bridge.add_batch("B1", "MfrOrg", 100000)
    d = Deps(engine=eng, audit=AuditLog(eng), bridge=bridge, scorer=scorer, directory=DictDirectory(ROLES), clock=Clock())
    mfr = Identity("MfrOrg", "manufacturer")
    out = None
    for i in range(1, 12):   # build a little history of ordinary transfers
        out = submit_transfer(d, mfr, TransferRequest(request_id=f"r{i}", transfer_id=f"T{i}", batch_id="B1", to_org="WhlOrg", qty=2000))
        assert out["risk"]["model_version"] == "pc-risk-0.1.0" and out["risk"]["risk_score"] is not None
        assert set(out["risk"]["reason_codes"]) <= set(REASON_CODES)
    big = submit_transfer(d, mfr, TransferRequest(request_id="rbig", transfer_id="Tbig", batch_id="B1", to_org="WhlOrg", qty=60000))
    assert big["risk"]["risk_score"] > out["risk"]["risk_score"]       # a sudden large transfer scores higher than routine ones
    assert "Tbig" in bridge.transfers                                   # advisory: it still committed
