package rules

import "testing"

func okTransfer() TransferInput {
	return TransferInput{
		Type: TransferForward, FromRole: RoleManufacturer, ToRole: RoleWholesaler,
		FromCred: CredActive, ToCred: CredActive, Qty: 100, Available: 1000,
		BatchStatus: StatusActive, Now: today, BatchExpiry: expiry,
	}
}

func TestAllowedRoute(t *testing.T) {
	yes := [][2]Role{
		{RoleManufacturer, RoleWholesaler}, {RoleManufacturer, RoleDistributor},
		{RoleWholesaler, RoleDistributor}, {RoleDistributor, RolePharmacy},
	}
	for _, p := range yes {
		if !AllowedRoute(p[0], p[1], TransferForward) {
			t.Errorf("forward %s->%s should be allowed", p[0], p[1])
		}
		if !AllowedRoute(p[1], p[0], TransferReturn) {
			t.Errorf("return %s->%s should be allowed", p[1], p[0])
		}
		if AllowedRoute(p[1], p[0], TransferForward) {
			t.Errorf("forward %s->%s must be rejected", p[1], p[0])
		}
		if AllowedRoute(p[0], p[1], TransferReturn) {
			t.Errorf("return %s->%s must be rejected", p[0], p[1])
		}
	}
	no := [][2]Role{
		{RoleManufacturer, RolePharmacy}, {RoleWholesaler, RolePharmacy},
		{RolePharmacy, RolePharmacy}, {RoleAuditor, RolePharmacy}, {RoleManufacturer, RoleAuditor},
		{RoleWholesaler, RoleWholesaler},
	}
	for _, p := range no {
		if AllowedRoute(p[0], p[1], TransferForward) || AllowedRoute(p[0], p[1], TransferReturn) {
			t.Errorf("%s->%s must never be allowed", p[0], p[1])
		}
	}
}

func TestValidateTransfer(t *testing.T) {
	mod := func(f func(*TransferInput)) TransferInput { in := okTransfer(); f(&in); return in }
	cases := []struct {
		name string
		in   TransferInput
		want Code
	}{
		{"valid", okTransfer(), ""},
		{"exactly all available", mod(func(i *TransferInput) { i.Qty = 1000 }), ""},
		{"zero qty", mod(func(i *TransferInput) { i.Qty = 0 }), ErrInvalidQuantity},
		{"negative qty", mod(func(i *TransferInput) { i.Qty = -5 }), ErrInvalidQuantity},
		{"exceeds available by one", mod(func(i *TransferInput) { i.Qty = 1001 }), ErrInsufficientQty},
		{"sender suspended", mod(func(i *TransferInput) { i.FromCred = CredSuspended }), ErrSenderNotActive},
		{"sender revoked", mod(func(i *TransferInput) { i.FromCred = CredRevoked }), ErrSenderNotActive},
		{"recipient revoked", mod(func(i *TransferInput) { i.ToCred = CredRevoked }), ErrRecipientNotActive},
		{"skip tier", mod(func(i *TransferInput) { i.ToRole = RolePharmacy }), ErrInvalidRoute},
		{"auditor sender", mod(func(i *TransferInput) { i.FromRole = RoleAuditor }), ErrInvalidRoute},
		{"backwards forward", mod(func(i *TransferInput) { i.FromRole, i.ToRole = RoleWholesaler, RoleManufacturer }), ErrInvalidRoute},
		{"quarantined", mod(func(i *TransferInput) { i.BatchStatus = StatusQuarantined }), ErrBatchNotActive},
		{"recalled", mod(func(i *TransferInput) { i.BatchStatus = StatusRecalled }), ErrBatchNotActive},
		{"status expired", mod(func(i *TransferInput) { i.BatchStatus = StatusExpired }), ErrBatchNotActive},
		{"active but past expiry", mod(func(i *TransferInput) { i.Now = d(2027, 7, 1) }), ErrBatchExpired},
		{"valid return", mod(func(i *TransferInput) { i.Type = TransferReturn; i.FromRole, i.ToRole = RolePharmacy, RoleDistributor }), ""},
		{"unknown type", mod(func(i *TransferInput) { i.Type = "SWAP" }), ErrInvalidInput},
	}
	for _, c := range cases {
		if got := CodeOf(ValidateTransfer(c.in)); got != c.want {
			t.Errorf("%s: got %q want %q", c.name, got, c.want)
		}
	}
}

func TestValidateReceive(t *testing.T) {
	ok := ReceiveInput{CallerOrg: "WholesalerOrg", ToOrg: "WholesalerOrg", CallerCred: CredActive,
		TransferStatus: TransferPending, Shipped: 100, Received: 100,
		BatchStatus: StatusActive, Now: today, BatchExpiry: expiry}
	mod := func(f func(*ReceiveInput)) ReceiveInput { in := ok; f(&in); return in }
	cases := []struct {
		name string
		in   ReceiveInput
		want Code
	}{
		{"valid full", ok, ""},
		{"valid short (discrepancy)", mod(func(i *ReceiveInput) { i.Received = 90 }), ""},
		{"valid zero received", mod(func(i *ReceiveInput) { i.Received = 0 }), ""},
		{"wrong org", mod(func(i *ReceiveInput) { i.CallerOrg = "PharmacyOrg" }), ErrNotRecipient},
		{"empty caller", mod(func(i *ReceiveInput) { i.CallerOrg = ""; i.ToOrg = "" }), ErrNotRecipient},
		{"revoked recipient", mod(func(i *ReceiveInput) { i.CallerCred = CredRevoked }), ErrRecipientNotActive},
		{"already received", mod(func(i *ReceiveInput) { i.TransferStatus = TransferReceived }), ErrTransferNotPending},
		{"already discrepancy", mod(func(i *ReceiveInput) { i.TransferStatus = TransferDiscrepancy }), ErrTransferNotPending},
		{"received more than shipped", mod(func(i *ReceiveInput) { i.Received = 101 }), ErrReceivedExceedsSent},
		{"negative received", mod(func(i *ReceiveInput) { i.Received = -1 }), ErrReceivedExceedsSent},
		{"batch recalled mid-transit", mod(func(i *ReceiveInput) { i.BatchStatus = StatusRecalled }), ErrBatchNotActive},
		{"batch quarantined mid-transit", mod(func(i *ReceiveInput) { i.BatchStatus = StatusQuarantined }), ErrBatchNotActive},
		{"expired at receipt", mod(func(i *ReceiveInput) { i.Now = d(2027, 7, 1) }), ErrBatchExpired},
	}
	for _, c := range cases {
		if got := CodeOf(ValidateReceive(c.in)); got != c.want {
			t.Errorf("%s: got %q want %q", c.name, got, c.want)
		}
	}
}
