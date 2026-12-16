#!/usr/bin/env bash
# Packages the chaincode and installs it on every peer (the peers build it in Docker). Needs Go and network access
# on the host for `go mod vendor`. Writes generated/chaincode/<name>.packageid.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env; source scripts/lib-cli.sh
export PATH="$FABRIC_BIN:$PATH"
CC_PATH="$(cd ../chaincode/pharmachain && pwd)"
mkdir -p generated/chaincode
echo "== vendoring dependencies"; (cd "$CC_PATH" && go mod vendor)
PKG="generated/chaincode/$CC_NAME.tar.gz"
echo "== package"; peer_as manufacturer Admin lifecycle chaincode package "$PKG" --path "$CC_PATH" --lang golang --label "${CC_NAME}_${CC_VERSION}"
for o in "${ORGS[@]}"; do
  echo "== install on peer0.$o (the peer builds the chaincode image; this can take a few minutes)"
  peer_as "$o" Admin lifecycle chaincode install "$PKG"
done
PKGID="$(peer_as manufacturer Admin lifecycle chaincode calculatepackageid "$PKG")"
echo "$PKGID" > "generated/chaincode/$CC_NAME.packageid"
echo "package id: $PKGID"
