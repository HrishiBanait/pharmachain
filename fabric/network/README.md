# PharmaChain 5-organization Fabric network

Organizations: manufacturer, wholesaler, distributor, pharmacy, auditor, plus the orderer organization. One Fabric CA each.
Every admin and `appuser` certificate carries the attribute `role=<organization key>`; the chaincode adapter requires it.

Stage 1: CAs, identities, attribute verification.
Stage 2: channel configuration, orderer (single-node Raft), five peers, channel join.
Stage 3: chaincode deployment with the endorsement policy and an end-to-end test with role-attribute users.

    cd fabric/network
    ./scripts/ca-up.sh && ./scripts/enroll-identities.sh && ./scripts/verify-identities.sh     # stage 1
    ./scripts/net-up.sh                                                                       # stage 2
    ./scripts/net-down.sh     # removes orderer, peers, ledgers and the channel block (keeps CAs and identities)
    ./scripts/down.sh         # stops the CAs and deletes ALL generated keys

`organizations/` holds private keys and must never be committed. Credentials in `network.env` and the scripts are fixed
development values, not for production. Block-cutting parameters (BATCH_TIMEOUT, BATCH_MAX_MESSAGES, BATCH_PREFERRED_BYTES)
can be overridden through the environment and are varied in the performance experiments.

Note for later: the channel advertises the orderer as `orderer.pharmachain.example:7050`. A client running on the host (the Fabric
Gateway bridge) must resolve that name (add `127.0.0.1 orderer.pharmachain.example peer0.<org>.pharmachain.example` to /etc/hosts)
or run inside the Docker network.

## Stage 3: chaincode and end-to-end test

    ./scripts/cc-package-install.sh     # go mod vendor, package, install on all five peers (peers build it in Docker)
    ./scripts/cc-approve-commit.sh      # approvals + commit with OutOf(2, all five organizations' peers)
    ./scripts/e2e-test.sh               # role-attribute users: success paths, rejections, conservation check; log in docs/evidence/

To redeploy a changed chaincode: `CC_VERSION=1.1 CC_SEQUENCE=2` for all three scripts.
