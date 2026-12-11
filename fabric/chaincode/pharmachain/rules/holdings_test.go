package rules

import (
	"math/rand"
	"testing"
)

func TestShipReceiveFull(t *testing.T) {
	m := &Holding{Available: 1000}
	w := &Holding{}
	if err := m.Ship(300, false); err != nil {
		t.Fatal(err)
	}
	st, err := Receive(m, w, 300, 300)
	if err != nil || st != TransferReceived {
		t.Fatalf("status=%v err=%v", st, err)
	}
	if m.Available != 700 || m.InTransitOut != 0 || w.Available != 300 || w.ReceivedTotal != 300 {
		t.Fatalf("unexpected state m=%+v w=%+v", *m, *w)
	}
	if err := CheckConservation(1000, *m, *w); err != nil {
		t.Fatal(err)
	}
}

func TestReceiveDiscrepancy(t *testing.T) {
	m := &Holding{Available: 1000}
	w := &Holding{}
	_ = m.Ship(300, false)
	st, err := Receive(m, w, 300, 280)
	if err != nil || st != TransferDiscrepancy {
		t.Fatalf("status=%v err=%v", st, err)
	}
	if w.Available != 280 || m.Disputed != 20 || m.InTransitOut != 0 {
		t.Fatalf("m=%+v w=%+v", *m, *w)
	}
	if err := CheckConservation(1000, *m, *w); err != nil {
		t.Fatal(err)
	}
}

func TestShipRejections(t *testing.T) {
	h := &Holding{Available: 10}
	before := *h
	for _, q := range []int64{0, -1, 11} {
		if err := h.Ship(q, false); err == nil {
			t.Errorf("Ship(%d) should fail", q)
		}
		if *h != before {
			t.Errorf("state changed after rejected Ship(%d): %+v", q, *h)
		}
	}
}

func TestReceiveGuards(t *testing.T) {
	m := &Holding{InTransitOut: 50}
	w := &Holding{}
	if _, err := Receive(m, w, 60, 60); CodeOf(err) != ErrConservation {
		t.Errorf("receiving more than in transit: got %v", err)
	}
	if _, err := Receive(m, w, 50, 51); CodeOf(err) != ErrReceivedExceedsSent {
		t.Errorf("received > shipped: got %v", err)
	}
	if *m != (Holding{InTransitOut: 50}) || *w != (Holding{}) {
		t.Errorf("state changed after rejections m=%+v w=%+v", *m, *w)
	}
}

func TestDamageAndReturn(t *testing.T) {
	p := &Holding{Available: 100}
	d := &Holding{}
	if err := p.WriteOffDamaged(10); err != nil {
		t.Fatal(err)
	}
	if err := p.Ship(40, true); err != nil { // RETURN transfer upstream
		t.Fatal(err)
	}
	if _, err := Receive(p, d, 40, 40); err != nil {
		t.Fatal(err)
	}
	if p.Damaged != 10 || p.ReturnedOutTotal != 40 || p.Available != 50 || d.Available != 40 {
		t.Fatalf("p=%+v d=%+v", *p, *d)
	}
	if err := CheckConservation(100, *p, *d); err != nil {
		t.Fatal(err)
	}
	if err := p.WriteOffDamaged(51); err == nil {
		t.Error("damage above available must fail")
	}
}

func TestConservationDetectsViolation(t *testing.T) {
	if CodeOf(CheckConservation(100, Holding{Available: 99})) != ErrConservation {
		t.Error("missing unit not detected")
	}
	if CodeOf(CheckConservation(100, Holding{Available: 101}, Holding{Available: -1})) != ErrConservation {
		t.Error("negative counter not detected")
	}
}

// Randomised property test: any sequence of valid-or-rejected operations keeps
// the conservation invariant and never produces a negative counter.
func TestConservationProperty(t *testing.T) {
	const initial = 10000
	for seed := int64(1); seed <= 25; seed++ {
		rng := rand.New(rand.NewSource(seed))
		hs := make([]*Holding, 5)
		for i := range hs {
			hs[i] = &Holding{}
		}
		hs[0].Available = initial
		type pend struct {
			from, to int
			qty      int64
		}
		var pending []pend
		for step := 0; step < 400; step++ {
			switch rng.Intn(3) {
			case 0: // ship (may be rejected)
				f, to := rng.Intn(5), rng.Intn(5)
				q := int64(rng.Intn(1500)) - 100
				if f != to && hs[f].Ship(q, rng.Intn(5) == 0) == nil {
					pending = append(pending, pend{f, to, q})
				}
			case 1: // receive a random pending transfer, maybe short
				if len(pending) == 0 {
					continue
				}
				i := rng.Intn(len(pending))
				p := pending[i]
				r := p.qty - int64(rng.Intn(int(p.qty)/4+1))
				if _, err := Receive(hs[p.from], hs[p.to], p.qty, r); err != nil {
					t.Fatalf("seed %d: unexpected receive error %v", seed, err)
				}
				pending = append(pending[:i], pending[i+1:]...)
			case 2: // damage (may be rejected)
				h := hs[rng.Intn(5)]
				_ = h.WriteOffDamaged(int64(rng.Intn(300)) - 20)
			}
			snap := make([]Holding, 5)
			for i, h := range hs {
				snap[i] = *h
			}
			if err := CheckConservation(initial, snap...); err != nil {
				t.Fatalf("seed %d step %d: %v", seed, step, err)
			}
		}
	}
}

func TestResolveInTransit(t *testing.T) {
	a := &Holding{Available: 10, InTransitOut: 40}
	if err := a.ResolveInTransit(25, false); err != nil || a.Available != 35 || a.InTransitOut != 15 {
		t.Fatalf("return to sender failed: %v %+v", err, *a)
	}
	if err := a.ResolveInTransit(15, true); err != nil || a.Damaged != 15 || a.InTransitOut != 0 {
		t.Fatalf("write-off failed: %v %+v", err, *a)
	}
	if err := CheckConservation(50, *a); err != nil {
		t.Fatal(err)
	}
	before := *a
	if CodeOf(a.ResolveInTransit(1, false)) != ErrConservation || CodeOf(a.ResolveInTransit(0, false)) != ErrInvalidQuantity || *a != before {
		t.Error("over-resolution or zero quantity must fail without changing state")
	}
}
