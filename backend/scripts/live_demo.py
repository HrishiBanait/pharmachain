"""Live scenario against a running backend (-> bridge -> ledger). Prints PASS/FAIL per check and exits non-zero on failure.

    python backend/scripts/live_demo.py --base-url http://127.0.0.1:8000 --batch <batch id> [--log path]

Uses the development headers (the backend must run with PHARMACHAIN_DEV_AUTH=1). Needs a batch whose manufacturer holds stock."""
from __future__ import annotations

import argparse
import sys
import time

MFR = {"X-Org": "ManufacturerMSP", "X-Role": "manufacturer"}
AUD = {"X-Org": "AuditorMSP", "X-Role": "auditor"}
WHL = {"X-Org": "WholesalerMSP", "X-Role": "wholesaler"}


def run_demo(client, batch: str, out=print) -> int:
    run = time.strftime("%H%M%S")
    results = []

    def check(desc, ok, detail=""):
        results.append(bool(ok))
        out(("PASS: " if ok else "FAIL: ") + desc + (f"  [{detail}]" if detail and not ok else ""))

    def transfer(n, qty, tag, headers=MFR, to="WholesalerMSP", request_id=None):
        body = {"request_id": request_id or f"demo-{run}-{tag}", "transfer_id": f"DT-{run}-{n}", "batch_id": batch, "to_org": to, "qty": qty}
        return client.post("/transfers", json=body, headers=headers)

    check("backend is healthy", client.get("/health").status_code == 200)
    check("unauthenticated request is refused", client.post("/transfers", json={}).status_code in (401, 422))
    pub = client.get(f"/verify/{batch}")
    check("public verification works and hides custody", pub.status_code == 200 and pub.json().get("registered") and "custody" not in pub.json(), pub.text[:200])
    full = client.get(f"/verify/{batch}/full", headers=AUD)
    held = next((int(h["availableQty"]) for h in full.json().get("custody", []) if h["org"] == "ManufacturerMSP"), 0) if full.status_code == 200 else 0
    check("manufacturer holds stock to work with", held >= 100, f"available={held}")
    if held < 100:
        return 1

    small = transfer(1, max(1, held // 100), "small")
    check("routine transfer commits", small.status_code == 200, small.text[:300])
    small_risk = small.json()["risk"] if small.status_code == 200 else {}
    out(f"      routine transfer: band={small_risk.get('risk_band')} score={small_risk.get('risk_score')} model={small_risk.get('model_version')}")
    check("risk record carries a model version and hash", bool(small_risk.get("model_version")) and len(small_risk.get("record_hash", "")) == 64)
    check("risk is advisory", small.status_code == 200 and small.json().get("advisory") is True)

    big = transfer(2, int(held * 0.85), "big")
    check("large transfer still commits (ML never blocks)", big.status_code == 200, big.text[:300])
    big_risk = big.json()["risk"] if big.status_code == 200 else {}
    flagged = big.json().get("flagged_for_review") if big.status_code == 200 else None
    out(f"      large transfer: band={big_risk.get('risk_band')} score={big_risk.get('risk_score')} flagged: {flagged}")
    if small_risk.get("risk_score") is not None and big_risk.get("risk_score") is not None:
        check("large transfer scores higher than routine one", big_risk["risk_score"] > small_risk["risk_score"], f"{small_risk['risk_score']} vs {big_risk['risk_score']}")

    rej = transfer(3, 10**7, "toomuch")
    check("over-quantity transfer is rejected by the ledger", rej.status_code == 409 and rej.json()["detail"]["code"] == "ERR_INSUFFICIENT_QUANTITY", rej.text[:300])
    dup = transfer(4, 1, "small")  # same request id as the first transfer
    check("replayed request id is rejected", dup.status_code == 409 and dup.json()["detail"]["code"] == "ERR_DUPLICATE_REQUEST", dup.text[:300])
    wrongrole = client.post("/transfers", json={"request_id": f"demo-{run}-wr", "transfer_id": f"DT-{run}-5", "batch_id": batch, "to_org": "ManufacturerMSP", "qty": 1}, headers=WHL)
    check("wholesaler cannot ship stock it does not hold", wrongrole.status_code == 409, wrongrole.text[:300])

    audit = client.get("/audit/rejected", headers=AUD)
    rows = audit.json().get("rows", []) if audit.status_code == 200 else []
    check("auditor sees the rejected attempts with an intact hash chain", audit.status_code == 200 and audit.json().get("chain_ok") is True and len(rows) >= 3, audit.text[:200])
    check("non-auditors cannot read the audit log", client.get("/audit/rejected", headers=MFR).status_code == 403)

    pending = client.get("/assessments/pending", headers=AUD).json()
    mine = [p for p in pending if p["transfer_id"] == f"DT-{run}-2"]
    out(f"      pending reviews: {len(pending)}; this run's large transfer flagged: {bool(mine)}")
    if mine:
        rv = client.post(f"/assessments/{mine[0]['assessment_id']}/review", json={"decision": "CLEARED", "note": "live demo"}, headers=AUD)
        check("auditor clears the flagged transfer", rv.status_code == 200, rv.text[:200])

    ok = all(results)
    out(f"=== {sum(results)} passed, {len(results) - sum(results)} failed")
    out("LIVE DEMO OK" if ok else "LIVE DEMO FAILED")
    return 0 if ok else 1


def main():
    import httpx2 as httpx
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--batch", required=True)
    ap.add_argument("--log", default="")
    a = ap.parse_args()
    f = open(a.log, "a") if a.log else None

    def out(s):
        print(s)
        if f:
            f.write(s + "\n")
            f.flush()
    with httpx.Client(base_url=a.base_url, timeout=150) as client:
        rc = run_demo(client, a.batch, out)
    sys.exit(rc)


if __name__ == "__main__":
    main()
