# ADR-0008: Stage 3 (chaincode deployment and end-to-end test)

## What exists
- `cc-package-install.sh`: `go mod vendor`, package (golang, label pharma_1.0), install on all five peers (Docker builder), record the package id.
- `cc-approve-commit.sh`: approve for every organization, check all five approvals, commit. Chaincode endorsement policy:
  `OutOf(2, '<each org>MSP.peer')` (any 2 of 5, ADR-0002). Lifecycle operations use the organizations' Admin identities.
- `e2e-test.sh`: uses each organization's `appuser` (certificate attribute role=<org>). Endorsers: caller's organization + auditor.
  Covers: participant bootstrap, product/batch registration, flagged transfer, receipt, short delivery (DISCREPANCY), verification,
  history; rejections (role, quantity, route, replay, wrong recipient, not found, bad id); quarantine/release rules; and a
  conservation check (available + in transit + damaged + disputed = initial quantity) read back from the ledger.
- `pin-deps.sh`: pins Fabric Go libraries to the versions used by the sample chaincode (the builder image limits the Go version).
- `retry_leader`: right after channel creation the single-node Raft orderer answers "no Raft leader" for a few seconds; lifecycle and
  invoke calls retry for that condition only.

## Verification status
- VERIFIED on a real network (real Fabric 2.5.16 orderer and five peers, in the sandbox): approvals by all five organizations,
  commit readiness, commit with the signature policy, committed-definition query, and the invoke path (identity, TLS, endorsing peers,
  orderer flags) reaching the peer. The retry for "no Raft leader" was found and fixed by this test.
- NOT VERIFIED: packaging and installation through the Docker builder, the chaincode running in Fabric, the compiled adapter against the
  real contract API, and the end-to-end assertions themselves. These run on the project machine.

## Known issue
`go get ...@latest` selects contract API v2.2.4, which requires Go 1.26.7 and rewrites go.mod accordingly. The chaincode builder image
may not support that. `pin-deps.sh` pins to the sample's versions instead.
