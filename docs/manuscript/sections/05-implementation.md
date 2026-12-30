## 4. Implementation

**Network.** Five peer organizations and one orderer organization run on Hyperledger Fabric 2.5 with a separate certificate authority per organization and a
single-node Raft orderer. The default chaincode endorsement policy requires any two of the five organizations' peers. Idle, the whole network (peers, orderer and
authorities) used about 390 MiB of memory in our environment.

**Chaincode.** Written in Go in three layers: pure rules; transaction logic behind a small ledger interface (which allows testing without a network, including
randomized sequences with invariant checks and injected ledger failures); and a thin Fabric adapter. A shared set of rule vectors is executed against both the
chaincode logic and the central-database baseline.

**Bridge, backend and interface.** A Go service uses the Fabric Gateway client libraries and exposes a small authenticated HTTP interface. It waits for the commit
result of each transaction and retries only when a commit was invalidated by a read conflict. The backend (Python, FastAPI) handles login, scoring, the audit log and
serial verification; a React application serves each role.

**A concurrency lesson.** Our first end-to-end run submitted five registrations back to back and four were silently invalidated: a command-line submit returns
once the orderer accepts a transaction, not once it commits, so all five were endorsed against the same state and cut into one block, and four read-conflicted.
The test script, the bridge and the backend now wait for the commit status. The rate of such conflicts under contention is part of the benchmark.
