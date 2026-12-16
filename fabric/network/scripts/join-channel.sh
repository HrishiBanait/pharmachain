#!/usr/bin/env bash
# Creates the channel on the orderer (channel participation API) and joins every peer. Host-side only:
# it talks to localhost ports, so it works for Docker containers and for natively started nodes.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env
export PATH="$FABRIC_BIN:$PATH"
BLOCK="$PWD/generated/channel/$CHANNEL_NAME.block"
[ -f "$BLOCK" ] || ./scripts/channel-block.sh
OD="$PWD/organizations/ordererOrganizations/$DOMAIN/orderers/orderer.$DOMAIN/tls"
osn() { osnadmin "$@" -o "localhost:$ORDERER_ADMIN_PORT" --ca-file "$OD/ca.crt" --client-cert "$OD/server.crt" --client-key "$OD/server.key"; }

echo "== orderer: join channel $CHANNEL_NAME"
for i in $(seq 1 20); do
  if out="$(osn channel join --channelID "$CHANNEL_NAME" --config-block "$BLOCK" 2>&1)"; then echo "$out" | tail -2; break; fi
  grep -q "already exists" <<<"$out" && { echo "channel already on the orderer"; break; }
  [ "$i" -eq 20 ] && { echo "$out"; echo "orderer join failed"; exit 1; }
  sleep 2
done

peer_cli() { # org, then peer arguments
  local o=$1; shift; local dom="$o.$DOMAIN" base="$PWD/organizations/peerOrganizations/$o.$DOMAIN"
  FABRIC_CFG_PATH="$FABRIC_CFG_DIR" CORE_PEER_TLS_ENABLED=true CORE_PEER_LOCALMSPID="${ORG_MSP[$o]}" \
  CORE_PEER_MSPCONFIGPATH="$base/users/Admin@$dom/msp" CORE_PEER_TLS_ROOTCERT_FILE="$base/peers/peer0.$dom/tls/ca.crt" \
  CORE_PEER_ADDRESS="localhost:${PEER_PORT[$o]}" peer "$@"
}
FAILED=0
for o in "${ORGS[@]}"; do
  echo "== peer0.$o: join"
  ok=0
  for i in $(seq 1 15); do
    out="$(peer_cli "$o" channel join -b "$BLOCK" 2>&1)" && { ok=1; break; }
    grep -q "already exists" <<<"$out" && { ok=1; break; }
    sleep 2
  done
  [ "$ok" -eq 1 ] && echo "joined" || { echo "$out" | tail -3; echo "FAIL: peer0.$o could not join"; FAILED=1; }
done
echo "== verification"
for o in "${ORGS[@]}"; do
  h="$(peer_cli "$o" channel getinfo -c "$CHANNEL_NAME" 2>&1 | grep -o '"height":[0-9]*' | head -1 | cut -d: -f2 || true)"
  if [ -n "$h" ] && [ "$h" -ge 1 ]; then echo "PASS: peer0.$o on $CHANNEL_NAME, height $h"; else echo "FAIL: peer0.$o not on $CHANNEL_NAME"; FAILED=1; fi
done
osn channel list | head -8
[ "$FAILED" -eq 0 ] && echo "CHANNEL OK" || { echo "CHANNEL SETUP FAILED"; exit 1; }
