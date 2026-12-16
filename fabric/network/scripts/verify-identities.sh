#!/usr/bin/env bash
# Checks that the expected MSP/TLS files exist and that application and admin certificates carry
# the correct role attribute, while peer certificates carry none.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env
ORGDIR="$PWD/organizations"
FAILED=0
pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*"; FAILED=1; }
role_of() { openssl x509 -in "$1" -noout -text 2>/dev/null | grep -o '"role":"[^"]*"' | head -1 | cut -d'"' -f4; }

for o in "${ORGS[@]}"; do
  dom="$o.$DOMAIN"; base="$ORGDIR/peerOrganizations/$dom"
  for f in "$base/msp/config.yaml" "$base/peers/peer0.$dom/tls/server.crt" "$base/peers/peer0.$dom/tls/server.key" \
           "$base/peers/peer0.$dom/msp/signcerts/cert.pem" "$base/msp/tlscacerts/ca.crt"; do
    [ -f "$f" ] && pass "$o file $(basename "$f")" || fail "$o missing $f"
  done
  for who in "appuser@$dom" "Admin@$dom"; do
    cert="$base/users/$who/msp/signcerts/cert.pem"
    got="$(role_of "$cert")"
    [ "$got" = "$o" ] && pass "$who has role=$got" || fail "$who role is '${got:-none}', expected '$o'"
  done
  peer_role="$(role_of "$base/peers/peer0.$dom/msp/signcerts/cert.pem")"
  [ -z "$peer_role" ] && pass "peer0.$dom carries no role attribute" || fail "peer0.$dom unexpectedly has role=$peer_role"
done
od="$ORGDIR/ordererOrganizations/$DOMAIN"
for f in "$od/orderers/orderer.$DOMAIN/tls/server.crt" "$od/orderers/orderer.$DOMAIN/msp/signcerts/cert.pem" "$od/users/Admin@$DOMAIN/msp/signcerts/cert.pem"; do
  [ -f "$f" ] && pass "orderer file $(basename "$(dirname "$(dirname "$f")")")/$(basename "$f")" || fail "orderer missing $f"
done
[ "$FAILED" -eq 0 ] && echo "IDENTITIES OK" || { echo "IDENTITY CHECK FAILED"; exit 1; }
