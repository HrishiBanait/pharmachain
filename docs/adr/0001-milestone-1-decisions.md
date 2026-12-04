# ADR-0001: Milestone 1 decisions (accepted)
- D1 Chaincode language: Go
- D2 Identifier level: batch-level core plus small serialized-pack subset
- D3 Transfer model: two-phase (TransferCustody -> in-transit, ReceiveShipment completes)
- D4 Rejected-attempt audit: append-only, hash-chained PostgreSQL table
- D5 Organizations: one channel, 4 role orgs plus auditor/regulator org
- D6 Database: PostgreSQL
- D7 Private data collections: deferred
- D8 Verification events: off-chain; only anomalies on-chain
- D9 Participant onboarding: Fabric CA scripts; admin UI shows status/revocation
- D10 Dispensing: out of scope; chain ends at pharmacy receipt
Source of truth: PharmaChain Research Implementation Brief v1.0. Chaincode language and D1-D10 accepted by project owner.
