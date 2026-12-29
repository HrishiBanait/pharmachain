package contract

import (
	"errors"
	"strings"
	"testing"

	"github.com/pharmachain/chaincode/rules"
)

var hash1 = strings.Repeat("ab", 32)

const ts0 = "2026-12-20T10:00:00Z"

func flag(e *env, c Caller, batch, hash string, n int64, rid string) (*SerialFlag, error) {
	var out *SerialFlag
	err := e.s.Run(func(l Ledger) (err error) { out, err = FlagDuplicateScan(l, c, rid, batch, hash, n, ts0); return })
	return out, err
}

func TestFlagRecordsAndRaisesOneRecordPerSerial(t *testing.T) {
	e := newEnv(t)
	e.seed()
	f, err := flag(e, aud, "B1", hash1, 2, e.rid())
	e.must(err)
	if f.ScanCount != 2 || f.FlagCount != 1 || f.FlaggedBy != "AudOrg" || f.SerialHash != hash1 || f.BatchID != "B1" {
		t.Fatalf("unexpected first flag: %+v", f)
	}
	f, err = flag(e, aud, "B1", strings.ToUpper(hash1), 3, e.rid()) // upper-case input is the same serial
	e.must(err)
	if f.ScanCount != 3 || f.FlagCount != 2 {
		t.Fatalf("unexpected raised flag: %+v", f)
	}
	var v *Verification
	e.must(e.s.Run(func(l Ledger) (err error) { v, err = VerifyIdentifier(l, "B1"); return }))
	if v.FlaggedSerials != 1 {
		t.Fatalf("one serial is flagged, verification says %d", v.FlaggedSerials)
	}
	_, err = flag(e, aud, "B1", strings.Repeat("cd", 32), 2, e.rid())
	e.must(err)
	e.must(e.s.Run(func(l Ledger) (err error) { v, err = VerifyIdentifier(l, "B1"); return }))
	if v.FlaggedSerials != 2 {
		t.Fatalf("two serials are flagged, verification says %d", v.FlaggedSerials)
	}
}

func TestStaleOrRepeatedCountsAreRefusedWithoutChangingState(t *testing.T) {
	e := newEnv(t)
	e.seed()
	_, err := flag(e, aud, "B1", hash1, 3, e.rid())
	e.must(err)
	for _, n := range []int64{3, 2} {
		n := n
		e.rejected(ErrStaleScan, func() error { _, err := flag(e, aud, "B1", hash1, n, e.rid()); return err })
	}
}

func TestOnlyAuditorsMayFlag(t *testing.T) {
	e := newEnv(t)
	e.seed()
	for _, c := range []Caller{mfr, whl, dist, pharm} {
		c := c
		e.rejected(rules.ErrRoleNotAllowed, func() error { _, err := flag(e, c, "B1", hash1, 2, e.rid()); return err })
	}
}

func TestFlagInputValidationAndReplay(t *testing.T) {
	e := newEnv(t)
	e.seed()
	bad := func(want rules.Code, batch, hash string, n int64) {
		e.rejected(want, func() error { _, err := flag(e, aud, batch, hash, n, e.rid()); return err })
	}
	bad(rules.ErrNotFound, "NO-SUCH", hash1, 2)
	bad(rules.ErrInvalidInput, "B1", "short", 2)
	bad(rules.ErrInvalidInput, "B1", strings.Repeat("zz", 32), 2)
	bad(rules.ErrInvalidInput, "B1", hash1, 1)
	bad(rules.ErrInvalidInput, "B1", hash1, 0)
	bad(rules.ErrInvalidInput, "bad id", hash1, 2)
	e.rejected(rules.ErrInvalidInput, func() error {
		return e.s.Run(func(l Ledger) error {
			_, err := FlagDuplicateScan(l, aud, e.rid(), "B1", hash1, 2, "yesterday")
			return err
		})
	})
	_, err := flag(e, aud, "B1", hash1, 2, "same-request")
	e.must(err)
	e.rejected(rules.ErrDuplicateRequest, func() error { _, err := flag(e, aud, "B1", hash1, 5, "same-request"); return err })
}

func TestFlagLedgerFailuresCommitNothing(t *testing.T) {
	e := newEnv(t)
	e.seed()
	for n := 1; n < 100; n++ {
		before := e.s.snapshot()
		var f *failLedger
		err := e.s.Run(func(l Ledger) error {
			f = &failLedger{Ledger: l, n: n}
			_, err := FlagDuplicateScan(f, aud, "inj-"+itoa(n), "B1", hash1, int64(n)+1, ts0)
			return err
		})
		if !f.tripped {
			if err != nil {
				t.Fatalf("operation failed without an injected failure: %v", err)
			}
			return
		}
		if !errors.Is(err, errIO) {
			t.Fatalf("failure at call %d was swallowed: %v", n, err)
		}
		after := e.s.snapshot()
		if len(before) != len(after) {
			t.Fatalf("failure at call %d committed state", n)
		}
		for k, v := range before {
			if after[k] != v {
				t.Fatalf("failure at call %d changed %s", n, k)
			}
		}
	}
	t.Fatal("operation never completed")
}
