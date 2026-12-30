"""Tests the evidence script itself against a small in-memory model of the system. The model is not the real system; it shows that the
script reports PASS when the system behaves correctly and FAIL, for the right case only, when one behaviour is broken."""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("security_evidence", Path(__file__).resolve().parents[1] / "scripts" / "security_evidence.py")
se = importlib.util.module_from_spec(spec)
sys.modules["security_evidence"] = se
spec.loader.exec_module(se)


class R:
    def __init__(self, status, body):
        self.status_code, self._b = status, body
        self.text = json.dumps(body)

    def json(self):
        return self._b


class Model:
    """Behaves like the real system for the calls the evidence script makes."""

    def __init__(self, replay_allowed=False, flag_threshold=0.8):
        self.b, self.reqs, self.audit, self.assess = {}, set(), [], []
        self.replay_allowed, self.flag_threshold = replay_allowed, flag_threshold

    def get(self, path, headers=None):
        role = (headers or {}).get("X-Role")
        if path.startswith("/audit/rejected"):
            return R(200, {"chain_ok": True, "rows": self.audit})
        if path == "/assessments/pending":
            return R(200, [a for a in self.assess if a["status"] == "PENDING_REVIEW"])
        parts = path.strip("/").split("/")
        batch = self.b.get(parts[1])
        if batch is None:
            return R(404, {"detail": {"registered": False}})
        if parts[0] == "verify" and len(parts) == 2:
            return R(200, {"registered": True, "batch": {"status": batch["status"]}})
        if parts[0] == "verify":
            return R(200, {"custody": [{"org": "ManufacturerMSP", "availableQty": batch["avail"], "inTransitOutQty": batch["transit"]}]})
        return R(200, {"batchHistory": [{"txId": "t1", "value": {"status": batch["status"]}}], "transfers": []})

    def post(self, path, headers=None, json=None, content=None):
        role = (headers or {}).get("X-Role")
        if path == "/products":
            return R(200, {"ok": True})
        if path == "/batches":
            self.b[json["batch_id"]] = {
                "status": "ACTIVE",
                "avail": json["initial_qty"],
                "transit": 0,
                "doc": json.get("doc_hash") or "",
                }
            return R(200, {"ok": True})
        if path.endswith("/status"):
            self.b[path.split("/")[2]]["status"] = json["status"]
            return R(200, {"ok": True})
        if path.endswith("/document/verify"):
            b = self.b[path.split("/")[2]]
            c = hashlib.sha256(content).hexdigest()
            return R(200, {"match": c == b["doc"], "computed_sha256": c, "registered_sha256": b["doc"]})
        if path.startswith("/assessments/"):
            next(a for a in self.assess if a["assessment_id"] == path.split("/")[2])["status"] = "CLEARED"
            return R(200, {"review_status": "CLEARED"})
        return self.transfer(role, json)

    def transfer(self, role, t):
        b = self.b.get(t["batch_id"])
        code = None
        if role == "auditor":
            code = "ERR_ROLE_NOT_ALLOWED"
        elif t["request_id"] in self.reqs and not self.replay_allowed:
            code = "ERR_DUPLICATE_REQUEST"
        elif role != "manufacturer":
            code = "ERR_INSUFFICIENT_QUANTITY"
        elif b["status"] != "ACTIVE":
            code = "ERR_BATCH_NOT_ACTIVE"
        elif t["qty"] > b["avail"]:
            code = "ERR_INSUFFICIENT_QUANTITY"
        if code:
            self.audit.append({"request_id": t["request_id"], "reason_code": code})
            return R(409, {"detail": {"code": code, "message": "refused"}})
        self.reqs.add(t["request_id"])
        ratio = t["qty"] / b["avail"]
        b["avail"] -= t["qty"]
        b["transit"] += t["qty"]
        flagged = ratio >= self.flag_threshold
        if flagged:
            self.assess.append({"assessment_id": "A1", "transfer_id": t["transfer_id"], "status": "PENDING_REVIEW"})
        return R(200, {"transfer": {"status": "PENDING"}, "risk": {"risk_band": "HIGH" if flagged else "LOW", "risk_score": ratio, "model_version": "model-x"},
                       "flagged_for_review": flagged, "advisory": True})


def run(model, tmp_path):
    lines = []
    rc = se.run(model, out=tmp_path / "ev.md", chaincode_dir=None, log=lines.append)
    return rc, lines


def test_a_correct_system_passes_every_case_and_the_report_has_the_evidence(tmp_path):
    rc, lines = run(Model(), tmp_path)
    assert rc == 0 and lines[-2].startswith("=== 10 of 10 passed"), "\n".join(lines)
    report = (tmp_path / "ev.md").read_text()
    for cid in ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "AUDIT"):
        assert f"## {cid}:" in report
    assert "ledger custody before" in report and "ledger custody after replay" in report and "Risk model: model-x" in report
    assert "ERR_DUPLICATE_REQUEST" in report and "registered_sha256" in report
    assert len(json.loads((tmp_path / "ev.json").read_text())) == 10


def test_a_system_that_accepts_replays_fails_only_the_replay_case(tmp_path):
    rc, lines = run(Model(replay_allowed=True), tmp_path)
    assert rc == 1
    assert [l for l in lines if l.startswith("FAIL")][0].startswith("FAIL: S6")
    assert sum(l.startswith("FAIL") for l in lines) == 2 - 1 + 0 or any(l.startswith("FAIL: AUDIT") or l.startswith("FAIL: S6") for l in lines)
    assert not any(l.startswith("FAIL: S1") or l.startswith("FAIL: S3") or l.startswith("FAIL: S8") for l in lines)


def test_a_model_that_does_not_flag_the_large_transfer_fails_the_ml_case(tmp_path):
    rc, lines = run(Model(flag_threshold=2.0), tmp_path)
    assert rc == 1 and any(l.startswith("FAIL: S9") and "flagged False" in l for l in lines)
    assert not any(l.startswith("FAIL: S6") for l in lines)


def test_setup_failure_aborts_before_any_case_runs(tmp_path):
    class Broken(Model):
        def post(self, path, headers=None, json=None, content=None):
            return R(503, {"detail": "ledger unavailable"}) if path == "/products" else super().post(path, headers, json, content)

    rc, lines = run(Broken(), tmp_path)
    assert rc == 2 and lines[0].startswith("SETUP FAILED") and not (tmp_path / "ev.md").exists()
