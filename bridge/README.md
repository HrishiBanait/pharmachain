# PharmaChain Fabric bridge

A small Go service that lets the Python backend use the ledger. It signs with the organization's `appuser` certificate
(chosen by the `X-Fabric-Org` header), waits for the transaction to COMMIT, retries only on read conflicts, and maps
chaincode errors to stable HTTP responses.

    api/             HTTP layer, error classification, retries (standard library only, unit-tested)
    config/          settings from environment variables (unit-tested)
    cmd/fakebridge/  the real HTTP layer over a scripted ledger, used by the backend's contract tests
    main.go, gateway.go   Fabric Gateway connection (needs the Fabric libraries; see pin-deps.sh)

First time (needs the Fabric sample installed, as for the chaincode):

    ./pin-deps.sh                       # pins Fabric Gateway / gRPC to the sample's versions, builds, tests

Run (the five-organization network must be up and the chaincode committed):

    export BRIDGE_TOKEN="$(openssl rand -hex 24)"      # keep it: the backend needs the same value
    export FABRIC_NETWORK_DIR="$HOME/pharmachain/fabric/network"
    go run .                                           # listens on 127.0.0.1:8088

    curl -s -H "Authorization: Bearer $BRIDGE_TOKEN" -H "X-Fabric-Org: auditor" localhost:8088/v1/batches/<batch-id>

| Request | Chaincode call |
|---|---|
| `POST /v1/transfers` | TransferCustody |
| `POST /v1/tx/{function}` with `{"args": [...]}` | any state-changing function (allow-list, argument counts checked) |
| `GET /v1/batches/{id}` | VerifyIdentifier (evaluate) |
| `GET /v1/batches/{id}/history` | GetHistory (evaluate) |

Responses: 200 `{"result": ...}`; 404/409 `{"code": "ERR_...", "message": ...}` for chaincode rejections; 503 `ERR_MVCC_CONFLICT`
(with Retry-After) when conflicts persist; 502 `BRIDGE_UNAVAILABLE` (the outcome of a submitted transaction may be unknown).

If a submit ends in 502 and you resubmit with the same request id, `ERR_DUPLICATE_REQUEST` means the first attempt did commit.
