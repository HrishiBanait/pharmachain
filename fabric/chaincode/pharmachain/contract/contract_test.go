package contract

import (
	"math/rand"
	"strings"
	"testing"

	"github.com/pharmachain/chaincode/rules"
)

const hash64 = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

func TestParticipantManagement(t *testing.T) {
	e := newEnv(t)
	e.rejected(rules.ErrRoleNotAllowed, func() error { return e.status(mfr, "X", rules.RoleWholesaler, rules.CredActive) })
	e.rejected(rules.ErrInvalidInput, func() error { return e.status(aud, "X", rules.Role("hacker"), rules.CredActive) })
	e.rejected(rules.ErrInvalidInput, func() error { return e.status(aud, "X", rules.RoleWholesaler, rules.CredStatus("DELETED")) })
	e.rejected(rules.ErrInvalidInput, func() error { return e.status(aud, "bad org!", rules.RoleWholesaler, rules.CredActive) })
}

func TestCertificateRoleMustMatchRegisteredRole(t *testing.T) {
	e := newEnv(t)
	liar := Caller{"WhlOrg", rules.RoleManufacturer} // wholesaler org presenting a manufacturer certificate
	e.rejected(rules.ErrRoleNotAllowed, func() error { return e.product(liar, "P9") })
	e.rejected(rules.ErrRoleNotAllowed, func() error {
		return e.status(Caller{"WhlOrg", rules.RoleAuditor}, "X", rules.RoleWholesaler, rules.CredActive)
	})
}

func TestAuditorPowersAndBootstrap(t *testing.T) {
	e := newEnv(t)
	second := Caller{"Aud2Org", rules.RoleAuditor}
	e.rejected(rules.ErrNotParticipant, func() error { return e.status(second, "X", rules.RoleWholesaler, rules.CredActive) }) // not registered, registry not empty
	e.must(e.status(aud, "Aud2Org", rules.RoleAuditor, rules.CredActive))
	e.must(e.status(second, "X", rules.RoleWholesaler, rules.CredActive)) // now registered
	e.must(e.status(aud, "Aud2Org", rules.RoleAuditor, rules.CredRevoked))
	e.rejected(rules.ErrCallerNotActive, func() error { return e.status(second, "Y", rules.RoleWholesaler, rules.CredActive) }) // revoked auditor loses power
}

func TestRegisterProductAndBatch(t *testing.T) {
	e := newEnv(t)
	e.seed()
	h := e.holding("B1", "MfrOrg")
	if h.Available != 1000 {
		t.Fatalf("manufacturer should hold the full batch, got %+v", h)
	}
	var v *Verification
	e.must(e.s.Run(func(l Ledger) (err error) { v, err = VerifyIdentifier(l, "B1"); return }))
	if !v.Registered || v.Batch.Status != rules.StatusActive || v.Batch.RegistrationTxID == "" || v.Product.ManufacturerOrg != "MfrOrg" {
		t.Fatalf("unexpected verification: %+v", v)
	}
	e.s.checkInvariants(t)
}

func TestRegistrationRejections(t *testing.T) {
	e := newEnv(t)
	e.seed()
	prod := func(c Caller, id string) func() error { return func() error { return e.product(c, id) } }
	e.rejected(rules.ErrRoleNotAllowed, prod(whl, "P9"))
	e.rejected(rules.ErrRoleNotAllowed, prod(aud, "P9"))
	e.rejected(rules.ErrNotParticipant, prod(Caller{"Ghost", rules.RoleManufacturer}, "P9"))
	e.rejected(rules.ErrAlreadyExists, prod(mfr, "P1"))
	e.rejected(rules.ErrInvalidInput, prod(mfr, "bad id"))

	b := func(c Caller, id, p string, q int64) func() error {
		return func() error { return e.batch(c, id, p, q) }
	}
	e.rejected(rules.ErrRoleNotAllowed, b(pharm, "B2", "P1", 10))
	e.rejected(rules.ErrNotFound, b(mfr, "B2", "NOPE", 10))
	e.rejected(rules.ErrNotOwner, b(mfr2, "B2", "P1", 10))
	e.rejected(rules.ErrAlreadyExists, b(mfr, "B1", "P1", 10))
	e.rejected(rules.ErrInvalidQuantity, b(mfr, "B2", "P1", 0))
	e.rejected(rules.ErrInvalidQuantity, b(mfr, "B2", "P1", -5))
	for _, c := range []struct {
		name, mfg, exp string
		want           rules.Code
	}{
		{"expiry before mfg", "2026-11-01", "2026-10-01", rules.ErrInvalidDates},
		{"mfg in future", "2027-01-01", "2028-01-01", rules.ErrInvalidDates},
		{"already expired", "2024-01-01", "2025-01-01", rules.ErrBatchExpired},
		{"bad format", "01/11/2026", "2027-12-31", rules.ErrInvalidDates},
	} {
		e.rejected(c.want, func() error {
			return e.s.Run(func(l Ledger) error {
				_, err := RegisterBatch(l, mfr, e.rid(), BatchInput{BatchID: "B2", ProductID: "P1", MfgDate: c.mfg, ExpiryDate: c.exp, InitialQty: 10})
				return err
			})
		})
	}
	e.rejected(rules.ErrInvalidInput, func() error {
		return e.s.Run(func(l Ledger) error {
			_, err := RegisterBatch(l, mfr, e.rid(), BatchInput{BatchID: "B2", ProductID: "P1", MfgDate: "2026-11-01", ExpiryDate: "2027-12-31", InitialQty: 5, DocHash: "xyz"})
			return err
		})
	})
	e.must(e.status(aud, "MfrOrg", rules.RoleManufacturer, rules.CredSuspended))
	e.rejected(rules.ErrCallerNotActive, prod(mfr, "P7"))
}

