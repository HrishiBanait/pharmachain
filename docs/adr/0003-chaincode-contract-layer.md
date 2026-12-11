# ADR-0003: Chaincode contract layer v0.2 (business logic, tested without a network)

## What exists
- `rules/` pure rules (lifecycle, transfer/receipt validation, holdings arithmetic, conservation).
- `contract/` transaction logic behind a small `Ledger` interface: SetParticipantStatus, RegisterProduct,
  RegisterBatch, TransferCustody (phase 1), ReceiveShipment (phase 2), UpdateStatus, ReportDamaged,
  ResolveInTransit, VerifyIdentifier, GetHistory.
- Tests use an in-memory ledger with Fabric-like semantics (a failed transaction commits nothing).

## Design decisions made while implementing (review these)
- Caller org and role come from the certificate (adapter, not yet written), never from arguments. The role must also match
  the participant's registered role, and the participant must be ACTIVE.
- Participant registry bootstrap: the first auditor can register itself only while the registry is empty. Afterwards an
  auditor must be registered, ACTIVE and have role auditor. A revoked auditor loses its powers.
- Risk fields on a transfer are advisory: format-checked, stored, and `flagged = (riskBand == HIGH)` is computed by the chaincode.
  A HIGH band never blocks a valid transfer and never rescues an invalid one.
- Damaged stock is `ReportDamaged` (quantity-level) rather than a batch status, as agreed in ADR-0002.
- `ResolveInTransit` (auditor only) settles PENDING transfers whose batch is no longer movable: RETURN_TO_SENDER or WRITE_OFF.
- ReceiveShipment and TransferCustody are rejected while a batch is not ACTIVE or has expired.
- Keys: PART~org, PROD~id, BATCH~id, HOLD~batch~org, XFER~batch~transfer, REQ~requestId. Ids match [A-Za-z0-9._-].

## Not implemented yet (do not claim otherwise)
- The Fabric adapter (stub, certificate attributes, history API) and its build against the real shim. Untested.
- Serialized-pack subset (D2), FlagDuplicateScan, anchoring digests of the rejected-attempt audit.
- A resolution path for `disputedQty` (shortfalls recorded against a sender).
- Endorsement policy configuration; private data (deferred, D7).
- Timestamp is the client-supplied proposal time (limitation).
