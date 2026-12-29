// Command fakebridge serves the REAL bridge HTTP layer over a scripted in-memory ledger. It exists so the Python
// backend can be tested against real HTTP (JSON shapes, headers, status codes, retries) without a Fabric network.
// Behaviour is selected by the request: see scripted.Submit / scripted.Evaluate.
package main

import (
    "context"
    "encoding/json"
    "errors"
    "flag"
    "fmt"
    "log"
    "net"
    "net/http"
    "strconv"
    "strings"
    "sync"

    "github.com/pharmachain/bridge/api"
)

type scripted struct {
    mu       sync.Mutex
    attempts map[string]int
    used     map[string]bool
}

func atoi(s string) int { n, _ := strconv.Atoi(s); return n }

func msp(org string) string { return strings.ToUpper(org[:1]) + org[1:] + "MSP" }

func rejected(code, msg string) error {
    return &api.LedgerError{Kind: api.KindRejected, Code: code, Message: msg}
}

func (s *scripted) Evaluate(_ context.Context, id api.Identity, fn string, args []string) ([]byte, error) {
    if args[0] == "NOPE" {
        return nil, rejected("ERR_NOT_FOUND", "batch NOPE is not registered")
    }
    if fn == "GetHistory" {
        return json.Marshal(map[string]any{"batchHistory": []any{}, "transfers": []any{}, "askedBy": msp(id.Org)})
    }
    return json.Marshal(map[string]any{
        "registered": true,
        "product":    map[string]any{"productId": "P1", "medicineName": "Paracetamol", "strength": "500mg", "dosageForm": "tablet", "manufacturerOrg": "ManufacturerMSP"},
        "batch": map[string]any{"batchId": args[0], "productId": "P1", "manufacturerOrg": "ManufacturerMSP", "mfgDate": "2026-11-01",
            "expiryDate": "2028-12-31", "initialQty": 1000, "status": "ACTIVE", "registrationTxId": "tx1"},
        "expiredAtTxTime": false,
        "custody": []any{map[string]any{"batchId": args[0], "org": "ManufacturerMSP", "availableQty": 700, "inTransitOutQty": 300,
            "damagedQty": 0, "disputedQty": 0, "receivedTotal": 0, "returnedOutTotal": 0}},
        "pendingTransfers": 1, "flaggedTransfers": []string{"T1"},
    })
}

func (s *scripted) Submit(_ context.Context, id api.Identity, fn string, args []string) ([]byte, error) {
    if fn != "TransferCustody" {
        return []byte(`{"ok":true}`), nil
    }
    reqID, qty := args[0], args[4]
    if id.Org != "manufacturer" { // only the manufacturer holds stock in this scripted ledger
        return nil, rejected("ERR_INSUFFICIENT_QUANTITY", "requested "+qty+", available 0")
    }
    s.mu.Lock()
    defer s.mu.Unlock()
    s.attempts[reqID]++
    switch {
    case strings.HasPrefix(reqID, "infra-"):
        return nil, errors.New("dial tcp 10.1.2.3:7051: connect: connection refused")
    case strings.HasPrefix(reqID, "conflictN-"):
        return nil, &api.LedgerError{Kind: api.KindConflict, Code: api.CodeConflict}
    case strings.HasPrefix(reqID, "conflict2-") && s.attempts[reqID] <= 2:
        return nil, &api.LedgerError{Kind: api.KindConflict, Code: api.CodeConflict}
    case atoi(qty) > 700: // the scripted custody (see Evaluate) shows 700 units available
        return nil, rejected("ERR_INSUFFICIENT_QUANTITY", "requested "+qty+", available 700")
    case s.used[reqID]:
        return nil, rejected("ERR_DUPLICATE_REQUEST", "request "+reqID+" was already processed")
    }
    s.used[reqID] = true
    return json.Marshal(map[string]any{
        "transferId": args[1], "batchId": args[2], "fromOrg": msp(id.Org), "toOrg": args[3], "type": args[5], "status": "PENDING",
        "requestId": reqID, "riskAssessmentId": args[7], "riskHash": args[8], "modelVersion": args[9], "riskBand": args[10],
        "flagged": args[10] == "HIGH", "attempts": s.attempts[reqID],
    })
}

func main() {
    addr := flag.String("addr", "127.0.0.1:0", "listen address")
    token := flag.String("token", "test-token", "bearer token")
    flag.Parse()
    h, err := api.NewHandler(&scripted{attempts: map[string]int{}, used: map[string]bool{}}, api.Config{
        Token: *token, Orgs: []string{"manufacturer", "wholesaler", "distributor", "pharmacy", "auditor"}, MaxRetries: 3,
    })
    if err != nil {
        log.Fatal(err)
    }
    ln, err := net.Listen("tcp", *addr)
    if err != nil {
        log.Fatal(err)
    }
    fmt.Println("listening", ln.Addr().String())
    log.Fatal(http.Serve(ln, h))
}
