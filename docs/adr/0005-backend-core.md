# ADR-0005: Backend core v0.1 (audit log, live features, orchestration, API)

## What exists
- `audit.py`  append-only, hash-chained log of ledger-rejected attempts (D4). Edits, middle deletions and link changes are detected.
  Tail truncation is detected only against an anchored head.
- `features.py`  live feature computation. A test replays a whole dataset and reproduces the training features (train/serve skew check).
- `service.py`  `submit_transfer`: validate -> live features -> ML score (advisory) -> ledger via a bridge -> persist.
- `app.py`  FastAPI endpoints: POST /transfers, GET /verify/{id} (public tier), GET /verify/{id}/full, GET /audit/rejected,
  GET /assessments/pending, POST /assessments/{id}/review. Authentication is injected and denies everything by default.

## Decisions
- The risk assessment row is written BEFORE the ledger call (outcome PENDING) and finalized afterwards, so any risk hash on the ledger
  always has a stored record. A crash between ledger commit and finalization leaves PENDING; a reconciliation job must resolve it.
- An ML failure never blocks a transfer: the assessment is stored as UNAVAILABLE and the ledger decides.
- Rejected attempts and failed scoring never enter the live feature history. Only committed transfers do.
- Risk band: HIGH if the model predicts SUSPICIOUS, MEDIUM if score >= threshold/2, else LOW. Only HIGH sets `flagged` (the chaincode computes it).
- The audit log stores a hash of the request payload, not the payload.

## Not done / limitations (do not claim otherwise)
- No real login (JWT/MSP) yet; `DevHeaderAuth` trusts headers and is for tests only.
- The real bridge to Fabric (Go service using the Fabric Gateway) does not exist yet; tests use a fake with the chaincode's JSON shapes.
- Only SQLite was exercised. The tables use portable SQLAlchemy types but PostgreSQL has not been run.
- The live feature state is in process memory. Run ONE worker, or move the state to the database before scaling out.
  It assumes non-decreasing timestamps (server clock under a lock).
- Request-validation failures (HTTP 422) are not written to the audit log; only ledger rejections are.
- The participant directory (org -> role) is a protocol with a test double; a database-backed directory is still needed.
- QR generation and the web UI are not built.
