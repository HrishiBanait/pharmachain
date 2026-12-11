# PharmaChain chaincode (Go)

- `rules/`    pure deterministic rules (standard library only)
- `contract/` transaction logic behind a `Ledger` interface (standard library only)

Run all tests:

    cd fabric/chaincode/pharmachain && go test ./... -count=1 -cover

The Fabric adapter that maps the chaincode stub and certificate onto `contract.Ledger` / `contract.Caller` is the next step.
