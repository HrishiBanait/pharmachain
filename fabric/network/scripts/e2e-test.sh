#!/usr/bin/env bash
# End-to-end test on the real network with role-attribute users (needs the chaincode committed; run cc-approve-commit.sh first).
# Writes a log to docs/evidence/. Ids carry a per-run suffix so the test can be repeated on the same ledger.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env; source scripts/lib-cli.sh
export PATH="$FABRIC_BIN:$PATH"
command -v jq >/dev/null || { echo "jq is required"; exit 1; }
EVID="$(cd ../.. && pwd)/docs/evidence"; mkdir -p "$EVID"
LOG="$EVID/e2e-5org-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1

RUN="${RUN_ID:-$(date +%H%M%S)}"
P="P-$RUN"; B="B-$RUN"
MFG="$(date -u -d '30 days ago' +%F)"; EXP="$(date -u -d '+2 years' +%F)"
HASH="0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
PASSED=0; FAILED=0; OUT=""
pass() { echo "PASS: $1"; PASSED=$((PASSED+1)); }
fail() { echo "FAIL: $1"; [ -n "${2:-}" ] && echo "$2" | tail -4 | cut -c1-300; FAILED=$((FAILED+1)); }
expect_ok() { local d=$1; shift; if OUT="$("$@" 2>&1)"; then pass "$d"; else fail "$d" "$OUT"; fi; }
expect_err() { local d=$1 code=$2; shift 2; if OUT="$("$@" 2>&1)"; then fail "$d (succeeded, expected $code)" "$OUT"; elif grep -q "$code" <<<"$OUT"; then pass "$d -> $code"; else fail "$d (expected $code)" "$OUT"; fi; }
has() { if grep -q -- "$2" <<<"$OUT"; then pass "$1"; else fail "$1 (missing: $2)" "$OUT"; fi; }

# endorsers: the caller's organization plus the auditor (or the manufacturer when the auditor calls)
inv() { local who=$1 json=$2 e="$1,auditor" rc; [ "$who" = auditor ] && e="auditor,manufacturer"; cc_invoke "$who" "$e" "$json"; rc=$?; sleep 1; return $rc; }
A() { local IFS=,; printf '{"function":"%s","Args":[' "$1"; shift; local first=1 a; for a in "$@"; do [ $first -eq 1 ] || printf ','; printf '"%s"' "$a"; first=0; done; printf ']}'; }

echo "=== setup: participants (auditor bootstraps the registry)"
expect_ok "auditor registers itself" inv auditor "$(A SetParticipantStatus r-$RUN-1 AuditorMSP auditor ACTIVE)"
i=1; for o in manufacturer wholesaler distributor pharmacy; do i=$((i+1))
  expect_ok "auditor registers $o" inv auditor "$(A SetParticipantStatus r-$RUN-$i "${ORG_MSP[$o]}" "$o" ACTIVE)"; done

echo "=== happy path"
expect_ok "manufacturer registers product" inv manufacturer "$(A RegisterProduct r-$RUN-p $P Paracetamol 500mg tablet "")"
expect_ok "manufacturer registers batch of 1000" inv manufacturer "$(A RegisterBatch r-$RUN-b $B $P $MFG $EXP "" 1000)"
expect_ok "manufacturer ships 300 to wholesaler (risk HIGH -> flagged)" inv manufacturer "$(A TransferCustody r-$RUN-t1 T1-$RUN $B WholesalerMSP 300 FORWARD S-1 A-$RUN $HASH pc-risk-0.1.0 HIGH)"
has "transfer is flagged and pending" '\\"flagged\\":true'
expect_ok "wholesaler receives 300" inv wholesaler "$(A ReceiveShipment r-$RUN-rc1 $B T1-$RUN 300)"
expect_ok "pharmacy verifies the batch (read-only)" cc_query pharmacy "$(A VerifyIdentifier $B)"
has "batch is registered" '"registered":true'
has "flagged transfer listed" "T1-$RUN"
has "wholesaler holds 300" '"availableQty":300'
expect_ok "wholesaler ships 100 to distributor" inv wholesaler "$(A TransferCustody r-$RUN-t2 T2-$RUN $B DistributorMSP 100 FORWARD "" "" "" "" LOW)"
expect_ok "distributor receives only 90 (discrepancy)" inv distributor "$(A ReceiveShipment r-$RUN-rc2 $B T2-$RUN 90)"
has "transfer marked DISCREPANCY" 'DISCREPANCY'
expect_ok "auditor reads history" cc_query auditor "$(A GetHistory $B)"
has "history lists T1" "T1-$RUN"
has "history lists T2" "T2-$RUN"

