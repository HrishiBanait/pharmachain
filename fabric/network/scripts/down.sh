#!/usr/bin/env bash
# Stop the CAs and delete all generated crypto material (it is root-owned, so remove it via Docker).
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[ -f docker/docker-compose-ca.yaml ] && docker compose -f docker/docker-compose-ca.yaml down --volumes --remove-orphans
docker run --rm -v "$PWD:/data" busybox sh -c 'cd /data && rm -rf organizations docker/docker-compose-ca.yaml'
echo "network torn down"
