package main

import (
	"encoding/json"

	"github.com/hyperledger/fabric-contract-api-go/v2/contractapi"

	"github.com/pharmachain/chaincode/contract"
	"github.com/pharmachain/chaincode/rules"
)

// PharmaContract exposes the contract package as Fabric transactions. Every function returns a JSON
// string (or an error whose text starts with an ERR_* code), which keeps the Fabric metadata simple.
// Functions that change state must be submitted; VerifyIdentifier and GetHistory are read-only and
// should be evaluated.
type PharmaContract struct {
	contractapi.Contract
}

type result = map[string]any

func encode(v any) (string, error) {
	b, err := json.Marshal(v)
	if err != nil {
		return "", err
	}
	return string(b), nil
}

// withCaller runs fn with the ledger adapter and the certificate-derived caller.
func withCaller(ctx contractapi.TransactionContextInterface, fn func(contract.Ledger, contract.Caller) (any, error)) (string, error) {
	who, err := callerFrom(ctx)
	if err != nil {
		return "", err
	}
	l, err := newLedger(ctx)
	if err != nil {
		return "", err
	}
	out, err := fn(l, who)
	if err != nil {
		return "", err
	}
	return encode(out)
}

func (c *PharmaContract) SetParticipantStatus(ctx contractapi.TransactionContextInterface, requestID, org, role, status string) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		if err := contract.SetParticipantStatus(l, who, requestID, org, rules.Role(role), rules.CredStatus(status)); err != nil {
			return nil, err
		}
		return result{"ok": true, "org": org, "role": role, "status": status}, nil
	})
}

func (c *PharmaContract) RegisterProduct(ctx contractapi.TransactionContextInterface, requestID, productID, name, strength, dosageForm, approvedRef string) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.RegisterProduct(l, who, requestID, contract.ProductInput{
			ProductID: productID, Name: name, Strength: strength, DosageForm: dosageForm, ApprovedRef: approvedRef})
	})
}

func (c *PharmaContract) RegisterBatch(ctx contractapi.TransactionContextInterface, requestID, batchID, productID, mfgDate, expiryDate, docHash string, initialQty int64) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.RegisterBatch(l, who, requestID, contract.BatchInput{
			BatchID: batchID, ProductID: productID, MfgDate: mfgDate, ExpiryDate: expiryDate, DocHash: docHash, InitialQty: initialQty})
	})
}

func (c *PharmaContract) TransferCustody(ctx contractapi.TransactionContextInterface, requestID, transferID, batchID, toOrg string, qty int64,
	transferType, shipmentRef, riskAssessmentID, riskHash, modelVersion, riskBand string) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.TransferCustody(l, who, requestID, contract.TransferInput{
			TransferID: transferID, BatchID: batchID, ToOrg: toOrg, Qty: qty, Type: rules.TransferType(transferType),
			ShipmentRef: shipmentRef, RiskAssessmentID: riskAssessmentID, RiskHash: riskHash, ModelVersion: modelVersion, RiskBand: riskBand})
	})
}

func (c *PharmaContract) ReceiveShipment(ctx contractapi.TransactionContextInterface, requestID, batchID, transferID string, receivedQty int64) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.ReceiveShipment(l, who, requestID, batchID, transferID, receivedQty)
	})
}

func (c *PharmaContract) UpdateStatus(ctx contractapi.TransactionContextInterface, requestID, batchID, newStatus, reason string) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.UpdateStatus(l, who, requestID, batchID, rules.BatchStatus(newStatus), reason)
	})
}

func (c *PharmaContract) ReportDamaged(ctx contractapi.TransactionContextInterface, requestID, batchID string, qty int64) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.ReportDamaged(l, who, requestID, batchID, qty)
	})
}

func (c *PharmaContract) ResolveInTransit(ctx contractapi.TransactionContextInterface, requestID, batchID, transferID, resolution string) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.ResolveInTransit(l, who, requestID, batchID, transferID, resolution)
	})
}

// VerifyIdentifier needs no role: any identity on the channel may verify a batch. The backend
// decides how much of the result the public sees.
func (c *PharmaContract) VerifyIdentifier(ctx contractapi.TransactionContextInterface, batchID string) (string, error) {
	l, err := newLedger(ctx)
	if err != nil {
		return "", err
	}
	v, err := contract.VerifyIdentifier(l, batchID)
	if err != nil {
		return "", err
	}
	return encode(v)
}

func (c *PharmaContract) GetHistory(ctx contractapi.TransactionContextInterface, batchID string) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.GetHistory(l, who, batchID)
	})
}

// FlagDuplicateScan records that a serialized pack was scanned more than once (auditor identity only).
func (c *PharmaContract) FlagDuplicateScan(ctx contractapi.TransactionContextInterface, requestID, batchID, serialHash string, scanCount int64, firstScanTs string) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.FlagDuplicateScan(l, who, requestID, batchID, serialHash, scanCount, firstScanTs)
	})
}

// ListHoldings returns the caller's organization's stock, one record per batch (read-only).
func (c *PharmaContract) ListHoldings(ctx contractapi.TransactionContextInterface) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.ListHoldings(l, who)
	})
}

// ListIncoming returns the pending shipments addressed to the caller's organization (read-only).
func (c *PharmaContract) ListIncoming(ctx contractapi.TransactionContextInterface) (string, error) {
	return withCaller(ctx, func(l contract.Ledger, who contract.Caller) (any, error) {
		return contract.ListIncoming(l, who)
	})
}
