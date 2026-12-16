# ADR-0007: 5-organization network, stage 2 (channel, orderer, peers)

## What it does
`net-up.sh` generates `configtx.yaml` from `network.env`, creates the channel genesis block (profile PharmaChannel, channel
`pharmachannel`), generates a Docker Compose file for one orderer and five peers, starts them, creates the channel on the orderer
through the channel participation API (no system channel) and joins every peer.

## Decisions
- Single-node Raft orderer (crash-fault tolerant only). BFT ordering exists in Fabric 3.x and is a possible extension.
- Anchor peers are declared in configtx.yaml, so no channel-config update step is needed.
- Channel policies: Readers/Writers ANY, Admins MAJORITY (3 of 5 organization admins). Application LifecycleEndorsement and the
  default Endorsement policy are MAJORITY of organization Endorsement policies, each `OR('<MSP>.peer')`.
  The agreed chaincode-level policy (any 2 of 5, ADR-0002/0003) is set when the chaincode is approved, in stage 3.
- Capabilities V2_0 (works on Fabric 2.5.x). Block cutting defaults: BatchTimeout 2s, 10 messages, preferred 512 KB.
- Container and native processes are configured from the same function (`scripts/lib-env.sh`), so what was tested natively
  is what Compose starts (apart from container paths).

## Verification status
- VERIFIED in the sandbox with the REAL Fabric 2.5.16 / CA 1.5.17 binaries: the stage-1 scripts against real CAs, configtxgen
  accepting the generated configuration (inspected the block: 5 orgs, anchor peers, policies, Raft consenter, batch settings),
  and the real orderer plus five real peers started natively with the same environment: channel created, all peers joined
  (height 1), full gossip mesh across organizations, no errors in any log.
- NOT verified: the Docker Compose packaging itself (volume mounts, Docker DNS, image tags). The generated YAML was parsed and checked
  structurally only. Run on the project machine.

## Next
Stage 3: package and deploy the chaincode (Docker builder), approve with the 2-of-5 signature policy, and run the end-to-end
test with the role-attribute users.