func TestReplayedRequestChangesNothing(t *testing.T) {
	e := newEnv(t)
	e.seed()
	run := func() error {
		return e.s.Run(func(l Ledger) error {
			_, err := TransferCustody(l, mfr, "fixed-request-1", TransferInput{TransferID: "T1", BatchID: "B1", ToOrg: "WhlOrg", Qty: 100})
			return err
		})
	}
	e.must(run())
	e.rejected(rules.ErrDuplicateRequest, run)
	if h := e.holding("B1", "MfrOrg"); h.Available != 900 || h.InTransitOut != 100 {
		t.Fatalf("replay changed state: %+v", h)
	}
	e.s.checkInvariants(t)
}

func TestTwoPhaseTransferFlow(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.must(e.transfer(mfr, "T1", "B1", "WhlOrg", 300))
	if h := e.holding("B1", "MfrOrg"); h.Available != 700 || h.InTransitOut != 300 {
		t.Fatalf("after ship: %+v", h)
	}
	if h := e.holding("B1", "WhlOrg"); h.Available != 0 {
		t.Fatalf("recipient must not hold stock before receipt: %+v", h)
	}
	e.s.checkInvariants(t)
	e.must(e.receive(whl, "B1", "T1", 300))
	if h := e.holding("B1", "WhlOrg"); h.Available != 300 || h.ReceivedTotal != 300 {
		t.Fatalf("after receipt: %+v", h)
	}
	e.must(e.transfer(whl, "T2", "B1", "DistOrg", 120))
	e.must(e.receive(dist, "B1", "T2", 120))
	e.must(e.transfer(dist, "T3", "B1", "PharmOrg", 20))
	e.must(e.receive(pharm, "B1", "T3", 20))
	e.rejected(rules.ErrInvalidRoute, func() error { return e.transfer(pharm, "T4", "B1", "DistOrg", 5) }) // FORWARD upstream is not allowed
	e.must(e.s.Run(func(l Ledger) error {                                                                  // RETURN upstream
		_, err := TransferCustody(l, pharm, e.rid(), TransferInput{TransferID: "T4", BatchID: "B1", ToOrg: "DistOrg", Qty: 5, Type: rules.TransferReturn})
		return err
	}))
	e.must(e.receive(dist, "B1", "T4", 5))
	if h := e.holding("B1", "PharmOrg"); h.Available != 15 || h.ReturnedOutTotal != 5 {
		t.Fatalf("pharmacy after return: %+v", h)
	}
	e.s.checkInvariants(t)
}

