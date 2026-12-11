package rules

// Holding is one organization's stock of one batch.
//
// Conservation invariant: summed over all holdings of a batch,
// Available + InTransitOut + Damaged + Disputed == initial quantity.
// ReceivedTotal and ReturnedOutTotal are informational counters and are NOT
// part of the invariant.
type Holding struct {
	Available        int64 `json:"availableQty"`
	InTransitOut     int64 `json:"inTransitOutQty"`
	Damaged          int64 `json:"damagedQty"`
	Disputed         int64 `json:"disputedQty"` // shortfalls recorded against this sender
	ReceivedTotal    int64 `json:"receivedTotal"`
	ReturnedOutTotal int64 `json:"returnedOutTotal"`
}

// Accounted is the part of the holding counted by the conservation invariant.
func (h Holding) Accounted() int64 {
	return h.Available + h.InTransitOut + h.Damaged + h.Disputed
}

// Ship moves qty from Available to InTransitOut (phase 1 of a transfer).
func (h *Holding) Ship(qty int64, isReturn bool) error {
	if qty <= 0 {
		return fail(ErrInvalidQuantity, "quantity must be positive, got %d", qty)
	}
	if qty > h.Available {
		return fail(ErrInsufficientQty, "requested %d, available %d", qty, h.Available)
	}
	h.Available -= qty
	h.InTransitOut += qty
	if isReturn {
		h.ReturnedOutTotal += qty
	}
	return nil
}

// Receive completes a transfer (phase 2). The recipient is credited only what
// was received; any shortfall stays accounted as Disputed on the sender.
func Receive(sender, recipient *Holding, shipped, received int64) (TransferStatus, error) {
	if shipped <= 0 {
		return "", fail(ErrInvalidQuantity, "shipped quantity must be positive, got %d", shipped)
	}
	if received < 0 || received > shipped {
		return "", fail(ErrReceivedExceedsSent, "received %d outside 0..%d", received, shipped)
	}
	if shipped > sender.InTransitOut {
		return "", fail(ErrConservation, "sender has only %d in transit, transfer shipped %d", sender.InTransitOut, shipped)
	}
	sender.InTransitOut -= shipped
	sender.Disputed += shipped - received
	recipient.Available += received
	recipient.ReceivedTotal += received
	if received == shipped {
		return TransferReceived, nil
	}
	return TransferDiscrepancy, nil
}

// ResolveInTransit settles stock stuck in transit (for example when its batch was recalled
// mid-shipment). The stock either returns to the sender's Available or is written off as Damaged.
func (h *Holding) ResolveInTransit(qty int64, writeOff bool) error {
	if qty <= 0 {
		return fail(ErrInvalidQuantity, "quantity must be positive, got %d", qty)
	}
	if qty > h.InTransitOut {
		return fail(ErrConservation, "only %d in transit, cannot resolve %d", h.InTransitOut, qty)
	}
	h.InTransitOut -= qty
	if writeOff {
		h.Damaged += qty
	} else {
		h.Available += qty
	}
	return nil
}

// WriteOffDamaged moves qty from Available to Damaged.
func (h *Holding) WriteOffDamaged(qty int64) error {
	if qty <= 0 {
		return fail(ErrInvalidQuantity, "quantity must be positive, got %d", qty)
	}
	if qty > h.Available {
		return fail(ErrInsufficientQty, "requested %d, available %d", qty, h.Available)
	}
	h.Available -= qty
	h.Damaged += qty
	return nil
}

// CheckConservation verifies the invariant and that no counter is negative.
func CheckConservation(initial int64, holdings ...Holding) error {
	var sum int64
	for i, h := range holdings {
		if h.Available < 0 || h.InTransitOut < 0 || h.Damaged < 0 || h.Disputed < 0 {
			return fail(ErrConservation, "holding %d has a negative counter: %+v", i, h)
		}
		sum += h.Accounted()
	}
	if sum != initial {
		return fail(ErrConservation, "accounted %d != initial %d", sum, initial)
	}
	return nil
}
