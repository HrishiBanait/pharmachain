#!/usr/bin/env bash
# Fails if the repository tracks secrets or oversized files. Run it inside the repository (also used by CI).
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
MAX_BYTES=$(( ${MAX_FILE_MB:-25} * 1024 * 1024 ))
fail=0
if git ls-files | grep -Eq '(^|/)organizations/'; then echo "FAIL: crypto material under organizations/ is tracked"; fail=1; fi
if git ls-files | grep -Eq '(^|/)\.env($|\.)'; then echo "FAIL: an .env file is tracked"; fail=1; fi
while IFS= read -r f; do
  [ -f "$f" ] || continue
  if grep -Iq -e '-----BEGIN [A-Z ]*PRIVATE KEY-----' -- "$f"; then echo "FAIL: private key material in $f"; fail=1; fi
  size=$(wc -c < "$f")
  if [ "$size" -gt "$MAX_BYTES" ]; then echo "FAIL: $f is $size bytes (limit $MAX_BYTES)"; fail=1; fi
done < <(git ls-files)
if [ "$fail" -eq 0 ]; then echo "HYGIENE OK"; fi
exit "$fail"
