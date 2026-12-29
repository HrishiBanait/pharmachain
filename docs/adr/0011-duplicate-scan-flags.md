# ADR-0011: Duplicate-scan flags on the ledger

- Scans stay off-chain (decision D8). Only an anomaly, a second or later scan of a serial, is written to the ledger as `SER~<batch>~<hash>`,
  holding the PEPPERED HASH of the serial, the scan count, the first-scan time and who flagged it. The serial id never goes on-chain.
- Only an auditor identity (the backend's service identity) may call FlagDuplicateScan; counts must strictly increase (ERR_STALE_SCAN otherwise),
  which makes retries and out-of-order delivery harmless.
- Recording is best effort and idempotent: the scan response never waits for the ledger; `serials.onchain_scan_count` tracks what is recorded and
  `POST /serials/sync` (auditor) retries what is pending.
- VerifyIdentifier now reports `flaggedSerials` (a count). A flag means "scanned more than once", not "counterfeit".
- Limitation: the scan counter itself lives in the operator's database, so a malicious operator could suppress a count before it reaches the ledger.
