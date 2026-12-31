# Benchmark protocol

- Configurations (ablation): A=V1 central database + rules; B=V2 Fabric, no ML; C=V3 database + ML; D=V4 Fabric + ML. All four run the same backend
  service code; only the ledger and the ML step differ. Shared conformance vectors (benchmarks/conformance/vectors.json) pin the rules of both ledgers.
- Measured path: backend service -> ledger (HTTP bridge and Fabric for B, D). The FastAPI HTTP layer is not in the measured path.
- Closed-loop load: N worker threads each send the next operation when the previous one finishes. Each run: warm-up (discarded), then n_tx operations.
  Throughput = committed transfers / wall time. Latency percentiles over committed transfers only; failures are counted by kind
  (rejected, busy = persistent read conflict after the bridge's retries, unavailable, error).
- Workloads: uniform (batches chosen uniformly), skewed (80% of operations on one batch: a contended key), verify (read only).
- Repetitions: 5 for up to 1,000 operations, 3 for larger loads; results are mean with a 95% confidence interval (t distribution).
  Loads of 5,000 and 10,000 are not run at concurrency 1 and a run stops starting new operations after max_seconds (marked TRUNCATED, throughput stays valid).
- Order: configurations alternate within each cell and repetition.
- Fabric settings under test: 2-of-5 endorsement, single-node Raft, BatchTimeout 2s, 10 messages, 512 KB (network.env).
- Limitations: one machine (containers share its CPUs); the database configurations use SQLite unless --db-url points to PostgreSQL (use PostgreSQL for the
  reported results); the harness shares the machine with the system under test; a plain database has no tamper-evident history, so B/D store and replicate
  more by design: the comparison shows the cost of those properties, not "faster vs slower" in isolation.
