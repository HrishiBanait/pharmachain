# ADR-0002: Milestone 3 design decisions (accepted 2026-12-05)

Source: "PharmaChain - Milestone 3 Design Pack (Draft v0.1)", section 12.

## Accepted by project owner
1. Endorsement policy default: any 2 of 5 organizations; stricter "sender org AND receiver org" tested as a sensitivity run.
2. Lifecycle: batch-level statuses ACTIVE / QUARANTINED / RECALLED / EXPIRED. Returned and Damaged are quantity-level states on holdings.
3. Receipt discrepancy: recipient is credited only what was received; the shortfall is recorded against the sender (disputedQty).
5. Dataset: synthetic generator is the primary dataset; scenario S5 (slow-drip) is held out of training and validation.
6. One experiment matrix (configurations A-D = ablation V1-V4) reported under both PDF section 10 and section 12.

## Accepted, conditional on verification
4. Python-to-Fabric bridge: Go "fabric-bridge" service. Verified 2026-12-05: the Fabric Gateway repository provides client APIs in Go, TypeScript/Node and Java (no Python client), so a Go bridge is feasible. Library version to be pinned in Milestone 4.
7. Load tool (Caliper vs custom client): decide in Milestone 8 after a compatibility check.
8. Fabric version for final experiments (2.5.16 LTS vs 3.1.5): decide after the 3.1.5 trial. 2.5.16 spike passed (docs/evidence/).

## Refinements made while implementing the rules package (v0.1)
- Holding fields: availableQty, inTransitOutQty, damagedQty, disputedQty (conserved) plus informational receivedTotal and returnedOutTotal.
- Conservation invariant: sum over holdings of available + inTransitOut + damaged + disputed = initialQty.
- Expiry: a batch is valid through the end of its expiry date (UTC) and expired from the following midnight. The time is the client-supplied proposal timestamp (limitation).
- ReceiveShipment is rejected if the batch is not ACTIVE or has expired, in line with "quarantine blocks all transfers and receipts".

## Open issue
- Stock that is in transit when its batch is quarantined, recalled or expires cannot currently be received. The auditor-led resolution path is not designed yet and must be added before the chaincode contract layer.
