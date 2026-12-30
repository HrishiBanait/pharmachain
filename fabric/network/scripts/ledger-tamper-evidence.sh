#!/usr/bin/env bash
# Exports every block from two peers' ledgers (via the qscc system chaincode), verifies each hash chain offline, compares the two copies,
# and demonstrates that tampering is detected. Log: docs/evidence/tamper-evidence-<time>.log
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env; source scripts/lib-cli.sh
export PATH="$FABRIC_BIN:$PATH"
command -v xxd >/dev/null || { echo "xxd is required"; exit 1; }
REPO="$(cd ../.. && pwd)"; mkdir -p "$REPO/docs/evidence"
LOG="$REPO/docs/evidence/tamper-evidence-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1
WORK="$(mktemp -d)"; SRC="${EXPORT_ORGS:-manufacturer auditor}"
dirs=()
for o in $SRC; do
  mkdir -p "$WORK/$o"; dirs+=("$WORK/$o")
  h="$(peer_as "$o" Admin channel getinfo -c "$CHANNEL_NAME" 2>&1 | grep -o '"height":[0-9]*' | head -1 | cut -d: -f2)"
  [ -n "$h" ] || { echo "cannot read the ledger height of $o"; exit 1; }
  echo "peer0.$o: exporting $h blocks"
  for ((n = 0; n < h; n++)); do
    peer_as "$o" Admin chaincode query -C "$CHANNEL_NAME" -n qscc -c "{\"Args\":[\"GetBlockByNumber\",\"$CHANNEL_NAME\",\"$n\"]}" --hex \
      | tr -d '\n' | xxd -r -p > "$WORK/$o/$n.block"
  done
done
python3 "$REPO/backend/scripts/verify_chain.py" verify "${dirs[@]}"
python3 "$REPO/backend/scripts/verify_chain.py" demo "${dirs[0]}"
echo "TAMPER EVIDENCE OK. Log: $LOG"