echo "=== rejection paths"
expect_err "pharmacy cannot register products" ERR_ROLE_NOT_ALLOWED inv pharmacy "$(A RegisterProduct r-$RUN-x1 P-X Foo 1mg tablet "")"
expect_err "wholesaler cannot manage participants" ERR_ROLE_NOT_ALLOWED inv wholesaler "$(A SetParticipantStatus r-$RUN-x2 SomeOrg wholesaler ACTIVE)"
expect_err "wholesaler cannot move more than it holds" ERR_INSUFFICIENT_QUANTITY inv wholesaler "$(A TransferCustody r-$RUN-x3 T-X3 $B DistributorMSP 99999 FORWARD "" "" "" "" "")"
expect_err "manufacturer cannot skip a tier" ERR_INVALID_ROUTE inv manufacturer "$(A TransferCustody r-$RUN-x4 T-X4 $B PharmacyMSP 10 FORWARD "" "" "" "" "")"
expect_err "replayed request id is refused" ERR_DUPLICATE_REQUEST inv manufacturer "$(A TransferCustody r-$RUN-t1 T-X5 $B WholesalerMSP 5 FORWARD "" "" "" "" "")"
expect_err "only the addressed recipient can receive" ERR_NOT_RECIPIENT inv distributor "$(A ReceiveShipment r-$RUN-x6 $B T1-$RUN 300)"
expect_err "unknown batch is not found" ERR_NOT_FOUND cc_query pharmacy "$(A VerifyIdentifier NO-SUCH-BATCH)"
expect_err "bad batch id is rejected" ERR_INVALID_INPUT cc_query pharmacy "$(A VerifyIdentifier 'bad id')"

echo "=== lifecycle"
expect_ok "manufacturer quarantines the batch" inv manufacturer "$(A UpdateStatus r-$RUN-q1 $B QUARANTINED "lab check")"
expect_err "quarantined batch cannot be shipped" ERR_BATCH_NOT_ACTIVE inv manufacturer "$(A TransferCustody r-$RUN-x7 T-X7 $B WholesalerMSP 5 FORWARD "" "" "" "" "")"
expect_err "manufacturer cannot release a quarantine" ERR_ROLE_NOT_ALLOWED inv manufacturer "$(A UpdateStatus r-$RUN-x8 $B ACTIVE "release")"
expect_err "release needs a reason" ERR_REASON_REQUIRED inv auditor "$(A UpdateStatus r-$RUN-x9 $B ACTIVE "")"
expect_ok "auditor releases with a reason" inv auditor "$(A UpdateStatus r-$RUN-q2 $B ACTIVE "lab passed")"
expect_ok "shipping works again (20 units, left in transit)" inv manufacturer "$(A TransferCustody r-$RUN-t3 T3-$RUN $B WholesalerMSP 20 FORWARD "" "" "" "" LOW)"

echo "=== duplicate-serial flag (on-chain anomaly record)"
SH="$(printf 'ab%.0s' $(seq 1 32))"   # 64 hex characters
expect_ok "auditor records a duplicate-scan flag" inv auditor "$(A FlagDuplicateScan r-$RUN-f1 $B $SH 2 2026-12-20T10:00:00Z)"
has "flag stores the scan count" '\\"scanCount\\":2'
expect_err "a repeated scan count is refused as stale" ERR_STALE_SCAN inv auditor "$(A FlagDuplicateScan r-$RUN-f2 $B $SH 2 2026-12-20T10:00:00Z)"
expect_ok "a higher scan count raises the flag" inv auditor "$(A FlagDuplicateScan r-$RUN-f3 $B $SH 3 2026-12-20T10:00:00Z)"
expect_err "manufacturer cannot raise scan flags" ERR_ROLE_NOT_ALLOWED inv manufacturer "$(A FlagDuplicateScan r-$RUN-f4 $B $SH 4 2026-12-20T10:00:00Z)"
expect_err "flag for an unknown batch is refused" ERR_NOT_FOUND inv auditor "$(A FlagDuplicateScan r-$RUN-f5 NO-SUCH $SH 2 2026-12-20T10:00:00Z)"
expect_ok "verification after flagging" cc_query pharmacy "$(A VerifyIdentifier $B)"
has "verification counts one flagged serial" '"flaggedSerials":1'

echo "=== listings behind the dashboards"
expect_ok "wholesaler lists its holdings" cc_query wholesaler '{"function":"ListHoldings","Args":[]}'
has "the wholesaler's holdings include the batch" "$B"
expect_ok "wholesaler lists incoming shipments" cc_query wholesaler '{"function":"ListIncoming","Args":[]}'
has "the 20-unit shipment is still pending" "T3-$RUN"
expect_err "auditors have no stock to list" ERR_ROLE_NOT_ALLOWED cc_query auditor '{"function":"ListHoldings","Args":[]}'

echo "=== listings behind the dashboards"
expect_ok "wholesaler lists its holdings" cc_query wholesaler '{"function":"ListHoldings","Args":[]}'
has "the wholesaler's holdings include the batch" "$B"
expect_ok "wholesaler lists incoming shipments" cc_query wholesaler '{"function":"ListIncoming","Args":[]}'
has "the 20-unit shipment is still pending" "T3-$RUN"
expect_err "auditors have no stock to list" ERR_ROLE_NOT_ALLOWED cc_query auditor '{"function":"ListHoldings","Args":[]}'

echo "=== conservation on the live ledger"
expect_ok "read custody" cc_query auditor "$(A VerifyIdentifier $B)"
total="$(jq '[.custody[] | .availableQty + .inTransitOutQty + .damagedQty + .disputedQty] | add' <<<"$OUT" 2>/dev/null || echo bad)"
[ "$total" = "1000" ] && pass "available + in transit + damaged + disputed = 1000 (initial quantity)" || fail "conservation: got '$total', expected 1000" "$OUT"

echo "=== summary: $PASSED passed, $FAILED failed. Log: $LOG"
[ "$FAILED" -eq 0 ] && echo "E2E OK" || { echo "E2E FAILED"; exit 1; }
