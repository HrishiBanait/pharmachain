# Security and correctness test matrix (PDF section 11 and the security items of section 10C)

| # | PDF case | Automated test (no network) | Live evidence (`security_evidence.py`) | Ledger end-to-end (`e2e-test.sh`) |
|---|---|---|---|---|
| 1 | Valid registered batch | contract: TestRegisterProductAndBatch, TestVerifyAndHistoryAuthorization | S1 | VerifyIdentifier / GetHistory checks |
| 2 | Unknown batch or serial | contract: TestVerifyAndHistoryAuthorization; backend: serials tests (unknown and malformed serial) | S2 | ERR_NOT_FOUND check |
| 3 | Unauthorized participant transfer | contract: TestTransferRejections; fuzz test | S3 | role checks |
| 4 | Wrong current owner | contract: TestTransferRejections (state-unchanged assertion) | S4 | ERR_NOT_RECIPIENT, ERR_INSUFFICIENT_QUANTITY |
| 5 | Quantity above availability | contract: TestTransferRejections, rules property test (quantity conservation) | S5 | ERR_INSUFFICIENT_QUANTITY; conservation check |
| 6 | Duplicate or replayed request | contract: TestReplayedRequestChangesNothing; fuzz test | S6 | ERR_DUPLICATE_REQUEST |
| 7 | Expired or recalled batch | contract: TestLifecycleAndRestrictions, TestExpiryBlocksTransfersAndAllowsExpiredStatus | S7 (recall live; expiry via the unit test) | quarantine and release checks |
| 8 | Altered off-chain document | backend: test_documents | S8 | - |
| 9 | Suspicious but authorized transfer | backend: test_service (advisory only), ML tests | S9 | flagged transfer checks |
| - | Rejected attempts audited, tamper-evident | backend: test_audit (edit, delete and relink detection) | AUDIT | - |

Known gaps: expiry cannot be created on a running ledger (registering an already expired batch is refused), so it is evidenced by unit tests;
ledger-level tamper evidence (altering a peer's block files) and revoked-participant behaviour under load are not yet covered; the live script uses
development-header authentication to act as each role.