func TestTransferRejections(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.must(e.transfer(mfr, "T0", "B1", "WhlOrg", 100))
	e.must(e.receive(whl, "B1", "T0", 100))
	e.must(e.status(aud, "RevokedDist", rules.RoleDistributor, rules.CredRevoked))
	tr := func(c Caller, id, batch, to string, q int64) func() error {
		return func() error { return e.transfer(c, id, batch, to, q) }
	}
	e.rejected(rules.ErrInsufficientQty, tr(dist, "X1", "B1", "PharmOrg", 10)) // wrong owner: distributor holds nothing
	e.rejected(rules.ErrInsufficientQty, tr(mfr2, "X2", "B1", "WhlOrg", 10))   // another manufacturer holds nothing
	e.rejected(rules.ErrInsufficientQty, tr(mfr, "X3", "B1", "WhlOrg", 901))   // exceeds available (900)
	e.rejected(rules.ErrInvalidQuantity, tr(mfr, "X4", "B1", "WhlOrg", 0))
	e.rejected(rules.ErrInvalidQuantity, tr(mfr, "X5", "B1", "WhlOrg", -3))
	e.rejected(rules.ErrInvalidRoute, tr(mfr, "X6", "B1", "PharmOrg", 10)) // skipping tiers
	e.rejected(rules.ErrInvalidRoute, tr(whl, "X7", "B1", "MfrOrg", 10))   // backwards FORWARD
	e.rejected(rules.ErrRoleNotAllowed, tr(aud, "X8", "B1", "WhlOrg", 10))
	e.rejected(rules.ErrNotParticipant, tr(mfr, "X9", "B1", "Nobody", 10))
	e.rejected(rules.ErrRecipientNotActive, tr(whl, "X10", "B1", "RevokedDist", 10))
	e.rejected(rules.ErrNotFound, tr(mfr, "X11", "NOBATCH", "WhlOrg", 10))
	e.rejected(rules.ErrAlreadyExists, tr(mfr, "T0", "B1", "WhlOrg", 10)) // duplicate transfer id, new request id
	e.rejected(rules.ErrInvalidInput, tr(mfr, "bad id", "B1", "WhlOrg", 10))
	e.rejected(rules.ErrInvalidRisk, func() error {
		return e.s.Run(func(l Ledger) error {
			_, err := TransferCustody(l, mfr, e.rid(), TransferInput{TransferID: "X12", BatchID: "B1", ToOrg: "WhlOrg", Qty: 5, RiskBand: "EXTREME"})
			return err
		})
	})
	e.rejected(rules.ErrInvalidRisk, func() error {
		return e.s.Run(func(l Ledger) error {
			_, err := TransferCustody(l, mfr, e.rid(), TransferInput{TransferID: "X13", BatchID: "B1", ToOrg: "WhlOrg", Qty: 5, RiskHash: "short"})
			return err
		})
	})
	e.s.checkInvariants(t)
}

func TestSuspendedOrRevokedSenderIsBlockedButHistoryRemains(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.must(e.transfer(mfr, "T1", "B1", "WhlOrg", 100))
	e.must(e.receive(whl, "B1", "T1", 100))
	e.must(e.status(aud, "WhlOrg", rules.RoleWholesaler, rules.CredRevoked))
	e.rejected(rules.ErrCallerNotActive, func() error { return e.transfer(whl, "T2", "B1", "DistOrg", 10) })
	e.rejected(rules.ErrRecipientNotActive, func() error { return e.transfer(mfr, "T3", "B1", "WhlOrg", 10) })
	var h *HistoryView
	e.must(e.s.Run(func(l Ledger) (err error) { h, err = GetHistory(l, aud, "B1"); return }))
	if len(h.Transfers) != 1 || h.Transfers[0].TransferID != "T1" {
		t.Fatalf("history must survive revocation: %+v", h.Transfers)
	}
}

func TestMLRiskIsAdvisoryOnly(t *testing.T) {
	e := newEnv(t)
	e.seed()
	send := func(id, band string, q int64) *Transfer {
		var out *Transfer
		e.must(e.s.Run(func(l Ledger) (err error) {
			out, err = TransferCustody(l, mfr, e.rid(), TransferInput{TransferID: id, BatchID: "B1", ToOrg: "WhlOrg", Qty: q,
				RiskAssessmentID: "A-" + id, RiskHash: hash64, ModelVersion: "pc-risk-0.1.0", RiskBand: band})
			return
		}))
		return out
	}
	hi, lo := send("T1", "HIGH", 100), send("T2", "LOW", 100)
	if !hi.Flagged || lo.Flagged || hi.ModelVersion != "pc-risk-0.1.0" || hi.RiskHash != hash64 {
		t.Fatalf("risk fields not stored/flagged correctly: %+v %+v", hi, lo)
	}
	// A HIGH score never blocks an otherwise valid transfer, and never rescues an invalid one.
	e.rejected(rules.ErrInsufficientQty, func() error {
		return e.s.Run(func(l Ledger) error {
			_, err := TransferCustody(l, mfr, e.rid(), TransferInput{TransferID: "T3", BatchID: "B1", ToOrg: "WhlOrg", Qty: 5000, RiskBand: "LOW"})
			return err
		})
	})
	var v *Verification
	e.must(e.s.Run(func(l Ledger) (err error) { v, err = VerifyIdentifier(l, "B1"); return }))
	if len(v.FlaggedTransfers) != 1 || v.FlaggedTransfers[0] != "T1" || v.PendingTransfers != 2 {
		t.Fatalf("verification should list flagged transfers only: %+v", v)
	}
}

