"""Benchmark configurations. All four run the same backend service code; only the ledger and the ML step differ.
   A (V1) central database, rules, no ML     B (V2) Fabric, no ML     C (V3) central database + ML     D (V4) Fabric + ML
Without ML there is no feature computation, no scoring and no risk-assessment record; the rejected-attempt audit log is kept everywhere."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine, event

from pharmaback.audit import AuditLog
from pharmaback.bridge import Identity, LedgerRejection
from pharmaback.http_bridge import HttpBridge
from pharmaback.main import StaticDirectory
from pharmaback.service import Deps, TransferRequest, _audit, submit_transfer, utc_now
from .sqlledger import SqlLedger

ORGS = {"ManufacturerMSP": "manufacturer", "WholesalerMSP": "wholesaler", "DistributorMSP": "distributor",
        "PharmacyMSP": "pharmacy", "AuditorMSP": "auditor"}
MFR, AUD = Identity("ManufacturerMSP", "manufacturer"), Identity("AuditorMSP", "auditor")


@dataclass(frozen=True)
class Spec:
    name: str
    ablation: str
    ledger: str   # sql | fabric
    ml: bool


SPECS = {"A": Spec("A", "V1", "sql", False), "B": Spec("B", "V2", "fabric", False), "C": Spec("C", "V3", "sql", True), "D": Spec("D", "V4", "fabric", True)}


def bench_engine(url: str, pool: int = 40):
    if url.startswith("sqlite"):
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 60})

        @event.listens_for(eng, "connect")
        def _pragmas(dbapi, _):
            cur = dbapi.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()
        return eng
    return create_engine(url, pool_size=pool, max_overflow=0, pool_pre_ping=True)


@dataclass
class Context:
    db_url: str
    backend_db_url: str = ""
    bridge_url: str = "http://127.0.0.1:8088"
    bridge_token: str = ""
    model_dir: str = "ml/reports/models"
    pool: int = 40
    bridge: object = None        # tests inject a stub
    scorer: object = None        # tests inject a stub
    registered: bool = False
    _engines: dict = field(default_factory=dict)

    def engine(self, url):
        if url not in self._engines:
            self._engines[url] = bench_engine(url, self.pool)
        return self._engines[url]


class Target:
    def __init__(self, spec, ledger, deps, batches, tag):
        self.spec, self.ledger, self.deps, self.batches, self.tag = spec, ledger, deps, batches, tag

    def transfer(self, op):
        rid, batch = f"{self.tag}-t{op.index}", self.batches[op.batch]
        if self.spec.ml:
            submit_transfer(self.deps, MFR, TransferRequest(request_id=rid, transfer_id=rid, batch_id=batch, to_org="WholesalerMSP", qty=1))
            return
        req = TransferRequest(request_id=rid, transfer_id=rid, batch_id=batch, to_org="WholesalerMSP", qty=1)
        now = utc_now()
        try:
            self.ledger.transfer_custody(MFR, rid, {"transferId": rid, "batchId": batch, "toOrg": "WholesalerMSP", "qty": 1, "type": "FORWARD",
                                                    "shipmentRef": "", "riskAssessmentId": "", "riskHash": "", "modelVersion": "", "riskBand": ""})
        except LedgerRejection as e:
            _audit(self.deps, now, MFR, req, req.model_dump(), e)
            raise

    def verify(self, op):
        self.ledger.verify_identifier(self.batches[op.batch])


def build_target(spec: Spec, ctx: Context, w, tag: str) -> Target:
    if spec.ledger == "sql":
        ledger = SqlLedger(ctx.engine(ctx.db_url))
        for org, role in ORGS.items():
            ledger.register_participant(org, role)
    else:
        # Use the existing Fabric participant registry.
        # Benchmark setup must never change participant status.
        ledger = ctx.bridge or HttpBridge(ctx.bridge_url, ctx.bridge_token)
    today = date.today()
    mfg, exp = (today - timedelta(days=1)).isoformat(), (today + timedelta(days=730)).isoformat()
    ledger.submit_tx(MFR, "RegisterProduct", [f"{tag}-rp", f"BP-{tag}", "Bench", "1mg", "tablet", ""])
    qty, batches = min(10**9, w.warmup + w.n_tx + 10), []
    for i in range(w.n_batches):
        bid = f"BM-{tag}-{i}"
        ledger.submit_tx(MFR, "RegisterBatch", [f"{tag}-rb{i}", bid, f"BP-{tag}", mfg, exp, "", str(qty)])
        batches.append(bid)
    backend = ctx.engine(ctx.backend_db_url or ctx.db_url)
    audit = AuditLog(backend)
    if spec.ml:
        scorer = ctx.scorer
        if scorer is None:
            from riskml.infer import RiskScorer
            scorer = RiskScorer(ctx.model_dir)
        deps = Deps(engine=backend, audit=audit, bridge=ledger, scorer=scorer, directory=StaticDirectory(ORGS))
    else:
        deps = SimpleNamespace(audit=audit)
    return Target(spec, ledger, deps, batches, tag)
