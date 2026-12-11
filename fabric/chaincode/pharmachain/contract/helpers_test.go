package contract

import (
	"testing"
	"time"

	"github.com/pharmachain/chaincode/rules"
)

var (
	mfr   = Caller{"MfrOrg", rules.RoleManufacturer}
	mfr2  = Caller{"Mfr2Org", rules.RoleManufacturer}
	whl   = Caller{"WhlOrg", rules.RoleWholesaler}
	dist  = Caller{"DistOrg", rules.RoleDistributor}
	pharm = Caller{"PharmOrg", rules.RolePharmacy}
	aud   = Caller{"AudOrg", rules.RoleAuditor}
)

type env struct {
	t   *testing.T
	s   *memStore
	req int
}

func day(y int, m time.Month, d int) time.Time { return time.Date(y, m, d, 10, 0, 0, 0, time.UTC) }

// newEnv registers all participants and returns a store at 2026-12-08.
func newEnv(t *testing.T) *env {
	e := &env{t: t, s: newStore(day(2026, 12, 8))}
	for _, c := range []Caller{aud, mfr, mfr2, whl, dist, pharm} {
		e.must(e.status(aud, c.Org, c.Role, rules.CredActive))
	}
	return e
}

func (e *env) rid() string { e.req++; return "req-" + string(rune('a'+e.req%26)) + "-" + itoa(e.req) }

func itoa(n int) string {
	if n == 0 {
		return "0"
	}
	s := ""
	for n > 0 {
		s = string(rune('0'+n%10)) + s
		n /= 10
	}
	return s
}

func (e *env) must(err error) {
	e.t.Helper()
	if err != nil {
		e.t.Fatalf("unexpected error: %v", err)
	}
}

func (e *env) status(c Caller, org string, role rules.Role, st rules.CredStatus) error {
	return e.s.Run(func(l Ledger) error { return SetParticipantStatus(l, c, e.rid(), org, role, st) })
}

func (e *env) product(c Caller, id string) error {
	return e.s.Run(func(l Ledger) error {
		_, err := RegisterProduct(l, c, e.rid(), ProductInput{ProductID: id, Name: "Paracetamol", Strength: "500mg", DosageForm: "tablet"})
		return err
	})
}

func (e *env) batch(c Caller, id, prod string, qty int64) error {
	return e.s.Run(func(l Ledger) error {
		_, err := RegisterBatch(l, c, e.rid(), BatchInput{BatchID: id, ProductID: prod, MfgDate: "2026-11-01", ExpiryDate: "2027-12-31", InitialQty: qty})
		return err
	})
}

func (e *env) transfer(c Caller, id, batch, to string, qty int64) error {
	return e.s.Run(func(l Ledger) error {
		_, err := TransferCustody(l, c, e.rid(), TransferInput{TransferID: id, BatchID: batch, ToOrg: to, Qty: qty})
		return err
	})
}

func (e *env) receive(c Caller, batch, id string, qty int64) error {
	return e.s.Run(func(l Ledger) error {
		_, err := ReceiveShipment(l, c, e.rid(), batch, id, qty)
		return err
	})
}

func (e *env) setStatus(c Caller, batch string, st rules.BatchStatus, reason string) error {
	return e.s.Run(func(l Ledger) error {
		_, err := UpdateStatus(l, c, e.rid(), batch, st, reason)
		return err
	})
}

// seed registers product P1 and batch B1 (1000 units) held by the manufacturer.
func (e *env) seed() {
	e.must(e.product(mfr, "P1"))
	e.must(e.batch(mfr, "B1", "P1", 1000))
}

func (e *env) holding(batch, org string) rules.Holding {
	e.t.Helper()
	var h rules.Holding
	err := e.s.Run(func(l Ledger) error {
		r, err := loadHolding(l, batch, org)
		if r != nil {
			h = r.Holding
		}
		return err
	})
	e.must(err)
	return h
}

func (e *env) expect(err error, want rules.Code) {
	e.t.Helper()
	if got := rules.CodeOf(err); got != want {
		e.t.Fatalf("got %q (%v), want %q", got, err, want)
	}
}

// rejected asserts that fn fails with `want` and that no ledger state changed.
func (e *env) rejected(want rules.Code, fn func() error) {
	e.t.Helper()
	before := e.s.snapshot()
	e.expect(fn(), want)
	after := e.s.snapshot()
	if len(before) != len(after) {
		e.t.Fatalf("state size changed after rejected operation (%d -> %d)", len(before), len(after))
	}
	for k, v := range before {
		if after[k] != v {
			e.t.Fatalf("state at %s changed after rejected operation", k)
		}
	}
}
