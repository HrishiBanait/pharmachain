#!/usr/bin/env bash
# Stage 2: channel block, orderer + peers (Docker), channel join. Requires stage 1 (CAs and identities).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env
[ -d organizations/peerOrganizations ] || { echo "run ca-up.sh and enroll-identities.sh first"; exit 1; }
./scripts/channel-block.sh
./scripts/gen-compose-net.sh
docker compose -f docker/docker-compose-net.yaml up -d
./scripts/join-channel.sh
