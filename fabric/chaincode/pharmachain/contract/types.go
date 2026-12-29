// Package contract holds PharmaChain's transaction logic. It talks to the ledger only through the
// small Ledger interface, so it can be unit-tested without a Fabric network. A thin adapter (added
// separately) maps Fabric's chaincode stub and the caller's certificate onto Ledger and Caller.
package contract

import (
	"encoding/json"
	"time"

	"github.com/pharmachain/chaincode/rules"
)

// Caller is the authenticated identity of the transaction submitter. Org and Role MUST come from
// the Fabric MSP and certificate attributes, never from client-supplied arguments.
type Caller struct {
	Org  string
	Role rules.Role
}

type KV struct {
	Key   string
	Value []byte
}

type HistoryEntry struct {
	TxID      string          `json:"txId"`
	Timestamp time.Time       `json:"timestamp"`
	IsDelete  bool            `json:"isDelete"`
	Value     json.RawMessage `json:"value,omitempty"`
}

// Ledger is the minimum the contract needs. GetState returns (nil, nil) when the key is absent.
// TxTime is the transaction proposal timestamp (client supplied, a documented limitation).
type Ledger interface {
	GetState(key string) ([]byte, error)
	PutState(key string, value []byte) error
	ListByPrefix(prefix string) ([]KV, error)
	History(key string) ([]HistoryEntry, error)
	TxID() string
	TxTime() time.Time
}

type Product struct {
	ProductID       string `json:"productId"`
	Name            string `json:"medicineName"`
	Strength        string `json:"strength"`
	DosageForm      string `json:"dosageForm"`
	ManufacturerOrg string `json:"manufacturerOrg"`
	ApprovedRef     string `json:"approvedRef,omitempty"`
}

type Batch struct {
	BatchID          string            `json:"batchId"`
	ProductID        string            `json:"productId"`
	ManufacturerOrg  string            `json:"manufacturerOrg"`
	MfgDate          string            `json:"mfgDate"`
	ExpiryDate       string            `json:"expiryDate"`
	InitialQty       int64             `json:"initialQty"`
	Status           rules.BatchStatus `json:"status"`
	StatusReason     string            `json:"statusReason,omitempty"`
	RegistrationTxID string            `json:"registrationTxId"`
	DocHash          string            `json:"docHash,omitempty"`
}

type HoldingRecord struct {
	BatchID string `json:"batchId"`
	Org     string `json:"org"`
	rules.Holding
}

type Transfer struct {
	TransferID       string               `json:"transferId"`
	BatchID          string               `json:"batchId"`
	FromOrg          string               `json:"fromOrg"`
	ToOrg            string               `json:"toOrg"`
	Type             rules.TransferType   `json:"type"`
	Qty              int64                `json:"qty"`
	ShipmentRef      string               `json:"shipmentRef,omitempty"`
	Status           rules.TransferStatus `json:"status"`
	RequestID        string               `json:"requestId"`
	RiskAssessmentID string               `json:"riskAssessmentId,omitempty"`
	RiskHash         string               `json:"riskHash,omitempty"`
	ModelVersion     string               `json:"modelVersion,omitempty"`
	RiskBand         string               `json:"riskBand,omitempty"`
	Flagged          bool                 `json:"flagged"`
	CreatedTx        string               `json:"createdTx"`
	CreatedTs        time.Time            `json:"createdTs"`
	ReceivedQty      int64                `json:"receivedQty"`
	ReceivedTs       *time.Time           `json:"receivedTs,omitempty"`
	Resolution       string               `json:"resolution,omitempty"`
}

type Participant struct {
	Org       string           `json:"org"`
	Role      rules.Role       `json:"role"`
	Status    rules.CredStatus `json:"credentialStatus"`
	UpdatedTs time.Time        `json:"updatedTs"`
}

// Inputs.
type ProductInput struct{ ProductID, Name, Strength, DosageForm, ApprovedRef string }

type BatchInput struct {
	BatchID, ProductID, MfgDate, ExpiryDate, DocHash string
	InitialQty                                       int64
}

type TransferInput struct {
	TransferID, BatchID, ToOrg, ShipmentRef            string
	Qty                                                int64
	Type                                               rules.TransferType
	RiskAssessmentID, RiskHash, ModelVersion, RiskBand string
}

// Verification is the result of VerifyIdentifier.
type Verification struct {
	Registered       bool            `json:"registered"`
	Product          Product         `json:"product"`
	Batch            Batch           `json:"batch"`
	Expired          bool            `json:"expiredAtTxTime"`
	Custody          []HoldingRecord `json:"custody"`
	PendingTransfers int             `json:"pendingTransfers"`
	FlaggedTransfers []string        `json:"flaggedTransfers"`
	FlaggedSerials   int             `json:"flaggedSerials"`
}

// HistoryView is the result of GetHistory.
type HistoryView struct {
	BatchHistory []HistoryEntry `json:"batchHistory"`
	Transfers    []Transfer     `json:"transfers"`
}
