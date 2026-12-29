package contract

import (
	"sort"

	"github.com/pharmachain/chaincode/rules"
)

// SetParticipantStatus registers or updates a participant. Only an auditor may call it. The first
// auditor bootstraps itself (no prior participant record is required for this call only).
func SetParticipantStatus(l Ledger, c Caller, requestID, org string, role rules.Role, status rules.CredStatus) error {
	if c.Role != rules.RoleAuditor || c.Org == "" {
		return rules.Fail(rules.ErrRoleNotAllowed, "only an auditor can manage participants")
	}
	self, err := getJSON[Participant](l, key("PART", c.Org))
	if err != nil {
		return err
	}
	if self != nil {
		if self.Role != rules.RoleAuditor {
			return rules.Fail(rules.ErrRoleNotAllowed, "certificate role auditor differs from registered role %s", self.Role)
		}
		if self.Status != rules.CredActive {
			return rules.Fail(rules.ErrCallerNotActive, "auditor %s is %s", c.Org, self.Status)
		}
	} else if existing, err := l.ListByPrefix("PART~"); err != nil {
		return err
	} else if len(existing) > 0 { // only the very first auditor may bootstrap an empty registry
		return rules.Fail(rules.ErrNotParticipant, "caller is not a registered auditor")
	}
	if err := validID("org", org); err != nil {
		return err
	}
	if !contains(allRoles, role) {
		return rules.Fail(rules.ErrInvalidInput, "unknown role %q", role)
	}
	if status != rules.CredActive && status != rules.CredSuspended && status != rules.CredRevoked {
		return rules.Fail(rules.ErrInvalidInput, "unknown credential status %q", status)
	}
	if err := useRequestID(l, requestID); err != nil {
		return err
	}
	return putJSON(l, key("PART", org), Participant{Org: org, Role: role, Status: status, UpdatedTs: l.TxTime()})
}

func RegisterProduct(l Ledger, c Caller, requestID string, in ProductInput) (*Product, error) {
	if _, err := authenticate(l, c, []rules.Role{rules.RoleManufacturer}); err != nil {
		return nil, err
	}
	if err := validID("productId", in.ProductID); err != nil {
		return nil, err
	}
	if in.Name == "" || in.Strength == "" || in.DosageForm == "" {
		return nil, rules.Fail(rules.ErrInvalidInput, "medicineName, strength and dosageForm are required")
	}
	if err := useRequestID(l, requestID); err != nil {
		return nil, err
	}
	if p, err := getJSON[Product](l, key("PROD", in.ProductID)); err != nil {
		return nil, err
	} else if p != nil {
		return nil, rules.Fail(rules.ErrAlreadyExists, "product %s already exists", in.ProductID)
	}
	p := Product{ProductID: in.ProductID, Name: in.Name, Strength: in.Strength, DosageForm: in.DosageForm,
		ManufacturerOrg: c.Org, ApprovedRef: in.ApprovedRef}
	return &p, putJSON(l, key("PROD", p.ProductID), p)
}

func RegisterBatch(l Ledger, c Caller, requestID string, in BatchInput) (*Batch, error) {
	if _, err := authenticate(l, c, []rules.Role{rules.RoleManufacturer}); err != nil {
		return nil, err
	}
	if err := validID("batchId", in.BatchID); err != nil {
		return nil, err
	}
	if in.InitialQty <= 0 {
		return nil, rules.Fail(rules.ErrInvalidQuantity, "initial quantity must be positive, got %d", in.InitialQty)
	}
	if in.DocHash != "" && !hexRe.MatchString(in.DocHash) {
		return nil, rules.Fail(rules.ErrInvalidInput, "docHash must be a 64-character hex SHA-256")
	}
	mfg, err := parseDate(in.MfgDate)
	if err != nil {
		return nil, err
	}
	exp, err := parseDate(in.ExpiryDate)
	if err != nil {
		return nil, err
	}
	if err := rules.ValidateBatchDates(mfg, exp, l.TxTime()); err != nil {
		return nil, err
	}
	if err := useRequestID(l, requestID); err != nil {
		return nil, err
	}
	prod, err := getJSON[Product](l, key("PROD", in.ProductID))
	if err != nil {
		return nil, err
	}
	if prod == nil {
		return nil, rules.Fail(rules.ErrNotFound, "product %s is not registered", in.ProductID)
	}
	if prod.ManufacturerOrg != c.Org {
		return nil, rules.Fail(rules.ErrNotOwner, "product %s belongs to another manufacturer", in.ProductID)
	}
	if b, err := getJSON[Batch](l, key("BATCH", in.BatchID)); err != nil {
		return nil, err
	} else if b != nil {
		return nil, rules.Fail(rules.ErrAlreadyExists, "batch %s already exists", in.BatchID)
	}
	b := Batch{BatchID: in.BatchID, ProductID: in.ProductID, ManufacturerOrg: c.Org, MfgDate: in.MfgDate,
		ExpiryDate: in.ExpiryDate, InitialQty: in.InitialQty, Status: rules.StatusActive,
		RegistrationTxID: l.TxID(), DocHash: in.DocHash}
	if err := putJSON(l, key("BATCH", b.BatchID), b); err != nil {
		return nil, err
	}
	h := HoldingRecord{BatchID: b.BatchID, Org: c.Org, Holding: rules.Holding{Available: b.InitialQty}}
	return &b, saveHolding(l, &h)
}

