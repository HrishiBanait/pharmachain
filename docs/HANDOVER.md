# Handover

## What exists (verified where marked)
| Area | State | Evidence |
|---|---|---|
| Requirements, literature, design pack | closed / accepted by the owner | `docs/adr/0001`, `0002` |
| Chaincode (rules, contract, adapter) | unit-tested; deployed and exercised on a real 5-organization network | `docs/evidence/e2e-5org-*.log` |
| Network (5 organizations, role-attribute certificates, Raft orderer) | verified on the project machine | `docs/evidence/network-5org-idle-*.txt`, `e2e-5org-*.log` |
| Bridge (Go) | unit-tested; exercised against the real ledger, including concurrent writes | `docs/adr/0009` |
| Backend (audit log, login, serials, documents, admin, migrations) | tested on SQLite; PostgreSQL tests exist and run when `TEST_DATABASE_URL` is set | `backend/tests` |
| ML pipeline | tested; results on SYNTHETIC data only | `ml/reports/results.md`, model card |
| Frontend | unit-tested; browser and accessibility tests written | `frontend/src/test`, `frontend/e2e` |
| Security cases (9) | script and traceability matrix | `docs/security-test-matrix.md`, `docs/evidence/security-*.md` |
| Tamper evidence | verifier and live script | `docs/evidence/tamper-evidence-*.log` |
| Benchmarks | harness, four configurations, analysis; FULL runs are the owner's to execute | `docs/benchmark-protocol.md` |

Run `docs/EVIDENCE.md` generation after each new run so the index matches the folder.

## Decisions (see the ADRs)
Chaincode in Go; batch-level core with a small serialized-pack subset; two-phase transfer (ship, then receive); rejected attempts in a hash-chained
database log; five organizations on one channel (four roles plus an auditor); PostgreSQL; private data collections deferred; routine scans kept
off-chain and only duplicate-scan flags recorded on-chain; participants onboarded with Fabric CA scripts; dispensing out of scope;
endorsement policy any 2 of 5. Project name stays "PharmaChain"; Milestone 2 is closed.

## Open items
1. Run the full benchmark plan and the policy sweep on PostgreSQL, keep the raw files, regenerate the index (`docs/benchmark-protocol.md`).
2. Write the manuscript from `docs/manuscript/` using only claims marked verified in `claims.md`.
3. Hardening before any real deployment: TLS in front of the backend and bridge, a Content-Security-Policy for the frontend, secrets management
   (nothing in this repository is production-grade), password reset and forced change, audit trail for administrative actions, rate limiting beyond login,
   single-worker limitation of the live feature state, backups and retention, BFT or multi-node ordering, real participant onboarding.
4. Not built: a resolution path for disputed shortfalls in the user interface, an interface for settling stranded in-transit stock, private data
   collections, calibrated scores in the serving path, drift monitoring and retraining, real labelled data.
5. Choose a licence.

## Repository hygiene
`deploy/scripts/check-hygiene.sh` (also run by CI) fails if private keys, `organizations/` or `.env` files are tracked.

## Deployment package (ADR-0015)
`deploy/docker-compose.app.yml` runs the application tier in containers; `docs/DEPLOYMENT.md` explains it. Done from the earlier hardening list: a strict content
security policy and login rate limiting at the web server, TLS option, non-root containers. Still open: secrets manager, per-organization signing keys, monitoring,
automatic backups, image pinning by digest, multi-node ordering.
