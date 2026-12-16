# ADR-0006: 5-organization network, stage 1 (identities with role attributes)

## Why not the stock test network
Its users carry no custom attributes, but the adapter derives the caller's role from the certificate attribute `role`
(ADR-0004). A Fabric CA per organization can register identities with `role=<role>:ecert`, which puts the attribute into the
enrollment certificate. cryptogen cannot issue attributes.

## Layout and decisions
- Six CAs (five organizations + orderer), ports 7054, 8054, 9054, 10054, 11054, 12054; Docker network `pharmachain_net`.
- Per organization: admin (role attr), peer0 (no attr), appuser (client, role attr). Orderer organization: orderer + admin.
- Domain `pharmachain.example`; MSP IDs ManufacturerMSP, WholesalerMSP, DistributorMSP, PharmacyMSP, AuditorMSP, OrdererMSP.
  The chaincode uses the MSP ID as the organization id.
- Generated crypto lives in `fabric/network/organizations/` (git-ignored: private keys).

## Verification status
- Verified in the sandbox: script logic, file layout and the attribute verifier, against STAND-INS for fabric-ca-client and docker.
  The verifier was shown to fail on a missing attribute, a wrong attribute, an attribute on a peer, and a missing TLS key.
- NOT verified: behaviour against the real fabric-ca-client and CA containers. Run on the project machine.

## Next
Stage 2 (configtx, orderer, peers, channel via the channel participation API), stage 3 (chaincode + role-user end-to-end test).