func validateRisk(in TransferInput) error {
	switch in.RiskBand {
	case "", "LOW", "MEDIUM", "HIGH":
	default:
		return rules.Fail(rules.ErrInvalidRisk, "riskBand must be LOW, MEDIUM or HIGH")
	}
	if in.RiskHash != "" && !hexRe.MatchString(in.RiskHash) {
		return rules.Fail(rules.ErrInvalidRisk, "riskHash must be a 64-character hex digest")
	}
	if in.RiskAssessmentID != "" && !idRe.MatchString(in.RiskAssessmentID) {
		return rules.Fail(rules.ErrInvalidRisk, "riskAssessmentId has an invalid format")
	}
	if len(in.ModelVersion) > 64 {
		return rules.Fail(rules.ErrInvalidRisk, "modelVersion is too long")
	}
	return nil
}

// TransferCustody is phase 1: stock moves from the sender's available quantity to in-transit.
// Risk fields are ADVISORY: they are format-checked and stored, never used to accept or reject.
func TransferCustody(l Ledger, c Caller, requestID string, in TransferInput) (*Transfer, error) {
	if _, err := authenticate(l, c, holderRoles); err != nil {
		return nil, err
	}
	if err := validID("transferId", in.TransferID); err != nil {
		return nil, err
	}
	if err := validID("batchId", in.BatchID); err != nil {
		return nil, err
	}
	if err := validID("toOrg", in.ToOrg); err != nil {
		return nil, err
	}
	if in.Type == "" {
		in.Type = rules.TransferForward
	}
	if err := validateRisk(in); err != nil {
		return nil, err
	}
	if err := useRequestID(l, requestID); err != nil {
		return nil, err
	}
	to, err := getJSON[Participant](l, key("PART", in.ToOrg))
	if err != nil {
		return nil, err
	}
	if to == nil {
		return nil, rules.Fail(rules.ErrNotParticipant, "recipient %s is not registered", in.ToOrg)
	}
	batch, err := loadBatch(l, in.BatchID)
	if err != nil {
		return nil, err
	}
	exp, err := parseDate(batch.ExpiryDate)
	if err != nil {
		return nil, err
	}
	if t, err := getJSON[Transfer](l, key("XFER", in.BatchID, in.TransferID)); err != nil {
		return nil, err
	} else if t != nil {
		return nil, rules.Fail(rules.ErrAlreadyExists, "transfer %s already exists", in.TransferID)
	}
	from, err := loadHolding(l, in.BatchID, c.Org)
	if err != nil {
		return nil, err
	}
	if err := rules.ValidateTransfer(rules.TransferInput{
		Type: in.Type, FromRole: c.Role, ToRole: to.Role, FromCred: rules.CredActive, ToCred: to.Status,
		Qty: in.Qty, Available: from.Available, BatchStatus: batch.Status, Now: l.TxTime(), BatchExpiry: exp,
	}); err != nil {
		return nil, err
	}
	if err := from.Ship(in.Qty, in.Type == rules.TransferReturn); err != nil {
		return nil, err
	}
	t := Transfer{TransferID: in.TransferID, BatchID: in.BatchID, FromOrg: c.Org, ToOrg: in.ToOrg, Type: in.Type,
		Qty: in.Qty, ShipmentRef: in.ShipmentRef, Status: rules.TransferPending, RequestID: requestID,
		RiskAssessmentID: in.RiskAssessmentID, RiskHash: in.RiskHash, ModelVersion: in.ModelVersion,
		RiskBand: in.RiskBand, Flagged: in.RiskBand == "HIGH", CreatedTx: l.TxID(), CreatedTs: l.TxTime()}
	if err := saveHolding(l, from); err != nil {
		return nil, err
	}
	return &t, putJSON(l, key("XFER", t.BatchID, t.TransferID), t)
}

