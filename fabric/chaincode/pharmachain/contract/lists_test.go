package contract

import (
	"encoding/json"
	"testing"

	"github.com/pharmachain/chaincode/rules"
)

func holdings(e *env, c Caller) ([]HoldingRecord, error) {
	var out []HoldingRecord
	err := e.s.Run(func(l Ledger) (err error) { out, err = ListHoldings(l, c); return })
	return out, err
}

func incoming(e *env, c Caller) ([]Transfer, error) {
	var out []Transfer
	err := e.s.Run(func(l Ledger) (err error) { out, err = ListIncoming(l, c); return })
	return out, err
}

func TestListHoldingsIsScopedToTheCallersOrganization(t *testing.T) {
	e := newEnv(t)
	e.seed()
	m, err := holdings(e, mfr)
	e.must(err)
	if len(m) != 1 || m[0].BatchID != "B1" || m[0].Available != 1000 {
		t.Fatalf("manufacturer should hold the whole batch: %+v", m)
	}
	w, err := holdings(e, whl)
	e.must(err)
	if len(w) != 0 {
		t.Fatalf("wholesaler holds nothing yet: %+v", w)
	}
	e.must(e.transfer(mfr, "T1", "B1", "WhlOrg", 300))
	e.must(e.receive(whl, "B1", "T1", 300))
	w, _ = holdings(e, whl)
	m, _ = holdings(e, mfr)
	if len(w) != 1 || w[0].Available != 300 || m[0].Available != 700 {
		t.Fatalf("after receipt: wholesaler %+v manufacturer %+v", w, m)
	}
	other, err := holdings(e, mfr2)
	e.must(err)
	if len(other) != 0 {
		t.Fatalf("another manufacturer must not see these holdings: %+v", other)
	}
}

func TestEmptyListingsEncodeAsArraysNotNull(t *testing.T) {
	e := newEnv(t)
	h, err := holdings(e, pharm)
	e.must(err)
	i, err := incoming(e, pharm)
	e.must(err)
	for _, v := range []any{h, i} {
		if b, _ := json.Marshal(v); string(b) != "[]" {
			t.Fatalf("empty listing must be [], got %s", b)
		}
	}
}

func TestListIncomingShowsPendingShipmentsForTheRecipientOnly(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.must(e.transfer(mfr, "T2", "B1", "WhlOrg", 50))
	e.must(e.transfer(mfr, "T3", "B1", "WhlOrg", 60))
	in, err := incoming(e, whl)
	e.must(err)
	if len(in) != 2 || in[0].TransferID != "T2" || in[1].TransferID != "T3" || in[0].Status != rules.TransferPending {
		t.Fatalf("unexpected incoming list: %+v", in)
	}
	for _, c := range []Caller{dist, pharm, mfr} {
		if got, err := incoming(e, c); err != nil || len(got) != 0 {
			t.Fatalf("%s must see nothing: %v %+v", c.Org, err, got)
		}
	}
	e.must(e.receive(whl, "B1", "T2", 50))
	in, _ = incoming(e, whl)
	if len(in) != 1 || in[0].TransferID != "T3" {
		t.Fatalf("a received shipment must leave the list: %+v", in)
	}
}

func TestListingsRefuseAuditorsAndUnregisteredCallers(t *testing.T) {
	e := newEnv(t)
	e.seed()
	ghost := Caller{"Ghost", rules.RoleManufacturer}
	for name, f := range map[string]func(Caller) error{
		"holdings": func(c Caller) error { _, err := holdings(e, c); return err },
		"incoming": func(c Caller) error { _, err := incoming(e, c); return err },
	} {
		if got := rules.CodeOf(f(aud)); got != rules.ErrRoleNotAllowed {
			t.Errorf("%s: auditor got %q", name, got)
		}
		if got := rules.CodeOf(f(ghost)); got != rules.ErrNotParticipant {
			t.Errorf("%s: unregistered caller got %q", name, got)
		}
	}
}