func TestReceiveShipmentRules(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.must(e.transfer(mfr, "T1", "B1", "WhlOrg", 200))
	rc := func(c Caller, id string, q int64) func() error {
		return func() error { return e.receive(c, "B1", id, q) }
	}
	e.rejected(rules.ErrNotRecipient, rc(dist, "T1", 200))
	e.rejected(rules.ErrNotRecipient, rc(mfr, "T1", 200)) // the sender cannot confirm its own shipment
	e.rejected(rules.ErrReceivedExceedsSent, rc(whl, "T1", 201))
	e.rejected(rules.ErrReceivedExceedsSent, rc(whl, "T1", -1))
	e.rejected(rules.ErrNotFound, rc(whl, "NOPE", 1))
	e.must(e.receive(whl, "B1", "T1", 180))                     // short delivery
	e.rejected(rules.ErrTransferNotPending, rc(whl, "T1", 180)) // duplicate receipt
	if h := e.holding("B1", "WhlOrg"); h.Available != 180 {
		t.Fatalf("recipient credited %d, want 180", h.Available)
	}
	if h := e.holding("B1", "MfrOrg"); h.Disputed != 20 || h.InTransitOut != 0 || h.Available != 800 {
		t.Fatalf("shortfall must be recorded against the sender: %+v", h)
	}
	var tr *Transfer
	e.must(e.s.Run(func(l Ledger) (err error) { tr, err = getJSONTransfer(l, "B1", "T1"); return }))
	if tr.Status != rules.TransferDiscrepancy || tr.ReceivedQty != 180 {
		t.Fatalf("transfer should be DISCREPANCY: %+v", tr)
	}
	e.s.checkInvariants(t)
}

func getJSONTransfer(l Ledger, batch, id string) (*Transfer, error) {
	return getJSON[Transfer](l, key("XFER", batch, id))
}

func TestLifecycleAndRestrictions(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.must(e.transfer(mfr, "T1", "B1", "WhlOrg", 100))
	e.rejected(rules.ErrNotOwner, func() error { return e.setStatus(mfr2, "B1", rules.StatusQuarantined, "") })
	e.rejected(rules.ErrRoleNotAllowed, func() error { return e.setStatus(whl, "B1", rules.StatusQuarantined, "") })
	e.must(e.setStatus(mfr, "B1", rules.StatusQuarantined, "lab check"))
	e.rejected(rules.ErrBatchNotActive, func() error { return e.transfer(mfr, "T2", "B1", "WhlOrg", 10) })
	e.rejected(rules.ErrBatchNotActive, func() error { return e.receive(whl, "B1", "T1", 100) }) // quarantine blocks receipts too
	e.rejected(rules.ErrRoleNotAllowed, func() error { return e.setStatus(mfr, "B1", rules.StatusActive, "release") })
	e.rejected(rules.ErrReasonRequired, func() error { return e.setStatus(aud, "B1", rules.StatusActive, "") })
	e.must(e.setStatus(aud, "B1", rules.StatusActive, "lab passed"))
	e.must(e.receive(whl, "B1", "T1", 100))
	e.must(e.setStatus(aud, "B1", rules.StatusRecalled, "contamination"))
	e.rejected(rules.ErrInvalidTransition, func() error { return e.setStatus(aud, "B1", rules.StatusActive, "undo") })
	e.rejected(rules.ErrBatchNotActive, func() error { return e.transfer(whl, "T3", "B1", "DistOrg", 10) })
	e.rejected(rules.ErrNotFound, func() error { return e.setStatus(aud, "NOPE", rules.StatusRecalled, "x") })
	e.s.checkInvariants(t)
}

