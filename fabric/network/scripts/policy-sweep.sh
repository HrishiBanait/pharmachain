#!/usr/bin/env bash
# Measures the cost of the chaincode endorsement policy OutOf(N, five organizations) for N in POLICIES (default: 2 3 5) with configuration B.
# Usage: BASE_SEQ=<committed sequence> CC_VERSION=<committed version> BRIDGE_TOKEN=... ./scripts/policy-sweep.sh
# The baseline policy (2 of 5) is restored at the end, at the next free sequence number.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env
: "${BASE_SEQ:?set BASE_SEQ to the currently committed chaincode sequence}"
: "${CC_VERSION:?set CC_VERSION to the committed chaincode version}"
: "${BRIDGE_TOKEN:?set BRIDGE_TOKEN}"
REPO="$(cd ../.. && pwd)"; seq="$BASE_SEQ"
for n in ${POLICIES:-2 3 5}; do
  seq=$((seq + 1))
  echo "== policy OutOf($n, 5 organizations), sequence $seq"
  CC_VERSION="$CC_VERSION" CC_SEQUENCE="$seq" CC_ENDORSE_MIN="$n" ./scripts/cc-approve-commit.sh | tail -2
  sleep 15   # let the peers' gateway services pick up the new definition
  (cd "$REPO" && PYTHONPATH=backend/src:ml/src:. python -m benchmarks.run --plan benchmarks/plans/policy.json --configs B --out benchmarks/results --note "policy=$n")
done
seq=$((seq + 1))
echo "== restoring the baseline policy OutOf(2, 5), sequence $seq"
CC_VERSION="$CC_VERSION" CC_SEQUENCE="$seq" CC_ENDORSE_MIN=2 ./scripts/cc-approve-commit.sh | tail -2
echo "final committed sequence: $seq (use BASE_SEQ=$seq next time)"
