#!/usr/bin/env bash
# Produces every recorded piece of evidence in order and prints a summary. Preconditions (docs/DEPLOYMENT.md, "Running the experiments"):
#   Fabric network up with the chaincode committed; bridge running; BRIDGE_TOKEN exported;
#   backend running in DEVELOPMENT-HEADER mode at BASE_URL (PHARMACHAIN_DEV_AUTH=1, no JWT secret) with serial support enabled.
# Options (environment): PLAN=quick|full (default quick), SKIP="tamper bench", DRY_RUN=1 (print the plan, run nothing), BASE_URL.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
[ -f ml/.venv/bin/activate ] && source ml/.venv/bin/activate
export PYTHONPATH="backend/src:ml/src:."
TS="$(date +%Y%m%d-%H%M%S)"; DAY="$(date +%Y%m%d)"
PLAN="${PLAN:-quick}"; BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"; DRY="${DRY_RUN:-0}"; SKIP=" ${SKIP:-} "
if [ "$PLAN" = full ]; then BENCH_TX="${BENCH_TX:-1000}"; BENCH_CONC="${BENCH_CONC:-16}"; else BENCH_TX="${BENCH_TX:-100}"; BENCH_CONC="${BENCH_CONC:-4}"; fi
RESULTS=()

step() {
  local name="$1" desc="$2" fn="$3"
  if [[ "$SKIP" == *" $name "* ]]; then RESULTS+=("SKIP  $name"); return; fi
  echo "== $name: $desc"
  if [ "$DRY" = 1 ]; then RESULTS+=("DRY   $name"); return; fi
  if "$fn"; then RESULTS+=("PASS  $name"); else RESULTS+=("FAIL  $name"); fi
}

do_e2e()      { (cd fabric/network && ./scripts/e2e-test.sh | tail -3); }
do_demo()     { local b; b="$(grep -oh 'B-[0-9]*' docs/evidence/e2e-5org-*.log 2>/dev/null | tail -1)"
                [ -n "$b" ] || { echo "no batch id in docs/evidence/e2e-5org-*.log: run the e2e step first"; return 1; }
                python backend/scripts/live_demo.py --base-url "$BASE_URL" --batch "$b" --log "docs/evidence/live-demo-$TS.log"; }
do_security() { python backend/scripts/security_evidence.py --base-url "$BASE_URL" --out "docs/evidence/security-$TS.md"; }
do_tamper()   { fabric/network/scripts/ledger-tamper-evidence.sh; }
do_bench()    { python -m benchmarks.run --plan "benchmarks/plans/$PLAN.json" --configs A,B,C,D --out benchmarks/results --note "$PLAN run $TS" \
                && python -m benchmarks.analyze "$(ls -t benchmarks/results/raw-$PLAN-*.jsonl | head -1)" --out "docs/evidence/benchmarks-$DAY"; }
do_index()    { python backend/scripts/evidence_index.py; }
do_fill()     { python backend/scripts/fill_values.py --bench-tx "$BENCH_TX" --bench-conc "$BENCH_CONC"; }
do_render()   { python backend/scripts/render_manuscript.py; }

step e2e      "fabric/network/scripts/e2e-test.sh (real network, role-attribute users)" do_e2e
step demo     "backend/scripts/live_demo.py against $BASE_URL" do_demo
step security "backend/scripts/security_evidence.py against $BASE_URL (nine cases)" do_security
step tamper   "fabric/network/scripts/ledger-tamper-evidence.sh" do_tamper
step bench    "benchmarks/plans/$PLAN.json, configurations A-D, then the analysis" do_bench
step index    "docs/EVIDENCE.md" do_index
step fill     "docs/manuscript/values.json from the evidence files (benchmark cell $BENCH_TX tx, $BENCH_CONC clients)" do_fill
step render   "docs/manuscript/manuscript.md (draft)" do_render

echo; echo "== summary"
printf '%s\n' "${RESULTS[@]}"
fails=$(printf '%s\n' "${RESULTS[@]}" | grep -c '^FAIL' || true)
if [ "$fails" -eq 0 ]; then echo "EVIDENCE RUN COMPLETE"; else echo "$fails STEP(S) FAILED"; fi
exit "$fails"
