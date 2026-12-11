package rules

type Role string

const (
	RoleManufacturer Role = "manufacturer"
	RoleWholesaler   Role = "wholesaler"
	RoleDistributor  Role = "distributor"
	RolePharmacy     Role = "pharmacy"
	RoleAuditor      Role = "auditor"
)

// BatchStatus is the batch-level lifecycle state. Returned and damaged stock
// are tracked as quantities on holdings, not as batch statuses (design pack, 4.3).
type BatchStatus string

const (
	StatusActive      BatchStatus = "ACTIVE"
	StatusQuarantined BatchStatus = "QUARANTINED"
	StatusRecalled    BatchStatus = "RECALLED"
	StatusExpired     BatchStatus = "EXPIRED"
)

type CredStatus string

const (
	CredActive    CredStatus = "ACTIVE"
	CredSuspended CredStatus = "SUSPENDED"
	CredRevoked   CredStatus = "REVOKED"
)

type TransferType string

const (
	TransferForward TransferType = "FORWARD"
	TransferReturn  TransferType = "RETURN"
)

type TransferStatus string

const (
	TransferPending     TransferStatus = "PENDING"
	TransferReceived    TransferStatus = "RECEIVED"
	TransferDiscrepancy TransferStatus = "DISCREPANCY"
	TransferResolved    TransferStatus = "RESOLVED" // stranded in-transit stock settled by an auditor
)

func validBatchStatus(s BatchStatus) bool {
	switch s {
	case StatusActive, StatusQuarantined, StatusRecalled, StatusExpired:
		return true
	}
	return false
}