// ReceiveShipment is phase 2. The recipient is credited only what it reports as received.
func ReceiveShipment(l Ledger, c Caller, requestID, batchID, transferID string, receivedQty int64) (*Transfer, error) {
	p, err := authenticate(l, c, holderRoles)
	if err != nil {
		return nil, err
	}
	if err := validID("batchId", batchID); err != nil {
		return nil, err
	}
	if err := validID("transferId", transferID); err != nil {
		return nil, err
	}
	if err := useRequestID(l, requestID); err != nil {
		return nil, err
	}
	t, err := getJSON[Transfer](l, key("XFER", batchID, transferID))
	if err != nil {
		return nil, err
	}
	if t == nil {
		return nil, rules.Fail(rules.ErrNotFound, "transfer %s not found for batch %s", transferID, batchID)
	}
	batch, err := loadBatch(l, batchID)
	if err != nil {
		return nil, err
	}
	exp, err := parseDate(batch.ExpiryDate)
	if err != nil {
		return nil, err
	}
	if err := rules.ValidateReceive(rules.ReceiveInput{CallerOrg: c.Org, ToOrg: t.ToOrg, CallerCred: p.Status,
		TransferStatus: t.Status, Shipped: t.Qty, Received: receivedQty, BatchStatus: batch.Status,
		Now: l.TxTime(), BatchExpiry: exp}); err != nil {
		return nil, err
	}
	sender, err := loadHolding(l, batchID, t.FromOrg)
	if err != nil {
		return nil, err
	}
	recipient, err := loadHolding(l, batchID, t.ToOrg)
	if err != nil {
		return nil, err
	}
	st, err := rules.Receive(&sender.Holding, &recipient.Holding, t.Qty, receivedQty)
	if err != nil {
		return nil, err
	}
	now := l.TxTime()
	t.Status, t.ReceivedQty, t.ReceivedTs = st, receivedQty, &now
	if err := saveHolding(l, sender); err != nil {
		return nil, err
	}
	if err := saveHolding(l, recipient); err != nil {
		return nil, err
	}
	return t, putJSON(l, key("XFER", batchID, transferID), t)
}

// UpdateStatus changes the batch-level lifecycle state (see rules.ValidateTransition).
func UpdateStatus(l Ledger, c Caller, requestID, batchID string, newStatus rules.BatchStatus, reason string) (*Batch, error) {
	if _, err := authenticate(l, c, allRoles); err != nil {
		return nil, err
	}
	if err := validID("batchId", batchID); err != nil {
		return nil, err
	}
	if err := useRequestID(l, requestID); err != nil {
		return nil, err
	}
	b, err := loadBatch(l, batchID)
	if err != nil {
		return nil, err
	}
	if c.Role == rules.RoleManufacturer && b.ManufacturerOrg != c.Org {
		return nil, rules.Fail(rules.ErrNotOwner, "batch %s belongs to another manufacturer", batchID)
	}
	exp, err := parseDate(b.ExpiryDate)
	if err != nil {
		return nil, err
	}
	if err := rules.ValidateTransition(b.Status, newStatus, c.Role, reason, l.TxTime(), exp); err != nil {
		return nil, err
	}
	b.Status, b.StatusReason = newStatus, reason
	return b, putJSON(l, key("BATCH", batchID), b)
}

// ReportDamaged is the quantity-level "damaged" state: the custodian removes qty from available stock.
func ReportDamaged(l Ledger, c Caller, requestID, batchID string, qty int64) (*HoldingRecord, error) {
	if _, err := authenticate(l, c, holderRoles); err != nil {
		return nil, err
	}
	if err := validID("batchId", batchID); err != nil {
		return nil, err
	}
	if err := useRequestID(l, requestID); err != nil {
		return nil, err
	}
	if _, err := loadBatch(l, batchID); err != nil {
		return nil, err
	}
	h, err := loadHolding(l, batchID, c.Org)
	if err != nil {
		return nil, err
	}
	if err := h.WriteOffDamaged(qty); err != nil {
		return nil, err
	}
	return h, saveHolding(l, h)
}

