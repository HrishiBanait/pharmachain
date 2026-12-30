# Limitations

- All ML results use synthetic data whose labels are defined by the generator. The models partly relearn the generator's own rules. Good scores show that the
  pipeline works, not that real counterfeits would be found. The test set has few suspicious rows, so the tree models cannot be ranked.
- Early transfers of a burst cannot be flagged from earlier history alone: a structural ceiling for any causal screening model.
- Scores are not calibrated probabilities in the serving path.
- A ledger protects the integrity of records. Authenticity of a physical pack depends on trusted registration and physical checks.
- The chaincode cannot verify that an ML score came from the stated model; a compromised backend could understate risk. The stored record hash and auditor
  re-scoring mitigate this.
- Routine scans and their counters are kept by the operator off-chain; only duplicate flags reach the ledger, so a malicious operator could suppress a count.
- Transaction time is the client-supplied proposal timestamp.
- The network uses a single-node Raft orderer (crash tolerance only) and runs on one machine; benchmark results are specific to that hardware and shared CPUs.
- The central-database baseline has no tamper-evident history, so differences to the blockchain configurations show the cost of those properties.
- The project name has been used by other publications and projects; this is acknowledged in the related-work section.
- Authentication is development-grade in places; see `docs/HANDOVER.md` for the hardening list.
