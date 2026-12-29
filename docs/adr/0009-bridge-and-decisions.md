# ADR-0009: Fabric bridge v0.1; project decisions recorded

## Project decisions (owner, 2026-12-18)
- Milestone 2 (literature survey and gap statement) is complete, submitted and accepted. No further literature work is planned in this project.
- The project name stays "PharmaChain". The earlier uses of the name found in the literature review are acknowledged and handled in the
  manuscript's related-work section and title page, not by renaming.

## Bridge
A Go HTTP service between the Python backend and the ledger (the official Fabric Gateway client libraries exist for Go, Node and Java,
not Python). Design:
- Signs with the `appuser` certificate of the organization named in `X-Fabric-Org`; the backend authenticates to the bridge with a bearer
  token (at least 16 characters; the bridge refuses to start without it).
- `Submit` waits for the commit result. A successful submit call is not enough: the first end-to-end run showed that transactions can be
  accepted by the orderer and then invalidated at commit (ADR-0008).
- Retries ONLY commit conflicts (the transaction changed nothing). Chaincode rejections are final; infrastructure failures are not blindly
  retried because the outcome may be unknown (a later resubmission with the same request id returns ERR_DUPLICATE_REQUEST if it did commit).
- Only allow-listed chaincode functions with the right argument counts are reachable; request bodies are size-limited and strictly decoded.
- Internal error details never reach the client.

## Verification status
- VERIFIED: the HTTP layer, classification, retries and configuration loader (unit tests, deliberate-bug checks); the Python client and the
  service against the real Go HTTP layer over a scripted ledger (cross-language contract test).
- Type-checked only against STAND-INS: gateway.go and main.go (Fabric Gateway, gRPC). Compiled and exercised first on the project machine.
- NOT verified: behaviour against the real Fabric Gateway, including how conflict and chaincode-rejection errors present themselves.
  If classification misses a case, it shows up as a 502 with the details in the bridge log.

## Next
Backend composition root (database, bridge client, ML scorer, directory, authentication) and a live end-to-end run: backend -> bridge -> ledger.
