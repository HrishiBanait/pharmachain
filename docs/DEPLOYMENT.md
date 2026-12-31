# Deployment and execution

## 1. What runs where

| Part | How it runs | Reachable from |
|---|---|---|
| Fabric network: five peers, orderer, six CAs | Docker containers on the network `pharmachain_net`, started by `fabric/network/scripts` | the host's localhost ports (7050-7054, 8051-12054) |
| Chaincode | built and run by each peer in its own container | the peers |
| Bridge (Go) | container `bridge`, on the app network and on `pharmachain_net` | only the backend (no published port) |
| Backend (FastAPI + risk model) | container `backend` | only the web server |
| PostgreSQL | container `postgres`, volume `pgdata` | only the backend and the migration job |
| Web server (nginx) + React app | container `frontend`, the ONLY published port (127.0.0.1:8080 by default) | users |

Two ways to run the application tier: the containers above (this document), or the development way in `docs/RUNBOOK.md` (separate terminals, development headers, SQLite).
The experiments in section 7 use the development way.

## 2. How a transfer executes

1. The browser calls `POST /api/transfers`; nginx strips `/api` and forwards to the backend (login attempts are rate limited at nginx).
2. The backend checks the user's token, reads the batch from the ledger through the bridge, computes the 13 features from live history, scores the transfer, and stores the assessment as PENDING.
3. The bridge signs the transaction with the caller organization's certificate and sends it to the Fabric Gateway of that organization's peer.
4. The gateway has two organizations' peers execute the chaincode (policy: any 2 of 5). The chaincode re-checks role, ownership, route, quantity and batch status; the ML fields are only recorded.
5. The orderer cuts a block; every peer validates and commits it. If a read conflict invalidates the transaction the bridge retries it; if the chaincode refuses it the error code travels back and the backend writes it to the audit log.
6. The backend finalizes the assessment (COMMITTED or REJECTED), updates the live history, and the browser shows the result with the risk band.

## 3. Prerequisites

Docker with Compose v2; the Fabric network from `fabric/network` up with the chaincode committed (`e2e-test.sh` ends with `E2E OK`); `openssl`; the trained model in `ml/reports/models` (committed in the repository).

## 4. Deploy the application tier

    cd ~/pharmachain
    deploy/scripts/make-env.sh http://127.0.0.1:8080        # writes deploy/.env with random secrets (mode 600)
    docker compose -f deploy/docker-compose.app.yml --env-file deploy/.env up -d --build
    docker compose -f deploy/docker-compose.app.yml --env-file deploy/.env ps

First start order is automatic: PostgreSQL healthy, then the migration job (`alembic upgrade head`), then bridge and backend, then the web server.

Create the first auditor (the password is passed through the environment, never on the command line):

    export ADMIN_PW='choose-a-long-passphrase'
    docker compose -f deploy/docker-compose.app.yml --env-file deploy/.env run --rm -e ADMIN_PW backend \
      python -m pharmaback.cli create-user --username admin --org AuditorMSP --role auditor --password-env ADMIN_PW

Sign in at the public address. On a ledger that has no participants yet, open Participants and register `AuditorMSP` FIRST (the first auditor may bootstrap an empty
registry only for itself), then the other four organizations as ACTIVE; then create one user per organization. (If `e2e-test.sh` already ran, the ledger has them.)

Check the deployment from outside:

    BASE_URL=http://127.0.0.1:8080 deploy/scripts/smoke-deployed.sh        # nine checks, ends with SMOKE TEST PASSED

## 5. Exposure, TLS and secrets

| Item | Rule |
|---|---|
| Published ports | only the web server; `PUBLIC_BIND=127.0.0.1` keeps it on the machine. Set `PUBLIC_BIND=0.0.0.0` only behind TLS. |
| TLS | terminate in nginx: put `fullchain.pem` and `privkey.pem` in `deploy/certs/`, set `NGINX_CONF=nginx-tls.conf`, `PUBLIC_PORT=80` and an `https://` `PHARMACHAIN_PUBLIC_URL`, and add `-f deploy/docker-compose.tls.yml` to every compose command. Or terminate TLS on a load balancer in front. |
| Secrets | only in `deploy/.env` (git-ignored, mode 600). Rotating `BRIDGE_TOKEN` or `PHARMACHAIN_JWT_SECRET` = edit, then `up -d`; all sessions end. Changing `PG_PASSWORD` after the database exists needs `ALTER USER` inside PostgreSQL first. |
| Fabric keys | the bridge mounts `organizations/peerOrganizations` read-only and runs as the host user that owns it. It holds the `appuser` key of EVERY organization: acceptable for a prototype, not for a real consortium (each organization should sign with its own key). The CA private keys are not mounted. |
| Headers | the content security policy, nosniff, frame and referrer headers are set by nginx and checked by the smoke test. |

## 6. Operate

    docker compose -f deploy/docker-compose.app.yml --env-file deploy/.env logs -f backend      # also: bridge, frontend, postgres
    docker compose -f deploy/docker-compose.app.yml --env-file deploy/.env up -d --build        # update after a git pull (migrations run first)
    docker compose -f deploy/docker-compose.app.yml --env-file deploy/.env exec postgres pg_dump -U pharmachain pharmachain > backup.sql
    docker compose -f deploy/docker-compose.app.yml --env-file deploy/.env down                  # stop (data stays); add -v to delete the database volume

Restore: start only PostgreSQL, then `docker compose ... exec -T postgres psql -U pharmachain pharmachain < backup.sql`. The Fabric ledgers are the Docker volumes of the peers and the orderer; the identities are `fabric/network/organizations/`. Back up both with the database.
A chaincode upgrade is separate: `RUNBOOK.md`, "Update the chaincode"; restart the bridge afterwards (`docker compose ... restart bridge`).

## 7. Running the experiments (evidence)

The experiment scripts act as each role through development headers, so they run against a development-mode backend, not the containers:

1. network up, chaincode committed, bridge running (`go run .` in `bridge/` with `BRIDGE_TOKEN` and `FABRIC_NETWORK_DIR`), `export BRIDGE_TOKEN=...`;
2. backend: `PHARMACHAIN_DEV_AUTH=1 PHARMACHAIN_SERIAL_PEPPER=$(openssl rand -hex 32) backend/run-dev.sh` (no JWT secret);
3. `deploy/scripts/run-evidence.sh` (quick plan; `PLAN=full` for the final benchmark, which takes hours: close other work and use PostgreSQL via `--db-url`, see `docs/benchmark-protocol.md`);
4. the policy sweep: `fabric/network/scripts/policy-sweep.sh`, then `python -m benchmarks.policy_report`;
5. `python backend/scripts/fill_values.py --policy ...` is already part of step 3 for the benchmark, security and tamper values; run it again after the sweep.

`DRY_RUN=1 deploy/scripts/run-evidence.sh` prints the plan without running anything.

## 8. Not production-ready (see HANDOVER.md for the full list)

Single-node orderer; one machine; bridge holds all organizations' keys; no monitoring or alerting; no automatic backups; images are not pinned by digest; secrets in a file instead of a secrets manager;
the live feature state is in memory, so run exactly one backend instance; password reset and forced change are missing.
