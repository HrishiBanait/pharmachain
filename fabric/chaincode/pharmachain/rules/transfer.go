package rules

import "time"

// forwardRoutes lists the allowed FORWARD role pairs (design pack, section 5).
var forwardRoutes = map[Role][]Role{
	RoleManufacturer: {RoleWholesaler, RoleDistributor},
	RoleWholesaler:   {RoleDistributor},
	RoleDistributor:  {RolePharmacy},
}

// AllowedRoute reports whether stock may move from one role to another.
// RETURN transfers use the forward pairs in the opposite direction.
func AllowedRoute(from, to Role, t TransferType) bool {
	switch t {
	case TransferForward:
		for _, r := range forwardRoutes[from] {
			if r == to {
				return true
			}
		}
	case TransferReturn:
		for _, r := range forwardRoutes[to] {
			if r == from {
				return true
			}
		}
	}
	return false
}

// TransferInput is everything ValidateTransfer needs. All values must come
// from ledger state and the caller's certificate, never from client claims.
type TransferInput struct {
	Type        TransferType
	FromRole    Role
	ToRole      Role
	FromCred    CredStatus
	ToCred      CredStatus
	Qty         int64
	Available   int64 // sender's available quantity for this batch
	BatchStatus BatchStatus
	Now         time.Time
	BatchExpiry time.Time
}

// ValidateTransfer applies the deterministic checks for TransferCustody in a
// fixed order so that rejection reasons are stable and testable.
func ValidateTransfer(in TransferInput) error {
	if in.Type != TransferForward && in.Type != TransferReturn {
		return fail(ErrInvalidInput, "unknown transfer type %q", in.Type)
	}
	if in.Qty <= 0 {
		return fail(ErrInvalidQuantity, "quantity must be positive, got %d", in.Qty)
	}
	if in.FromCred != CredActive {
		return fail(ErrSenderNotActive, "sender credential is %s", in.FromCred)
	}
	if in.ToCred != CredActive {
		return fail(ErrRecipientNotActive, "recipient credential is %s", in.ToCred)
	}
	if !AllowedRoute(in.FromRole, in.ToRole, in.Type) {
		return fail(ErrInvalidRoute, "%s transfer %s -> %s is not allowed", in.Type, in.FromRole, in.ToRole)
	}
	if in.BatchStatus != StatusActive {
		return fail(ErrBatchNotActive, "batch is %s", in.BatchStatus)
	}
	if IsExpired(in.Now, in.BatchExpiry) {
		return fail(ErrBatchExpired, "batch expired")
	}
	if in.Qty > in.Available {
		return fail(ErrInsufficientQty, "requested %d, available %d", in.Qty, in.Available)
	}
	return nil
}

// ReceiveInput is everything ValidateReceive needs.
type ReceiveInput struct {
	CallerOrg      string
	ToOrg          string
	CallerCred     CredStatus
	TransferStatus TransferStatus
	Shipped        int64
	Received       int64
	BatchStatus    BatchStatus
	Now            time.Time
	BatchExpiry    time.Time
}

// ValidateReceive applies the deterministic checks for ReceiveShipment.
// Receiving fewer units than shipped is allowed and becomes a DISCREPANCY.
func ValidateReceive(in ReceiveInput) error {
	if in.CallerOrg == "" || in.CallerOrg != in.ToOrg {
		return fail(ErrNotRecipient, "caller is not the addressed recipient")
	}
	if in.CallerCred != CredActive {
		return fail(ErrRecipientNotActive, "recipient credential is %s", in.CallerCred)
	}
	if in.TransferStatus != TransferPending {
		return fail(ErrTransferNotPending, "transfer is %s", in.TransferStatus)
	}
	if in.Received < 0 || in.Received > in.Shipped {
		return fail(ErrReceivedExceedsSent, "received %d outside 0..%d", in.Received, in.Shipped)
	}
	if in.BatchStatus != StatusActive {
		return fail(ErrBatchNotActive, "batch is %s", in.BatchStatus)
	}
	if IsExpired(in.Now, in.BatchExpiry) {
		return fail(ErrBatchExpired, "batch expired")
	}
	return nil
}
