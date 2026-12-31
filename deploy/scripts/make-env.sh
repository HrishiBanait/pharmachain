#!/usr/bin/env bash
# Writes deploy/.env with fresh random secrets.
#   deploy/scripts/make-env.sh [public-url]      FORCE=1 replaces an existing file; DEPLOY_DIR overrides the target directory
# Replacing the file after the database exists changes PG_PASSWORD and the database will refuse the new one (see docs/DEPLOYMENT.md).
set -euo pipefail
DEPLOY_DIR="${DEPLOY_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
URL="${1:-http://127.0.0.1:8080}"
OUT="$DEPLOY_DIR/.env"
if [ -e "$OUT" ] && [ "${FORCE:-0}" != 1 ]; then
  echo "$OUT already exists (FORCE=1 replaces it and the old secrets are lost)"
  exit 1
fi
command -v openssl >/dev/null || { echo "openssl is required"; exit 1; }
umask 077
cat > "$OUT" <<ENV
PG_PASSWORD=$(openssl rand -hex 24)
BRIDGE_TOKEN=$(openssl rand -hex 24)
PHARMACHAIN_JWT_SECRET=$(openssl rand -hex 32)
PHARMACHAIN_SERIAL_PEPPER=$(openssl rand -hex 32)
PHARMACHAIN_PUBLIC_URL=$URL
BRIDGE_UID=$(id -u)
BRIDGE_GID=$(id -g)
PUBLIC_BIND=127.0.0.1
PUBLIC_PORT=8080
NGINX_CONF=nginx.conf
ENV
chmod 600 "$OUT"
echo "wrote $OUT (permissions 600). Keep it out of version control."
