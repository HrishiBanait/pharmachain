# ADR-0014: History view and administration

- History: GET /batches/{id}/history forwards to the chaincode's GetHistory as the caller. The chaincode decides who may read a batch (auditor: any;
  manufacturer: own batches; others: batches they hold or have held). The UI merges the batch's key history and its transfers into one timeline.
- Ledger role errors (ERR_ROLE_NOT_ALLOWED, ERR_NOT_PARTICIPANT, ERR_CALLER_NOT_ACTIVE) now map to HTTP 403 for operations endpoints (they were 409).
- Administration is auditor-only: list/create/activate/deactivate users, list organizations, and set a participant's credential status on the ledger
  (SetParticipantStatus). Setting an organization ACTIVE also records its role in the backend directory.
- Safeguards: the last active auditor user cannot be deactivated; passwords must be 12+ characters; password hashes are never returned.
- Limitations: user passwords are chosen by an auditor and travel over the connection in the clear unless TLS terminates in front of the backend; there is
  no forced password change, no password reset flow and no audit trail of administrative actions yet. Revoking a participant on the ledger does not
  deactivate that organization's backend users (they simply cannot transact).
