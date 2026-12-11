package contract

import (
	"errors"
	"testing"

	"github.com/pharmachain/chaincode/rules"
)

// failLedger makes the n-th ledger call (read, write, list or history) fail.
type failLedger struct {
	Ledger
	n, calls int
	tripped  bool
}

var errIO = errors.New("injected ledger failure")

func (f *failLedger) hit() error {
	f.calls++
	if f.calls == f.n {
		f.tripped = true
		return errIO
	}
	return nil
}
func (f *failLedger) GetState(k string) ([]byte, error) {
	if err := f.hit(); err != nil {
		return nil, err
	}
	return f.Ledger.GetState(k)
}
func (f *failLedger) PutState(k string, v []byte) error {
	if err := f.hit(); err != nil {
		return err
	}
	return f.Ledger.PutState(k, v)
}
func (f *failLedger) ListByPrefix(p string) ([]KV, error) {
	if err := f.hit(); err != nil {
		return nil, err
	}
	return f.Ledger.ListByPrefix(p)
}
func (f *failLedger) History(k string) ([]HistoryEntry, error) {
	if err := f.hit(); err != nil {
		return nil, err
	}
	return f.Ledger.History(k)
}

// For every possible failure point of op: the error must surface and nothing may be committed.
func TestLedgerFailuresPropagateAndCommitNothing(t *testing.T) {
	ops := map[string]func(e *env) func(l Ledger) error{
		"RegisterProduct": func(e *env) func(Ledger) error {
			return func(l Ledger) error {
				_, err := RegisterProduct(l, mfr, "q1", ProductInput{ProductID: "P2", Name: "n", Strength: "s", DosageForm: "d"})
				return err
			}
		},
		"RegisterBatch": func(e *env) func(Ledger) error {
			return func(l Ledger) error {
				_, err := RegisterBatch(l, mfr, "q2", BatchInput{BatchID: "B2", ProductID: "P1", MfgDate: "2026-11-01", ExpiryDate: "2027-12-31", InitialQty: 50})
				return err
			}
		},
		"TransferCustody": func(e *env) func(Ledger) error {
			return func(l Ledger) error {
				_, err := TransferCustody(l, mfr, "q3", TransferInput{TransferID: "TX", BatchID: "B1", ToOrg: "WhlOrg", Qty: 10})
				return err
			}
		},
		"ReceiveShipment": func(e *env) func(Ledger) error {
			e.must(e.transfer(mfr, "T9", "B1", "WhlOrg", 40))
			return func(l Ledger) error { _, err := ReceiveShipment(l, whl, "q4", "B1", "T9", 40); return err }
		},
		"UpdateStatus": func(e *env) func(Ledger) error {
			return func(l Ledger) error {
				_, err := UpdateStatus(l, mfr, "q5", "B1", rules.StatusQuarantined, "r")
				return err
			}
		},
		"ReportDamaged": func(e *env) func(Ledger) error {
			return func(l Ledger) error { _, err := ReportDamaged(l, mfr, "q6", "B1", 5); return err }
		},
		"ResolveInTransit": func(e *env) func(Ledger) error {
			e.must(e.transfer(mfr, "T8", "B1", "WhlOrg", 40))
			e.must(e.setStatus(mfr, "B1", rules.StatusRecalled, "r"))
			return func(l Ledger) error {
				_, err := ResolveInTransit(l, aud, "q7", "B1", "T8", "WRITE_OFF")
				return err
			}
		},
		"SetParticipantStatus": func(e *env) func(Ledger) error {
			return func(l Ledger) error {
				return SetParticipantStatus(l, aud, "q8", "NewOrg", rules.RoleWholesaler, rules.CredActive)
			}
		},
		"VerifyIdentifier": func(e *env) func(Ledger) error {
			return func(l Ledger) error { _, err := VerifyIdentifier(l, "B1"); return err }
		},
		"GetHistory": func(e *env) func(Ledger) error {
			e.must(e.transfer(mfr, "T7", "B1", "WhlOrg", 10))
			return func(l Ledger) error { _, err := GetHistory(l, whl, "B1"); return err }
		},
	}
	for name, build := range ops {
		e := newEnv(t)
		e.seed()
		op := build(e)
		for n := 1; n < 200; n++ {
			before := e.s.snapshot()
			var f *failLedger
			err := e.s.Run(func(l Ledger) error { f = &failLedger{Ledger: l, n: n}; return op(f) })
			if !f.tripped {
				if err != nil && rules.CodeOf(err) == "" {
					t.Fatalf("%s: op failed without injected failure: %v", name, err)
				}
				break // n is past the operation's last ledger call
			}
			if !errors.Is(err, errIO) {
				t.Fatalf("%s: failure at call %d was swallowed or replaced: %v", name, n, err)
			}
			after := e.s.snapshot()
			if len(before) != len(after) {
				t.Fatalf("%s: failure at call %d committed state", name, n)
			}
			for k, v := range before {
				if after[k] != v {
					t.Fatalf("%s: failure at call %d changed %s", name, n, k)
				}
			}
		}
	}
}