// ResolveInTransit lets an auditor settle a PENDING transfer whose batch is no longer movable
// (not ACTIVE, or expired). resolution is RETURN_TO_SENDER or WRITE_OFF.
func ResolveInTransit(l Ledger, c Caller, requestID, batchID, transferID, resolution string) (*Transfer, error) {
	if _, err := authenticate(l, c, []rules.Role{rules.RoleAuditor}); err != nil {
		return nil, err
	}
	if resolution != "RETURN_TO_SENDER" && resolution != "WRITE_OFF" {
		return nil, rules.Fail(rules.ErrInvalidInput, "resolution must be RETURN_TO_SENDER or WRITE_OFF")
	}
	if err := validID("batchId", batchID); err != nil {
		return nil, err
	}
	if err := validID("transferId", transferID); err != nil {
		return nil, err
	}
	if err := useRequestID(l, requestID); err != nil {
		return nil, err
	}
	t, err := getJSON[Transfer](l, key("XFER", batchID, transferID))
	if err != nil {
		return nil, err
	}
	if t == nil {
		return nil, rules.Fail(rules.ErrNotFound, "transfer %s not found for batch %s", transferID, batchID)
	}
	if t.Status != rules.TransferPending {
		return nil, rules.Fail(rules.ErrTransferNotPending, "transfer is %s", t.Status)
	}
	b, err := loadBatch(l, batchID)
	if err != nil {
		return nil, err
	}
	exp, err := parseDate(b.ExpiryDate)
	if err != nil {
		return nil, err
	}
	if b.Status == rules.StatusActive && !rules.IsExpired(l.TxTime(), exp) {
		return nil, rules.Fail(rules.ErrNotResolvable, "batch is active and not expired; the recipient can still receive")
	}
	h, err := loadHolding(l, batchID, t.FromOrg)
	if err != nil {
		return nil, err
	}
	if err := h.ResolveInTransit(t.Qty, resolution == "WRITE_OFF"); err != nil {
		return nil, err
	}
	t.Status, t.Resolution = rules.TransferResolved, resolution
	if err := saveHolding(l, h); err != nil {
		return nil, err
	}
	return t, putJSON(l, key("XFER", batchID, transferID), t)
}

func listTransfers(l Ledger, batchID string) ([]Transfer, error) {
	kvs, err := l.ListByPrefix(key("XFER", batchID) + "~")
	if err != nil {
		return nil, err
	}
	out := make([]Transfer, 0, len(kvs))
	for _, kv := range kvs {
		t, err := decodeJSON[Transfer](kv.Key, kv.Value)
		if err != nil {
			return nil, err
		}
		out = append(out, *t)
	}
	sort.SliceStable(out, func(i, j int) bool {
		if !out[i].CreatedTs.Equal(out[j].CreatedTs) {
			return out[i].CreatedTs.Before(out[j].CreatedTs)
		}
		return out[i].TransferID < out[j].TransferID
	})
	return out, nil
}

// VerifyIdentifier is read-only. An unknown batch returns ERR_NOT_FOUND (the backend maps it to
// "unregistered"). Tiering (public vs authorized view) is done by the backend.
func VerifyIdentifier(l Ledger, batchID string) (*Verification, error) {
	if err := validID("batchId", batchID); err != nil {
		return nil, err
	}
	b, err := loadBatch(l, batchID)
	if err != nil {
		return nil, err
	}
	prod, err := getJSON[Product](l, key("PROD", b.ProductID))
	if err != nil {
		return nil, err
	}
	exp, err := parseDate(b.ExpiryDate)
	if err != nil {
		return nil, err
	}
	v := Verification{Registered: true, Batch: *b, Expired: rules.IsExpired(l.TxTime(), exp), FlaggedTransfers: []string{}}
	if prod != nil {
		v.Product = *prod
	}
	hs, err := l.ListByPrefix(key("HOLD", batchID) + "~")
	if err != nil {
		return nil, err
	}
	for _, kv := range hs {
		h, err := decodeJSON[HoldingRecord](kv.Key, kv.Value)
		if err != nil {
			return nil, err
		}
		v.Custody = append(v.Custody, *h)
	}
	ts, err := listTransfers(l, batchID)
	if err != nil {
		return nil, err
	}
	for _, t := range ts {
		if t.Status == rules.TransferPending {
			v.PendingTransfers++
		}
		if t.Flagged {
			v.FlaggedTransfers = append(v.FlaggedTransfers, t.TransferID)
		}
	}
	sf, err := l.ListByPrefix(key("SER", batchID) + "~")
	if err != nil {
		return nil, err
	}
	v.FlaggedSerials = len(sf)
	return &v, nil
}

// GetHistory returns the batch's key history and its transfers. Auditors may read any batch; a
// manufacturer its own; other participants only batches they hold or have held.
func GetHistory(l Ledger, c Caller, batchID string) (*HistoryView, error) {
	if _, err := authenticate(l, c, allRoles); err != nil {
		return nil, err
	}
	b, err := loadBatch(l, batchID)
	if err != nil {
		return nil, err
	}
	allowed := c.Role == rules.RoleAuditor || (c.Role == rules.RoleManufacturer && b.ManufacturerOrg == c.Org)
	if !allowed {
		if h, err := getJSON[HoldingRecord](l, key("HOLD", batchID, c.Org)); err != nil {
			return nil, err
		} else if h != nil {
			allowed = true
		}
	}
	if !allowed {
		return nil, rules.Fail(rules.ErrRoleNotAllowed, "%s has no custody relationship with batch %s", c.Org, batchID)
	}
	hist, err := l.History(key("BATCH", batchID))
	if err != nil {
		return nil, err
	}
	ts, err := listTransfers(l, batchID)
	if err != nil {
		return nil, err
	}
	return &HistoryView{BatchHistory: hist, Transfers: ts}, nil
}
