#!/usr/bin/env bash
# Checks a running deployment through its public address. Usage: BASE_URL=http://127.0.0.1:8080 deploy/scripts/smoke-deployed.sh
set -uo pipefail
BASE="${BASE_URL:-http://127.0.0.1:8080}"
PASS=0; FAIL=0
ok()  { echo "PASS: $1"; PASS=$((PASS + 1)); }
bad() { echo "FAIL: $1"; FAIL=$((FAIL + 1)); }
status() { curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$@"; }
body()   { curl -s --max-time 15 "$@"; }
hdrs()   { curl -s -D - -o /dev/null --max-time 15 "$@" | tr -d '\r'; }

if [ "$(status "$BASE/")" = 200 ] && body "$BASE/" | grep -q 'id="root"'; then ok "front page is served"; else bad "front page is served"; fi
if [ "$(status "$BASE/some/deep/link")" = 200 ]; then ok "deep links fall back to the application"; else bad "deep links fall back to the application"; fi
if [ "$(status "$BASE/api/health")" = 200 ] && body "$BASE/api/health" | grep -q '"status":"ok"'; then ok "backend is healthy through the proxy"; else bad "backend is healthy through the proxy"; fi
if hdrs "$BASE/" | grep -qi "^content-security-policy:.*default-src 'self'"; then ok "content security policy is set"; else bad "content security policy is set"; fi
if hdrs "$BASE/" | grep -qi "^x-content-type-options: nosniff"; then ok "nosniff header is set"; else bad "nosniff header is set"; fi
if hdrs "$BASE/" | grep -Eqi '^server: nginx/'; then bad "the server does not reveal its version"; else ok "the server does not reveal its version"; fi
if [ "$(status "$BASE/api/audit/rejected")" = 401 ]; then ok "protected routes refuse anonymous requests"; else bad "protected routes refuse anonymous requests"; fi
if [ "$(status -X POST -H 'Content-Type: application/json' -d '{"username":"nobody","password":"wrong-password"}' "$BASE/api/auth/login")" = 401 ]; then ok "a wrong login is refused"; else bad "a wrong login is refused"; fi
if [ "$(status "$BASE/api/v/AAAAAAAAAAAAAAAAAAAAAAAAAA")" = 404 ]; then ok "an unknown pack is reported as not registered"; else bad "an unknown pack is reported as not registered"; fi

echo "=== $PASS passed, $FAIL failed"
if [ "$FAIL" -eq 0 ]; then echo "SMOKE TEST PASSED"; else echo "SMOKE TEST FAILED"; fi
[ "$FAIL" -eq 0 ]
