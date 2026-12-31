# Runbook

## Start order
1. Docker running. Network identities and nodes (once per fresh machine):
   `cd fabric/network && ./scripts/ca-up.sh && ./scripts/enroll-identities.sh && ./scripts/verify-identities.sh && ./scripts/net-up.sh`
2. Chaincode: `./scripts/cc-package-install.sh && ./scripts/cc-approve-commit.sh && ./scripts/e2e-test.sh` (end-to-end check; ends with `E2E OK`).
3. Database (optional PostgreSQL): `docker compose -f deploy/postgres/docker-compose.yml up -d --wait`, then `cd backend && alembic upgrade head`.
4. Bridge: `cd bridge && BRIDGE_TOKEN=... FABRIC_NETWORK_DIR=$PWD/../fabric/network go run .`
5. Backend: `backend/run-dev.sh` (development) with the variables below.
6. Frontend: `cd frontend && npm run dev`.

## Environment variables
| Variable | Used by | Meaning |
|---|---|---|
| `BRIDGE_TOKEN` | bridge, backend | shared secret, at least 16 characters (bridge) |
| `FABRIC_NETWORK_DIR` | bridge | path to `fabric/network` |
| `DATABASE_URL` | backend | SQLAlchemy URL; non-SQLite databases must be migrated first |
| `PHARMACHAIN_JWT_SECRET` | backend | at least 32 characters; enables login |
| `PHARMACHAIN_DEV_AUTH=1` | backend | trusts request headers; development only; cannot be combined with the JWT secret |
| `PHARMACHAIN_SERIAL_PEPPER` | backend | at least 32 characters; enables serialized packs and QR codes |
| `PHARMACHAIN_PUBLIC_URL` | backend | origin printed in QR codes (the frontend's address) |
| `MODEL_DIR` | backend | trained model directory (default `../ml/reports/models`) |

Generate secrets with `openssl rand -hex 32`. Never commit them. `fabric/network/organizations/` holds private keys and is git-ignored.

## Operations
- Users: `python -m pharmaback.cli create-user|list-users|deactivate-user|activate-user` (or the Participants page as an auditor).
- Organizations: `set-org`, `list-orgs`; the ledger-side status is set on the Participants page.
- Update the chaincode: `CC_VERSION=<new> CC_SEQUENCE=<previous+1>` for `cc-package-install.sh` and `cc-approve-commit.sh`, then restart the bridge.
- Verify the ledger was not rewritten: `fabric/network/scripts/ledger-tamper-evidence.sh`.
- Refresh the evidence index: `python backend/scripts/evidence_index.py`.
- Back up: PostgreSQL with `pg_dump`; the Fabric ledgers are the Docker volumes of the peers and the orderer; keep `fabric/network/organizations/` in an encrypted store.
- Tear down: `fabric/network/scripts/net-down.sh` (keeps identities), `down.sh` (deletes ALL keys).

## Troubleshooting
| Symptom | Cause and fix |
|---|---|
| `SERVICE_UNAVAILABLE ... no Raft leader` right after channel creation | the single-node orderer needs a few seconds; the scripts retry |
| `ERR_NOT_PARTICIPANT` for every organization after setup | registrations were submitted without waiting for commit (read conflicts); resubmit one at a time with `--waitForEvent` |
| HTTP 503 `ERR_MVCC_CONFLICT` | many writers hit the same batch; the bridge already retried; retry later |
| HTTP 502 `BRIDGE_UNAVAILABLE` | the outcome may be unknown: check the stock and incoming lists before resubmitting; resubmitting the same request id returns `ERR_DUPLICATE_REQUEST` if it did commit |
| chaincode build fails about a Go version | run `./pin-deps.sh` in the chaincode directory so the Fabric libraries match the sample's versions |
| backend refuses to start: schema at revision None | `cd backend && alembic upgrade head` |
| `Permission denied (publickey)` pushing to GitHub | use the HTTPS remote with `gh auth`, or add your SSH public key to GitHub |
