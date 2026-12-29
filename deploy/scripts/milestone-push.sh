#!/usr/bin/env bash
# Run the tests, tag the current commit as a milestone, and push it to GitHub.
# Usage: deploy/scripts/milestone-push.sh <tag> "<message>"
#   e.g. deploy/scripts/milestone-push.sh m4-chaincode-core "Chaincode rules and contract layers"
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
tag="${1:?tag required, e.g. m4-chaincode-core}"
msg="${2:?message required}"

echo "== Go tests (chaincode)"
(cd fabric/chaincode/pharmachain && go test ./... -count=1)
if [ -d bridge/api ]; then
  echo "== Go tests (bridge)"
  (cd bridge && go test ./api ./config -count=1)
fi
if [ -d ml/.venv ] && [ -d ml/tests ]; then
  echo "== ML tests"
  (source ml/.venv/bin/activate && cd ml && python -m pytest -q)
fi
if [ -d ml/.venv ] && [ -d backend/tests ]; then
  echo "== Backend tests"
  (source ml/.venv/bin/activate && cd backend && python -m pytest -q)
fi

if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "You have uncommitted changes. Commit them first, then re-run." >&2
  exit 1
fi
if git rev-parse -q --verify "refs/tags/$tag" >/dev/null; then
  echo "Tag $tag already exists." >&2
  exit 1
fi
git tag -a "$tag" -m "$msg"
git push origin main --follow-tags
echo "Pushed $(git rev-parse --short HEAD) and tag $tag"
