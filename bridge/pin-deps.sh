#!/usr/bin/env bash
# Pins the Fabric Gateway client and gRPC to the versions used by the Fabric sample gateway application on this machine
# (that sample is known to work with your Fabric release), then builds and tests. Run once from this directory.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
SAMPLE_DIR="${SAMPLE_DIR:-$HOME/pharmachain-spike/fabric-samples/asset-transfer-basic/application-gateway-go}"
[ -f "$SAMPLE_DIR/go.mod" ] || { echo "sample go.mod not found in $SAMPLE_DIR (set SAMPLE_DIR)"; exit 1; }
sample_go="$(awk '/^go /{print $2; exit}' "$SAMPLE_DIR/go.mod")"
mapfile -t MODS < <(grep -E '^[[:space:]]*(github.com/hyperledger/|google.golang.org/grpc )' "$SAMPLE_DIR/go.mod" | awk '{print $1"@"$2}')
[ "${#MODS[@]}" -gt 0 ] || { echo "no Fabric/gRPC modules found in the sample go.mod"; exit 1; }
echo "sample go directive: $sample_go"; echo "pinning:"; printf '  %s\n' "${MODS[@]}"
if grep -q 'grpc\.Dial(' "$SAMPLE_DIR"/*.go 2>/dev/null && ! grep -q 'grpc\.NewClient(' "$SAMPLE_DIR"/*.go 2>/dev/null; then
  sed -i 's/grpc\.NewClient(/grpc.Dial(/' gateway.go
  echo "the sample uses grpc.Dial (older gRPC): switched gateway.go to grpc.Dial"
fi
[ "${DRY_RUN:-0}" = 1 ] && { echo "(dry run)"; exit 0; }
for m in "${MODS[@]}"; do go get "$m"; done
go mod tidy
our_go="$(awk '/^go /{print $2; exit}' go.mod)"
echo "go directive: ours $our_go, sample $sample_go"
go build ./... && go vet ./... && go test ./api ./config -count=1 && echo "BUILD OK"
