#!/usr/bin/env bash
# Approves the chaincode definition for every organization and commits it with the signature policy
# OutOf(CC_ENDORSE_MIN, <all five organizations' peers>). Reads generated/chaincode/<name>.packageid.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env; source scripts/lib-cli.sh
export PATH="$FABRIC_BIN:$PATH"
PKGID="$(cat "generated/chaincode/$CC_NAME.packageid")"
POLICY="$(signature_policy "$CC_ENDORSE_MIN")"
echo "package id: $PKGID"; echo "policy:     $POLICY"
COMMON=(--channelID "$CHANNEL_NAME" --name "$CC_NAME" --version "$CC_VERSION" --sequence "$CC_SEQUENCE" --signature-policy "$POLICY")
ORD=(-o "localhost:$ORDERER_PORT" --ordererTLSHostnameOverride "orderer.$DOMAIN" --tls --cafile "$ORDERER_TLS_CA")

for o in "${ORGS[@]}"; do
  echo "== approve for $o"
  retry_leader peer_as "$o" Admin lifecycle chaincode approveformyorg "${ORD[@]}" "${COMMON[@]}" --package-id "$PKGID" 2>&1 | tail -2
done
sleep 2
echo "== commit readiness"
ready="$(peer_as manufacturer Admin lifecycle chaincode checkcommitreadiness "${COMMON[@]}" --output json)"
echo "$ready"
n="$(grep -o ': *true' <<<"$ready" | wc -l)"
[ "$n" -eq "${#ORGS[@]}" ] || { echo "FAIL: only $n of ${#ORGS[@]} organizations approved"; exit 1; }
echo "== commit"
mapfile -t FLAGS < <(peer_flags "${ORGS[@]}")
retry_leader peer_as manufacturer Admin lifecycle chaincode commit "${ORD[@]}" "${COMMON[@]}" "${FLAGS[@]}" 2>&1 | tail -2
sleep 2
echo "== committed definition"
peer_as manufacturer Admin lifecycle chaincode querycommitted --channelID "$CHANNEL_NAME" --name "$CC_NAME"
echo "COMMIT OK"
