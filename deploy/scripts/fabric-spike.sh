#!/usr/bin/env bash
# PharmaChain Fabric feasibility spike.
# Usage: FABRIC_VERSION=2.5.16 CA_VERSION=1.5.17 ./deploy/scripts/fabric-spike.sh
set -euo pipefail

: "${FABRIC_VERSION:?Set FABRIC_VERSION, e.g. 2.5.16}"
CA_VERSION="${CA_VERSION:-}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SPIKE_DIR="${SPIKE_DIR:-$HOME/pharmachain-spike-${FABRIC_VERSION}}"
LOG_DIR="${REPO_ROOT}/docs/evidence"
mkdir -p "$LOG_DIR" "$SPIKE_DIR"
LOG="${LOG_DIR}/fabric-spike-${FABRIC_VERSION}-$(date +%Y%m%d-%H%M%S).log"
exec > >(tee -a "$LOG") 2>&1

echo "== Environment =="
date -u; uname -a; nproc; free -h
docker --version; docker compose version

cd "$SPIKE_DIR"
if [ ! -f install-fabric.sh ]; then
  curl -sSLO https://raw.githubusercontent.com/hyperledger/fabric/main/scripts/install-fabric.sh
  chmod +x install-fabric.sh
fi
CA_ARGS=()
[ -n "$CA_VERSION" ] && CA_ARGS=(--ca-version "$CA_VERSION")
# The installer tags Docker images as 'latest', so pull them for the chosen version on every run.
./install-fabric.sh --fabric-version "$FABRIC_VERSION" "${CA_ARGS[@]}" docker
if [ ! -d fabric-samples ]; then
  ./install-fabric.sh --fabric-version "$FABRIC_VERSION" "${CA_ARGS[@]}" samples binary
fi

echo "== Versions =="
fabric-samples/bin/peer version || true
docker images | grep hyperledger || true

cd fabric-samples/test-network
./network.sh down
./network.sh up createChannel -ca
./network.sh deployCC -ccn basic -ccp ../asset-transfer-basic/chaincode-go -ccl go

echo "== Sample chaincode go.mod =="
head -5 ../asset-transfer-basic/chaincode-go/go.mod

export PATH="${PWD}/../bin:$PATH"
export FABRIC_CFG_PATH="${PWD}/../config/"
export CORE_PEER_TLS_ENABLED=true
export CORE_PEER_LOCALMSPID=Org1MSP
export CORE_PEER_TLS_ROOTCERT_FILE="${PWD}/organizations/peerOrganizations/org1.example.com/peers/peer0.org1.example.com/tls/ca.crt"
export CORE_PEER_MSPCONFIGPATH="${PWD}/organizations/peerOrganizations/org1.example.com/users/Admin@org1.example.com/msp"
export CORE_PEER_ADDRESS=localhost:7051

invoke() {
  peer chaincode invoke -o localhost:7050 --ordererTLSHostnameOverride orderer.example.com --tls \
    --cafile "${PWD}/organizations/ordererOrganizations/example.com/orderers/orderer.example.com/msp/tlscacerts/tlsca.example.com-cert.pem" \
    -C mychannel -n basic \
    --peerAddresses localhost:7051 --tlsRootCertFiles "${PWD}/organizations/peerOrganizations/org1.example.com/peers/peer0.org1.example.com/tls/ca.crt" \
    --peerAddresses localhost:9051 --tlsRootCertFiles "${PWD}/organizations/peerOrganizations/org2.example.com/peers/peer0.org2.example.com/tls/ca.crt" \
    -c "$1"
}

echo "== InitLedger =="
invoke '{"function":"InitLedger","Args":[]}'; sleep 3
echo "== GetAllAssets =="
peer chaincode query -C mychannel -n basic -c '{"Args":["GetAllAssets"]}'
echo "== TransferAsset (needs Org1 + Org2 endorsement) =="
invoke '{"function":"TransferAsset","Args":["asset6","Christopher"]}'; sleep 3
echo "== ReadAsset =="
peer chaincode query -C mychannel -n basic -c '{"Args":["ReadAsset","asset6"]}'

echo "== Footprint =="
docker ps --format 'table {{.Names}}\t{{.Image}}'
docker stats --no-stream
free -h

./network.sh down
echo "SPIKE COMPLETE. Log: $LOG"
