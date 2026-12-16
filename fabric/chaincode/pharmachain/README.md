# PharmaChain chaincode (Go)

- `rules/`    pure deterministic rules (standard library only)
- `contract/` transaction logic behind a `Ledger` interface (standard library only)
- root `*.go` Fabric adapter (needs the Fabric contract API; see ADR-0004)

Business-logic tests (no Fabric needed):

    cd fabric/chaincode/pharmachain && go test ./contract ./rules -count=1 -cover

First-time Fabric dependency setup (once, with the adapter files present):

    ./pin-deps.sh     # pins the Fabric libraries to the versions used by the Fabric sample chaincode, then builds

Commit go.mod and go.sum afterwards. Do NOT run plain `go get ...@latest`: the newest contract API may require a newer Go than
Fabric's chaincode builder image provides.
