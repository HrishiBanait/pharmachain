package main

import (
	"fmt"

	"github.com/hyperledger/fabric-contract-api-go/v2/contractapi"

	"github.com/pharmachain/chaincode/contract"
	"github.com/pharmachain/chaincode/rules"
)

// roleAttribute is the Fabric CA attribute that carries the participant role. It must be issued
// into the enrollment certificate (register with --id.attrs "role=<role>:ecert").
const roleAttribute = "role"

// callerFrom derives the caller from the MSP identity and certificate, never from arguments.
// The organization is the MSP ID; the role is the certificate's "role" attribute.
func callerFrom(ctx contractapi.TransactionContextInterface) (contract.Caller, error) {
	id := ctx.GetClientIdentity()
	org, err := id.GetMSPID()
	if err != nil {
		return contract.Caller{}, fmt.Errorf("reading caller MSP ID: %w", err)
	}
	role, found, err := id.GetAttributeValue(roleAttribute)
	if err != nil {
		return contract.Caller{}, fmt.Errorf("reading caller role attribute: %w", err)
	}
	if !found || role == "" {
		return contract.Caller{}, rules.Fail(rules.ErrRoleNotAllowed, "caller certificate has no %q attribute", roleAttribute)
	}
	return contract.Caller{Org: org, Role: rules.Role(role)}, nil
}
