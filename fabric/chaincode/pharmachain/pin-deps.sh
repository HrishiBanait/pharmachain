#!/usr/bin/env bash
# Pins the Hyperledger Fabric Go libraries to the versions used by the Fabric sample chaincode on this machine, because
# the chaincode is built inside Fabric's builder image whose Go version limits what we can require. Run once from this
# directory AFTER the adapter files (main.go, ...) are present; commit go.mod and go.sum afterwards.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
SAMPLE="${SAMPLE_GOMOD:-$HOME/pharmachain-spike/fabric-samples/asset-transfer-basic/chaincode-go/go.mod}"
[ -f "$SAMPLE" ] || { echo "sample go.mod not found: $SAMPLE (set SAMPLE_GOMOD)"; exit 1; }
sample_go="$(awk '/^go /{print $2; exit}' "$SAMPLE")"
mapfile -t MODS < <(grep -E '^[[:space:]]*github.com/hyperledger/' "$SAMPLE" | awk '{print $1"@"$2}')
[ "${#MODS[@]}" -gt 0 ] || { echo "no github.com/hyperledger modules found in $SAMPLE"; exit 1; }
echo "sample go directive: $sample_go"; echo "pinning:"; printf '  %s\n' "${MODS[@]}"
if ! printf '%s\n' "${MODS[@]}" | grep -q 'fabric-contract-api-go/v2@'; then
  sed -i 's#fabric-contract-api-go/v2/contractapi#fabric-contract-api-go/contractapi#' ./*.go
  echo "the sample uses the v1 contract API: switched the adapter imports to the v1 path"
fi
[ "${DRY_RUN:-0}" = 1 ] && { echo "(dry run)"; exit 0; }
for m in "${MODS[@]}"; do go get "$m"; done
go mod tidy
our_go="$(awk '/^go /{print $2; exit}' go.mod)"
echo "go directive: ours $our_go, sample $sample_go"
if [ "$(printf '%s\n%s\n' "$our_go" "$sample_go" | sort -V | tail -1)" != "$sample_go" ]; then
  echo "WARNING: our go directive is newer than the sample's. Fabric's chaincode builder may reject it. Send this output to the assistant."
fi
go build ./... && go vet ./... && echo "BUILD OK"