func TestExpiryBlocksTransfersAndAllowsExpiredStatus(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.rejected(rules.ErrNotYetExpired, func() error { return e.setStatus(pharm, "B1", rules.StatusExpired, "") })
	e.s.now = day(2028, 1, 1) // batch expires 2027-12-31
	e.rejected(rules.ErrBatchExpired, func() error { return e.transfer(mfr, "T1", "B1", "WhlOrg", 10) })
	e.must(e.setStatus(pharm, "B1", rules.StatusExpired, ""))
	e.rejected(rules.ErrInvalidTransition, func() error { return e.setStatus(aud, "B1", rules.StatusActive, "x") })
	var v *Verification
	e.must(e.s.Run(func(l Ledger) (err error) { v, err = VerifyIdentifier(l, "B1"); return }))
	if !v.Expired || v.Batch.Status != rules.StatusExpired {
		t.Fatalf("verification should show expiry: %+v", v)
	}
}

func TestResolveStrandedInTransit(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.must(e.transfer(mfr, "T1", "B1", "WhlOrg", 300))
	e.must(e.transfer(mfr, "T2", "B1", "WhlOrg", 100))
	res := func(c Caller, id, how string) func() error {
		return func() error {
			return e.s.Run(func(l Ledger) error { _, err := ResolveInTransit(l, c, e.rid(), "B1", id, how); return err })
		}
	}
	e.rejected(rules.ErrNotResolvable, res(aud, "T1", "RETURN_TO_SENDER")) // batch still active: recipient can receive
	e.must(e.setStatus(mfr, "B1", rules.StatusRecalled, "recall"))
	e.rejected(rules.ErrRoleNotAllowed, res(mfr, "T1", "RETURN_TO_SENDER")) // only an auditor
	e.rejected(rules.ErrInvalidInput, res(aud, "T1", "KEEP"))
	e.must(res(aud, "T1", "RETURN_TO_SENDER")())
	e.must(res(aud, "T2", "WRITE_OFF")())
	e.rejected(rules.ErrTransferNotPending, res(aud, "T1", "WRITE_OFF"))
	if h := e.holding("B1", "MfrOrg"); h.Available != 900 || h.Damaged != 100 || h.InTransitOut != 0 {
		t.Fatalf("after resolution: %+v", h)
	}
	e.s.checkInvariants(t)
}

func TestReportDamaged(t *testing.T) {
	e := newEnv(t)
	e.seed()
	dm := func(c Caller, q int64) func() error {
		return func() error {
			return e.s.Run(func(l Ledger) error { _, err := ReportDamaged(l, c, e.rid(), "B1", q); return err })
		}
	}
	e.must(dm(mfr, 50)())
	e.rejected(rules.ErrInsufficientQty, dm(mfr, 951))
	e.rejected(rules.ErrInvalidQuantity, dm(mfr, 0))
	e.rejected(rules.ErrInsufficientQty, dm(whl, 1)) // holds nothing
	e.rejected(rules.ErrRoleNotAllowed, dm(aud, 1))
	if h := e.holding("B1", "MfrOrg"); h.Available != 950 || h.Damaged != 50 {
		t.Fatalf("after damage: %+v", h)
	}
	e.s.checkInvariants(t)
}

func TestVerifyAndHistoryAuthorization(t *testing.T) {
	e := newEnv(t)
	e.seed()
	e.rejected(rules.ErrNotFound, func() error {
		return e.s.Run(func(l Ledger) error { _, err := VerifyIdentifier(l, "UNKNOWN"); return err })
	})
	e.must(e.transfer(mfr, "T1", "B1", "WhlOrg", 100))
	e.must(e.receive(whl, "B1", "T1", 100))
	e.must(e.setStatus(mfr, "B1", rules.StatusQuarantined, "check"))
	hist := func(c Caller) (*HistoryView, error) {
		var h *HistoryView
		err := e.s.Run(func(l Ledger) (err error) { h, err = GetHistory(l, c, "B1"); return })
		return h, err
	}
	for _, c := range []Caller{aud, mfr, whl} {
		h, err := hist(c)
		e.must(err)
		if len(h.BatchHistory) != 2 || len(h.Transfers) != 1 { // registration + status change
			t.Fatalf("%s: want 2 history entries and 1 transfer, got %d and %d", c.Org, len(h.BatchHistory), len(h.Transfers))
		}
	}
	_, err := hist(pharm) // never held this batch
	e.expect(err, rules.ErrRoleNotAllowed)
	_, err = hist(mfr2) // other manufacturer
	e.expect(err, rules.ErrRoleNotAllowed)
}

