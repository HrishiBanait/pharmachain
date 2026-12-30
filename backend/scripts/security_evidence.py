"""Security and correctness evidence for the nine cases of PDF section 11, run against a live backend (-> bridge -> ledger).

    python backend/scripts/security_evidence.py --base-url http://127.0.0.1:8000 --out docs/evidence/security-<date>.md

Needs the backend in development-header mode (PHARMACHAIN_DEV_AUTH=1) and all five organizations registered on the ledger.
Every case records its requests, the responses and, where state matters, the ledger custody before and after."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

MFR = {"X-Org": "ManufacturerMSP", "X-Role": "manufacturer"}
WHL = {"X-Org": "WholesalerMSP", "X-Role": "wholesaler"}
AUD = {"X-Org": "AuditorMSP", "X-Role": "auditor"}
DOC = b"Certificate of analysis. Assay 99.8 percent. Issued by the manufacturer."
EXCERPT = 500
sha = lambda b: hashlib.sha256(b).hexdigest()


def code_of(r):
    try:
        d = r.json().get("detail")
    except ValueError:
        return None
    return d.get("code") if isinstance(d, dict) else None


class Rec:
    """Records every call of one case, plus named ledger snapshots."""

    def __init__(self, client):
        self.client, self.steps, self.snaps = client, [], {}

    def call(self, label, method, path, headers=None, body=None, content=None):
        kw = {"headers": headers}
        if body is not None:
            kw["json"] = body
        if content is not None:
            kw["content"] = content
        r = getattr(self.client, method.lower())(path, **kw)
        shown = body if body is not None else (f"<{len(content)} bytes, sha256 {sha(content)[:12]}...>" if content is not None else None)
        self.steps.append({"label": label, "request": {"method": method, "path": path, "as": (headers or {}).get("X-Role", "anonymous"), "body": shown},
                           "status": r.status_code, "response": r.text[:EXCERPT]})
        return r

    def snapshot(self, name, batch):
        r = self.call(f"ledger state {name}", "GET", f"/verify/{batch}/full", AUD)
        custody = sorted(r.json().get("custody", []), key=lambda h: h["org"]) if r.status_code == 200 else None
        self.snaps[name] = custody
        return custody


def run(client, out=None, chaincode_dir=None, log=print) -> int:
    run_id = time.strftime("%H%M%S")
    P, B1, B2 = f"SEC-P-{run_id}", f"SEC-B1-{run_id}", f"SEC-B2-{run_id}"
    rid = lambda tag: f"sec-{run_id}-{tag}"
    xfer = lambda n, batch, qty, to="WholesalerMSP", request_id=None: {
        "request_id": request_id or rid(f"x{n}"), "transfer_id": f"ST-{run_id}-{n}", "batch_id": batch, "to_org": to, "qty": qty}
    expiry = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 2 * 365 * 86400))
    mfg = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 30 * 86400))

    setup = Rec(client)
    steps = [
        setup.call("register product", "POST", "/products", MFR, {"request_id": rid("p"), "product_id": P, "name": "Paracetamol", "strength": "500mg", "dosage_form": "tablet"}),
        setup.call("register batch 1 (with document hash)", "POST", "/batches", MFR, {"request_id": rid("b1"), "batch_id": B1, "product_id": P, "mfg_date": mfg, "expiry_date": expiry, "initial_qty": 1000, "doc_hash": sha(DOC)}),
        setup.call("register batch 2", "POST", "/batches", MFR, {"request_id": rid("b2"), "batch_id": B2, "product_id": P, "mfg_date": mfg, "expiry_date": expiry, "initial_qty": 500}),
    ]
    if any(r.status_code != 200 for r in steps):
        log("SETUP FAILED: " + " | ".join(f"{s['label']}: {s['status']} {s['response'][:150]}" for s in setup.steps))
        return 2

    cases, model = [], {}

    def case(cid, title, expected, fn):
        rec = Rec(client)
        try:
            ok, notes = fn(rec)
        except Exception as e:  # a crashing case must show up as a failure, not abort the evidence run
            ok, notes = False, f"error while running the case: {type(e).__name__}: {e}"
        cases.append({"id": cid, "title": title, "expected": expected, "ok": bool(ok), "notes": notes, "steps": rec.steps, "snaps": rec.snaps})
        log(f"{'PASS' if ok else 'FAIL'}: {cid} {title}" + ("" if ok else f"  [{notes}]"))

    def s1(r):
        pub, full = r.call("public verification", "GET", f"/verify/{B1}"), r.call("authorized verification", "GET", f"/verify/{B1}/full", AUD)
        hist = r.call("history as the manufacturer", "GET", f"/batches/{B1}/history", MFR)
        held = next((h["availableQty"] for h in (full.json().get("custody") or []) if h["org"] == "ManufacturerMSP"), None) if full.status_code == 200 else None
        ok = (pub.status_code == 200 and pub.json().get("registered") and pub.json()["batch"]["status"] == "ACTIVE" and held == 1000
              and hist.status_code == 200 and len(hist.json().get("batchHistory") or []) >= 1)
        return ok, f"status {pub.status_code}, manufacturer holds {held}, history entries {len(hist.json().get('batchHistory') or []) if hist.status_code == 200 else 'n/a'}"

    def s2(r):
        a = r.call("unknown batch", "GET", f"/verify/NO-SUCH-{run_id}")
        return a.status_code == 404, f"HTTP {a.status_code}"

    def refused(r, label, headers, body, want, batch=B1):
        before = r.snapshot("before", batch)
        x = r.call(label, "POST", "/transfers", headers, body)
        after = r.snapshot("after", batch)
        ok = x.status_code == 409 and code_of(x) == want and before is not None and before == after
        return ok, f"HTTP {x.status_code} {code_of(x)}; ledger state {'unchanged' if before == after else 'CHANGED'}"

    def s3(r):
        return refused(r, "auditor attempts a transfer", AUD, xfer(3, B1, 10), "ERR_ROLE_NOT_ALLOWED")

    def s4(r):
        return refused(r, "wholesaler (not the owner) ships the manufacturer's batch", WHL, xfer(4, B1, 10, "DistributorMSP"), "ERR_INSUFFICIENT_QUANTITY")

    def s5(r):
        ok, notes = refused(r, "manufacturer ships 1001 of 1000", MFR, xfer(5, B1, 1001), "ERR_INSUFFICIENT_QUANTITY")
        mfr = next((h for h in (r.snaps["after"] or []) if h["org"] == "ManufacturerMSP"), {})
        return ok and mfr.get("availableQty") == 1000 and mfr.get("availableQty", -1) >= 0, notes + f"; available {mfr.get('availableQty')}"

    def s6(r):
        r.snapshot("before", B1)
        first = r.call("first submission", "POST", "/transfers", MFR, xfer(61, B1, 100, request_id=rid("replay")))
        mid = r.snapshot("after first", B1)
        again = r.call("replay of the same request id", "POST", "/transfers", MFR, xfer(62, B1, 100, request_id=rid("replay")))
        after = r.snapshot("after replay", B1)
        mfr = next((h for h in (mid or []) if h["org"] == "ManufacturerMSP"), {})
        ok = first.status_code == 200 and again.status_code == 409 and code_of(again) == "ERR_DUPLICATE_REQUEST" and mid == after and mfr.get("availableQty") == 900
        return ok, f"first HTTP {first.status_code}, replay HTTP {again.status_code} {code_of(again)}; available {mfr.get('availableQty')}; state after replay {'unchanged' if mid == after else 'CHANGED'}"

    def s7(r):
        rc = r.call("manufacturer recalls batch 2", "POST", f"/batches/{B2}/status", MFR, {"request_id": rid("recall"), "status": "RECALLED", "reason": "security test"})
        ok, notes = refused(r, "transfer of a recalled batch", MFR, xfer(7, B2, 10), "ERR_BATCH_NOT_ACTIVE", batch=B2)
        expiry_note = "expiry: not run"
        if chaincode_dir and Path(chaincode_dir).is_dir():
            p = subprocess.run(["go", "test", "./contract", "-run", "TestExpiryBlocksTransfersAndAllowsExpiredStatus", "-v", "-count=1"], cwd=chaincode_dir, capture_output=True, text=True)
            r.steps.append({"label": "expiry evidence: chaincode unit test", "request": {"method": "go test", "path": "contract: TestExpiryBlocksTransfersAndAllowsExpiredStatus", "as": "-", "body": None},
                            "status": p.returncode, "response": (p.stdout + p.stderr)[-EXCERPT:]})
            expiry_note = "expiry unit test " + ("passed" if p.returncode == 0 else "FAILED")
            ok = ok and p.returncode == 0
        return ok and rc.status_code == 200, f"recall HTTP {rc.status_code}; {notes}; {expiry_note}"

    def s8(r):
        good = r.call("verify the original document", "POST", f"/batches/{B1}/document/verify", None, content=DOC)
        bad = r.call("verify an altered document", "POST", f"/batches/{B1}/document/verify", None, content=DOC.replace(b"99.8", b"89.8"))
        gj, bj = (good.json() if good.status_code == 200 else {}), (bad.json() if bad.status_code == 200 else {})
        ok = gj.get("match") is True and bj.get("match") is False and bj.get("registered_sha256") == sha(DOC) and bj.get("computed_sha256") != sha(DOC)
        return ok, f"original match={gj.get('match')}, altered match={bj.get('match')}; registered hash {str(bj.get('registered_sha256'))[:16]}..."

    def s9(r):
        avail = next((h["availableQty"] for h in (r.snapshot("before", B1) or []) if h["org"] == "ManufacturerMSP"), 0)
        x = r.call("authorized but unusually large transfer (90% of stock)", "POST", "/transfers", MFR, xfer(9, B1, int(avail * 0.9)))
        j = x.json() if x.status_code == 200 else {}
        risk = j.get("risk", {})
        model.update(version=risk.get("model_version"), band=risk.get("risk_band"), score=risk.get("risk_score"))
        no_label = "counterfeit" not in x.text.lower()
        flagged = j.get("flagged_for_review") is True
        cleared = False
        if flagged:
            pend = r.call("auditor reads the review queue", "GET", "/assessments/pending", AUD)
            mine = [p for p in (pend.json() if pend.status_code == 200 else []) if p["transfer_id"] == f"ST-{run_id}-9"]
            if mine:
                rv = r.call("auditor records the outcome", "POST", f"/assessments/{mine[0]['assessment_id']}/review", AUD, {"decision": "CLEARED", "note": "security evidence run"})
                cleared = rv.status_code == 200
        r.snapshot("after", B1)
        ok = x.status_code == 200 and j.get("advisory") is True and no_label and flagged and cleared
        return ok, f"HTTP {x.status_code}; band {risk.get('risk_band')}, score {risk.get('risk_score')}, flagged {flagged}, reviewed {cleared}, no 'counterfeit' label {no_label}"

    case("S1", "Valid registered batch can be retrieved with matching history and status", "200, registered, ACTIVE, history present", s1)
    case("S2", "Unknown batch returns not found", "HTTP 404", s2)
    case("S3", "Unauthorized participant transfer is rejected by the role policy", "409 ERR_ROLE_NOT_ALLOWED; ledger unchanged", s3)
    case("S4", "Transfer by a participant that does not hold the stock is rejected", "409 ERR_INSUFFICIENT_QUANTITY; ledger unchanged", s4)
    case("S5", "Transfer above the available quantity is rejected and the quantity stays non-negative", "409 ERR_INSUFFICIENT_QUANTITY; available stays 1000", s5)
    case("S6", "Replayed request id does not change state twice", "first 200; replay 409 ERR_DUPLICATE_REQUEST; state unchanged by the replay", s6)
    case("S7", "Recalled (and expired) batches are blocked", "recall accepted; transfer 409 ERR_BATCH_NOT_ACTIVE; expiry unit test passes", s7)
    case("S8", "Altered off-chain document is detected by its hash", "original matches; altered does not; both hashes reported", s8)
    case("S9", "Suspicious but authorized transfer is flagged for review, never labelled counterfeit", "200, advisory, flagged, reviewable by an auditor", s9)

    def audit(r):
        a = r.call("rejected-attempt audit log", "GET", "/audit/rejected?limit=500", AUD)
        j = a.json() if a.status_code == 200 else {}
        mine = [row for row in j.get("rows", []) if str(row.get("request_id", "")).startswith(f"sec-{run_id}-")]
        return j.get("chain_ok") is True and len(mine) >= 5, f"hash chain intact: {j.get('chain_ok')}; rejected attempts of this run recorded: {len(mine)} (expected at least 5)"
    case("AUDIT", "Every rejected attempt of this run is in the tamper-evident audit log", "chain intact; at least 5 entries", audit)

    passed = sum(c["ok"] for c in cases)
    log(f"=== {passed} of {len(cases)} passed" + ("" if passed == len(cases) else f"; failed: {', '.join(c['id'] for c in cases if not c['ok'])}"))
    if out:
        write_report(Path(out), cases, run_id, model)
        log(f"evidence written to {out}")
    return 0 if passed == len(cases) else 1


def write_report(path: Path, cases, run_id, model):
    L = [f"# Security and correctness evidence (run {run_id})", "",
         f"Generated {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}. Risk model: {model.get('version')}. "
         "Development-header authentication was used to act as each role; the ledger itself enforces every rule tested here.", "",
         "| Case | Result | Expected | Observed |", "|---|---|---|---|"]
    for c in cases:
        L.append(f"| {c['id']} {c['title']} | {'PASS' if c['ok'] else 'FAIL'} | {c['expected']} | {c['notes']} |")
    for c in cases:
        L += ["", f"## {c['id']}: {c['title']} ({'PASS' if c['ok'] else 'FAIL'})", ""]
        for s in c["steps"]:
            L += [f"- **{s['label']}**: `{s['request']['method']} {s['request']['path']}` as {s['request']['as']}, body `{json.dumps(s['request']['body'])}` -> status {s['status']}", f"  - response: `{s['response']}`"]
        for name, snap in c["snaps"].items():
            L.append(f"- ledger custody {name}: `{json.dumps(snap, sort_keys=True)}`")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(L) + "\n")
    path.with_suffix(".json").write_text(json.dumps(cases, indent=1))


def main():
    import httpx2 as httpx
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default="")
    ap.add_argument("--chaincode-dir", default="fabric/chaincode/pharmachain")
    a = ap.parse_args()
    with httpx.Client(base_url=a.base_url, timeout=150) as client:
        sys.exit(run(client, a.out or None, a.chaincode_dir))


if __name__ == "__main__":
    main()
