package contract

import (
	"sort"

	"github.com/pharmachain/chaincode/rules"
)

// ListHoldings returns every holding of the caller's organization (one record per batch it holds or has held).
// It scans all HOLD~ keys, which is fine for the prototype; a larger system would need a secondary index.
func ListHoldings(l Ledger, c Caller) ([]HoldingRecord, error) {
	if _, err := authenticate(l, c, holderRoles); err != nil {
		return nil, err
	}
	kvs, err := l.ListByPrefix("HOLD~")
	if err != nil {
		return nil, err
	}
	out := make([]HoldingRecord, 0)
	for _, kv := range kvs {
		h, err := decodeJSON[HoldingRecord](kv.Key, kv.Value)
		if err != nil {
			return nil, err
		}
		if h.Org == c.Org {
			out = append(out, *h)
		}
	}
	return out, nil
}

// ListIncoming returns the PENDING transfers addressed to the caller's organization, oldest first.
func ListIncoming(l Ledger, c Caller) ([]Transfer, error) {
	if _, err := authenticate(l, c, holderRoles); err != nil {
		return nil, err
	}
	kvs, err := l.ListByPrefix("XFER~")
	if err != nil {
		return nil, err
	}
	out := make([]Transfer, 0)
	for _, kv := range kvs {
		t, err := decodeJSON[Transfer](kv.Key, kv.Value)
		if err != nil {
			return nil, err
		}
		if t.ToOrg == c.Org && t.Status == rules.TransferPending {
			out = append(out, *t)
		}
	}
	sort.SliceStable(out, func(i, j int) bool {
		if !out[i].CreatedTs.Equal(out[j].CreatedTs) {
			return out[i].CreatedTs.Before(out[j].CreatedTs)
		}
		return out[i].TransferID < out[j].TransferID
	})
	return out, nil
}