// Randomised sequences of valid and invalid operations by random callers. After every operation:
// invariants hold; rejected operations leave state untouched; replayed request ids never re-apply.
func TestRandomOperationsKeepInvariants(t *testing.T) {
	callers := []Caller{mfr, mfr2, whl, dist, pharm, aud}
	orgs := []string{"MfrOrg", "Mfr2Org", "WhlOrg", "DistOrg", "PharmOrg", "AudOrg", "Nobody"}
	for seed := int64(1); seed <= 12; seed++ {
		rng := rand.New(rand.NewSource(seed))
		e := newEnv(t)
		e.must(e.product(mfr, "P1"))
		e.must(e.product(mfr2, "P2"))
		for i := 0; i < 400; i++ {
			c := callers[rng.Intn(len(callers))]
			rid := "r" + itoa(int(seed)) + "-" + itoa(i)
			batch := "B" + itoa(rng.Intn(4))
			var fn func(l Ledger) error
			switch rng.Intn(7) {
			case 0:
				prod, qty := []string{"P1", "P2", "P3"}[rng.Intn(3)], int64(rng.Intn(2000)-100)
				fn = func(l Ledger) error {
					_, err := RegisterBatch(l, c, rid, BatchInput{BatchID: batch, ProductID: prod, MfgDate: "2026-11-01", ExpiryDate: "2027-12-31", InitialQty: qty})
					return err
				}
			case 1, 2, 3:
				to, q := orgs[rng.Intn(len(orgs))], int64(rng.Intn(700)-50)
				typ := []rules.TransferType{rules.TransferForward, rules.TransferForward, rules.TransferReturn}[rng.Intn(3)]
				tid, band := "T"+itoa(rng.Intn(60)), []string{"", "LOW", "HIGH"}[rng.Intn(3)]
				fn = func(l Ledger) error {
					_, err := TransferCustody(l, c, rid, TransferInput{TransferID: tid, BatchID: batch, ToOrg: to, Qty: q, Type: typ, RiskBand: band})
					return err
				}
			case 4:
				tid, q := "T"+itoa(rng.Intn(60)), int64(rng.Intn(700)-10)
				fn = func(l Ledger) error { _, err := ReceiveShipment(l, c, rid, batch, tid, q); return err }
			case 5:
				st := []rules.BatchStatus{rules.StatusQuarantined, rules.StatusActive, rules.StatusRecalled, rules.StatusExpired}[rng.Intn(4)]
				if rng.Intn(6) != 0 { // keep most batches alive so transfers keep happening
					st = rules.StatusQuarantined
					if rng.Intn(2) == 0 {
						st = rules.StatusActive
					}
				}
				fn = func(l Ledger) error { _, err := UpdateStatus(l, c, rid, batch, st, "why"); return err }
			default:
				q, damage, tid := int64(rng.Intn(100)-5), rng.Intn(2) == 0, "T"+itoa(rng.Intn(60))
				if damage {
					fn = func(l Ledger) error { _, err := ReportDamaged(l, c, rid, batch, q); return err }
				} else {
					fn = func(l Ledger) error {
						_, err := ResolveInTransit(l, c, rid, batch, tid, "RETURN_TO_SENDER")
						return err
					}
				}
			}
			before := e.s.snapshot()
			err := e.s.Run(fn)
			if err != nil {
				after := e.s.snapshot()
				if len(after) != len(before) {
					t.Fatalf("seed %d op %d: rejected op changed state: %v", seed, i, err)
				}
				for k, v := range before {
					if after[k] != v {
						t.Fatalf("seed %d op %d: rejected op changed %s: %v", seed, i, k, err)
					}
				}
			} else {
				snap := e.s.snapshot()
				if rules.CodeOf(e.s.Run(fn)) != rules.ErrDuplicateRequest {
					t.Fatalf("seed %d op %d: replay of request %s was not rejected", seed, i, rid)
				}
				for k, v := range snap {
					if e.s.snapshot()[k] != v {
						t.Fatalf("seed %d op %d: replay changed %s", seed, i, k)
					}
				}
			}
			e.s.checkInvariants(t)
		}
	}
}

func TestRequestIDFormat(t *testing.T) {
	e := newEnv(t)
	for _, bad := range []string{"", strings.Repeat("a", 129), "has space", "slash/x"} {
		bad := bad
		e.rejected(rules.ErrInvalidInput, func() error {
			return e.s.Run(func(l Ledger) error {
				_, err := RegisterProduct(l, mfr, bad, ProductInput{ProductID: "P1", Name: "n", Strength: "s", DosageForm: "d"})
				return err
			})
		})
	}
}
