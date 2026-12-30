## 6. Evaluation

### 6.1 Security and correctness cases

Nine cases were executed against the running system with the ledger state recorded before and after each: a valid registered batch; an unknown batch; an unauthorized
participant's transfer; a transfer by a participant that does not hold the stock; a transfer above the available quantity; a replayed request; a recalled or expired batch;
an altered off-chain document; and a suspicious but authorized transfer. {{v.sec.passed}} of {{v.sec.total}} checks passed. The expiry case cannot be created on a running ledger (registering an
already-expired batch is refused) and is evidenced by the chaincode unit tests. Every rejected attempt of the run appeared in the hash-chained audit log.

### 6.2 Ledger tamper evidence

Blocks were exported from two peers and checked offline: each data hash against its transactions and each previous hash against the block before. {{v.tamper.blocks}} blocks were
verified on each peer and the two copies agreed at every height. Altering a transaction, rewriting a block with recomputed hashes, and deleting a block were each detected.
Rewriting only the most recent block passes its own chain's check and is exposed only by comparing against another copy.

### 6.3 Performance: ablation of the ledger and of the model

Four configurations run the same service code on the same workloads and differ only in the ledger and the screening step: a central database with rules (A), Fabric
(B), a database with screening (C), and Fabric with screening (D). The protocol, workloads and repetitions are in `docs/benchmark-protocol.md`. Relative to A,
configuration B has a median transfer latency ratio of {{v.bench.latency_ratio_b_a}} and a throughput ratio of {{v.bench.throughput_ratio_b_a}}; screening adds {{v.bench.ml_overhead_ms}} ms
per transfer; ledger growth is {{v.bench.storage_per_tx_b}} bytes per committed transfer for B against {{v.bench.storage_per_tx_a}} for A. These differences are the cost of tamper evidence
and shared validation that a plain database does not provide; they are not a statement that one design is faster in isolation.

### 6.4 Endorsement policy

Raising the endorsement requirement from two to five of five organizations changes throughput from {{v.policy.tps_2of5}} to {{v.policy.tps_5of5}} transactions per second at the tested load.
