#!/usr/bin/env bash
# Stops the orderer and peers and deletes their ledgers and the channel block (keeps CAs and identities).
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[ -f docker/docker-compose-net.yaml ] && docker compose -f docker/docker-compose-net.yaml down --volumes --remove-orphans
rm -rf generated
echo "orderer and peers removed"
