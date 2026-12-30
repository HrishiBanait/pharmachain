package contract

import (
    "encoding/json"
    "fmt"
    "os"
    "testing"

    "github.com/pharmachain/chaincode/rules"
)

type vecStep struct {
    Op        string `json:"op"`
    By        string `json:"by"`
    Product   string `json:"product"`
    Batch     string `json:"batch"`
    To        string `json:"to"`
    ID        string `json:"id"`
    Req       string `json:"req"`
    Status    string `json:"status"`
    Reason    string `json:"reason"`
    Org       string `json:"org"`
    Expect    string `json:"expect"`
    Mfg       string `json:"mfg"`
    Exp       string `json:"exp"`
    Qty       int64  `json:"qty"`
    Days      int    `json:"days"`
    Available *int64 `json:"available"`
    InTransit *int64 `json:"in_transit"`
    Disputed  *int64 `json:"disputed"`
    Damaged   *int64 `json:"damaged"`
}

type vectors struct {
    Start     string    `json:"start"`
    Preamble  []vecStep `json:"preamble"`
    Scenarios []struct {
        Name  string    `json:"name"`
        Steps []vecStep `json:"steps"`
    } `json:"scenarios"`
}

func loadVectors(t *testing.T) vectors {
    t.Helper()
    b, err := os.ReadFile("../../../../benchmarks/conformance/vectors.json")
    if err != nil {
        t.Fatal(err)
    }
    var v vectors
    if err := json.Unmarshal(b, &v); err != nil {
        t.Fatal(err)
    }
    return v
}

func vecCaller(t *testing.T, name string) Caller {
    t.Helper()
    switch name {
    case "MfrOrg":
        return mfr
    case "Mfr2Org":
        return mfr2
    case "WhlOrg":
        return whl
    case "DistOrg":
        return dist
    case "PharmOrg":
        return pharm
    case "AudOrg":
        return aud
    }
    t.Fatalf("unknown caller %q in the vectors", name)
    return Caller{}
}

func runVecStep(t *testing.T, e *env, s vecStep, n *int) {
    t.Helper()
    rid := func() string {
        if s.Req != "" {
            return s.Req
        }
        *n++
        return fmt.Sprintf("vec-%d", *n)
    }
    var fn func() error
    switch s.Op {
    case "advance_days":
        e.s.now = e.s.now.AddDate(0, 0, s.Days)
        return
    case "check":
        h := e.holding(s.Batch, s.Org)
        for name, pair := range map[string][2]any{"available": {s.Available, h.Available}, "in_transit": {s.InTransit, h.InTransitOut},
            "disputed": {s.Disputed, h.Disputed}, "damaged": {s.Damaged, h.Damaged}} {
            if want := pair[0].(*int64); want != nil && *want != pair[1].(int64) {
                t.Fatalf("check %s of %s/%s: want %d, got %d", name, s.Org, s.Batch, *want, pair[1])
            }
        }
        return
    case "register_product":
        c := vecCaller(t, s.By)
        fn = func() error {
            return e.s.Run(func(l Ledger) error {
                _, err := RegisterProduct(l, c, rid(), ProductInput{ProductID: s.Product, Name: "Paracetamol", Strength: "500mg", DosageForm: "tablet"})
                return err
            })
        }
    case "register_batch":
        c := vecCaller(t, s.By)
        fn = func() error {
            return e.s.Run(func(l Ledger) error {
                _, err := RegisterBatch(l, c, rid(), BatchInput{BatchID: s.Batch, ProductID: s.Product, MfgDate: s.Mfg, ExpiryDate: s.Exp, InitialQty: s.Qty})
                return err
            })
        }
    case "transfer":
        c := vecCaller(t, s.By)
        fn = func() error {
            return e.s.Run(func(l Ledger) error {
                _, err := TransferCustody(l, c, rid(), TransferInput{TransferID: s.ID, BatchID: s.Batch, ToOrg: s.To, Qty: s.Qty})
                return err
            })
        }
    case "receive":
        c := vecCaller(t, s.By)
        fn = func() error {
            return e.s.Run(func(l Ledger) error { _, err := ReceiveShipment(l, c, rid(), s.Batch, s.ID, s.Qty); return err })
        }
    case "set_status":
        c := vecCaller(t, s.By)
        fn = func() error {
            return e.s.Run(func(l Ledger) error {
                _, err := UpdateStatus(l, c, rid(), s.Batch, rules.BatchStatus(s.Status), s.Reason)
                return err
            })
        }
    case "damaged":
        c := vecCaller(t, s.By)
        fn = func() error {
            return e.s.Run(func(l Ledger) error { _, err := ReportDamaged(l, c, rid(), s.Batch, s.Qty); return err })
        }
    default:
        t.Fatalf("unknown op %q in the vectors", s.Op)
    }
    if s.Expect != "" {
        e.rejected(rules.Code(s.Expect), fn) // also asserts the ledger state is unchanged
        return
    }
    e.must(fn())
}

func TestConformanceVectors(t *testing.T) {
    v := loadVectors(t)
    if len(v.Scenarios) < 9 {
        t.Fatalf("expected at least 9 scenarios, found %d", len(v.Scenarios))
    }
    for _, sc := range v.Scenarios {
        sc := sc
        t.Run(sc.Name, func(t *testing.T) {
            e := newEnv(t)
            if got := e.s.now.Format("2006-01-02"); got != v.Start {
                t.Fatalf("the test environment starts on %s but the vectors assume %s", got, v.Start)
            }
            n := 0
            for _, s := range v.Preamble {
                runVecStep(t, e, s, &n)
            }
            for i, s := range sc.Steps {
                runVecStep(t, e, s, &n)
                e.s.checkInvariants(t)
                if t.Failed() {
                    t.Fatalf("step %d (%s) failed", i+1, s.Op)
                }
            }
        })
    }
}
