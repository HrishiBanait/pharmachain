#!/usr/bin/env bash
# Runs every automated suite and prints one line per suite. Needs Go, Node and the Python environment in ml/.venv.
# RUN_E2E=1 also runs the browser tests (needs Playwright's Chromium).
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
[ -f ml/.venv/bin/activate ] || { echo "create the Python environment first: python3 -m venv ml/.venv && pip install -r backend/requirements.txt"; exit 2; }
source ml/.venv/bin/activate
fails=0
run() {
  local name="$1"; shift
  local out
  if out="$("$@" 2>&1)"; then echo "PASS: $name"; else echo "FAIL: $name"; echo "$out" | tail -15; fails=$((fails + 1)); fi
}
run "repository hygiene" deploy/scripts/check-hygiene.sh
run "chaincode" bash -c 'cd fabric/chaincode/pharmachain && go vet ./... && go test ./... -count=1'
run "bridge" bash -c 'cd bridge && go vet ./api ./config ./cmd/... && go test ./api ./config -count=1'
run "machine learning" bash -c 'cd ml && python -m pytest -q'
run "backend" bash -c 'cd backend && python -m pytest -q'
run "benchmarks" bash -c 'cd benchmarks && python -m pytest -q'
run "frontend" bash -c 'cd frontend && npm run typecheck && npm test && npm run build'
[ "${RUN_E2E:-0}" = 1 ] && run "browser tests" bash -c 'cd frontend && npm run e2e'
if [ "$fails" -eq 0 ]; then echo "ALL SUITES PASSED"; else echo "$fails SUITE(S) FAILED"; fi
exit "$fails"
