package api

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

type call struct {
	kind string // submit or evaluate
	id   Identity
	fn   string
	args []string
}

type fakeLedger struct {
	mu     sync.Mutex
	calls  []call
	submit func(n int) ([]byte, error) // n = 1-based attempt count of Submit
	eval   func() ([]byte, error)
	nsub   int
}

func (f *fakeLedger) Submit(_ context.Context, id Identity, fn string, args []string) ([]byte, error) {
	f.mu.Lock()
	f.nsub++
	n := f.nsub
	f.calls = append(f.calls, call{"submit", id, fn, args})
	f.mu.Unlock()
	if f.submit == nil {
		return []byte(`{"ok":true}`), nil
	}
	return f.submit(n)
}

func (f *fakeLedger) Evaluate(_ context.Context, id Identity, fn string, args []string) ([]byte, error) {
	f.mu.Lock()
	f.calls = append(f.calls, call{"evaluate", id, fn, args})
	f.mu.Unlock()
	if f.eval == nil {
		return []byte(`{"registered":true}`), nil
	}
	return f.eval()
}

var orgs = []string{"manufacturer", "wholesaler", "distributor", "pharmacy", "auditor"}

func newServer(t *testing.T, l Ledger, mod ...func(*Config)) http.Handler {
	t.Helper()
	cfg := Config{Token: "s3cret", Orgs: orgs, RetryBackoff: time.Millisecond, MaxRetries: 3, Logf: func(string, ...any) {}}
	for _, m := range mod {
		m(&cfg)
	}
	h, err := NewHandler(l, cfg)
	if err != nil {
		t.Fatal(err)
	}
	return h
}

func do(h http.Handler, method, path, body string, hdr map[string]string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(method, path, strings.NewReader(body))
	req.Header.Set("Authorization", "Bearer s3cret")
	req.Header.Set("X-Fabric-Org", "manufacturer")
	for k, v := range hdr {
		if v == "" {
			req.Header.Del(k)
		} else {
			req.Header.Set(k, v)
		}
	}
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

const transferJSON = `{"requestId":"r1","transferId":"T1","batchId":"B1","toOrg":"WholesalerMSP","qty":300,"type":"FORWARD","shipmentRef":"S-1","riskAssessmentId":"A-1","riskHash":"abc","modelVersion":"pc-risk-0.1.0","riskBand":"HIGH"}`

func code(t *testing.T, rec *httptest.ResponseRecorder) string {
	t.Helper()
	var m map[string]any
	_ = json.Unmarshal(rec.Body.Bytes(), &m)
	c, _ := m["code"].(string)
	return c
}

func TestRefusesToStartWithoutTokenOrOrgs(t *testing.T) {
	if _, err := NewHandler(&fakeLedger{}, Config{Orgs: orgs}); err == nil {
		t.Error("handler without a token must not be created")
	}
	if _, err := NewHandler(&fakeLedger{}, Config{Token: "x"}); err == nil {
		t.Error("handler without organizations must not be created")
	}
}

func TestAuthenticationAndIdentityValidation(t *testing.T) {
	l := &fakeLedger{}
	h := newServer(t, l)
	for name, hdr := range map[string]map[string]string{
		"no token":     {"Authorization": ""},
		"wrong token":  {"Authorization": "Bearer nope"},
		"basic scheme": {"Authorization": "Basic s3cret"},
		"empty bearer": {"Authorization": "Bearer "},
	} {
		if rec := do(h, "POST", "/v1/transfers", transferJSON, hdr); rec.Code != 401 {
			t.Errorf("%s: got %d want 401", name, rec.Code)
		}
	}
	for name, hdr := range map[string]map[string]string{
		"missing org":   {"X-Fabric-Org": ""},
		"unknown org":   {"X-Fabric-Org": "hacker"},
		"path-like org": {"X-Fabric-Org": "../manufacturer"},
		"unknown user":  {"X-Fabric-User": "Admin"},
	} {
		if rec := do(h, "POST", "/v1/transfers", transferJSON, hdr); rec.Code != 400 || code(t, rec) != "BAD_IDENTITY" {
			t.Errorf("%s: got %d %s", name, rec.Code, rec.Body.String())
		}
	}
	if len(l.calls) != 0 {
		t.Errorf("no request that failed authentication may reach the ledger, got %d calls", len(l.calls))
	}
	if rec := do(h, "GET", "/healthz", "", map[string]string{"Authorization": ""}); rec.Code != 200 {
		t.Errorf("healthz should not need a token, got %d", rec.Code)
	}
}

func TestTransferMapsToTransferCustodyInChaincodeArgumentOrder(t *testing.T) {
	l := &fakeLedger{submit: func(int) ([]byte, error) { return []byte(`{"transferId":"T1","status":"PENDING"}`), nil }}
	rec := do(newServer(t, l), "POST", "/v1/transfers", transferJSON, map[string]string{"X-Fabric-Org": "wholesaler"})
	if rec.Code != 200 {
		t.Fatalf("got %d %s", rec.Code, rec.Body.String())
	}
	c := l.calls[0]
	want := []string{"r1", "T1", "B1", "WholesalerMSP", "300", "FORWARD", "S-1", "A-1", "abc", "pc-risk-0.1.0", "HIGH"}
	if c.kind != "submit" || c.fn != "TransferCustody" || c.id != (Identity{"wholesaler", "appuser"}) || strings.Join(c.args, "|") != strings.Join(want, "|") {
		t.Fatalf("unexpected call: %+v", c)
	}
	var out struct {
		Result struct{ TransferID, Status string }
	}
	_ = json.Unmarshal(rec.Body.Bytes(), &out)
	if out.Result.TransferID != "T1" || out.Result.Status != "PENDING" {
		t.Fatalf("result not passed through as JSON: %s", rec.Body.String())
	}
}

func TestTransferInputValidation(t *testing.T) {
	l := &fakeLedger{}
	h := newServer(t, l)
	bad := map[string]string{
		"zero qty":      strings.Replace(transferJSON, `"qty":300`, `"qty":0`, 1),
		"negative qty":  strings.Replace(transferJSON, `"qty":300`, `"qty":-4`, 1),
		"bad batch id":  strings.Replace(transferJSON, `"batchId":"B1"`, `"batchId":"has space"`, 1),
		"missing toOrg": strings.Replace(transferJSON, `"toOrg":"WholesalerMSP"`, `"toOrg":""`, 1),
		"unknown field": strings.Replace(transferJSON, `"qty":300`, `"qty":300,"admin":true`, 1),
		"trailing data": transferJSON + `{"x":1}`,
		"not json":      `qty=300`,
		"string qty":    strings.Replace(transferJSON, `"qty":300`, `"qty":"300"`, 1),
	}
	for name, body := range bad {
		if rec := do(h, "POST", "/v1/transfers", body, nil); rec.Code != 400 {
			t.Errorf("%s: got %d want 400 (%s)", name, rec.Code, rec.Body.String())
		}
	}
	big := `{"requestId":"` + strings.Repeat("a", 2<<20) + `"}`
	if rec := do(h, "POST", "/v1/transfers", big, nil); rec.Code != 400 {
		t.Errorf("oversized body: got %d", rec.Code)
	}
	if len(l.calls) != 0 {
		t.Errorf("invalid requests must not reach the ledger (%d calls)", len(l.calls))
	}
}

func TestGenericTransactionAllowlistAndArgumentCounts(t *testing.T) {
	l := &fakeLedger{}
	h := newServer(t, l)
	if rec := do(h, "POST", "/v1/tx/RegisterProduct", `{"args":["r","P1","n","s","f",""]}`, nil); rec.Code != 200 {
		t.Fatalf("valid call: %d %s", rec.Code, rec.Body.String())
	}
	if l.calls[0].fn != "RegisterProduct" || len(l.calls[0].args) != 6 {
		t.Fatalf("unexpected call %+v", l.calls[0])
	}
	for name, c := range map[string]struct{ path, body string }{
		"too few args":      {"/v1/tx/RegisterProduct", `{"args":["r"]}`},
		"too many args":     {"/v1/tx/ReportDamaged", `{"args":["r","B","1","x"]}`},
		"read-only via tx":  {"/v1/tx/VerifyIdentifier", `{"args":["B1"]}`},
		"unknown function":  {"/v1/tx/DropEverything", `{"args":[]}`},
		"internal function": {"/v1/tx/GetState", `{"args":["k"]}`},
	} {
		rec := do(h, "POST", c.path, c.body, nil)
		if rec.Code != 400 && rec.Code != 404 {
			t.Errorf("%s: got %d", name, rec.Code)
		}
	}
	if len(l.calls) != 1 {
		t.Errorf("only the valid call may reach the ledger, got %d", len(l.calls))
	}
}

func TestQueriesUseEvaluateNotSubmit(t *testing.T) {
	l := &fakeLedger{eval: func() ([]byte, error) { return []byte(`{"registered":true}`), nil }}
	h := newServer(t, l)
	for path, fn := range map[string]string{"/v1/batches/B1": "VerifyIdentifier", "/v1/batches/B1/history": "GetHistory"} {
		if rec := do(h, "GET", path, "", map[string]string{"X-Fabric-Org": "auditor"}); rec.Code != 200 {
			t.Fatalf("%s: %d", path, rec.Code)
		}
		c := l.calls[len(l.calls)-1]
		if c.kind != "evaluate" || c.fn != fn || c.args[0] != "B1" || c.id.Org != "auditor" {
			t.Errorf("%s: unexpected call %+v", path, c)
		}
	}
	if rec := do(h, "GET", "/v1/batches/bad%20id", "", nil); rec.Code != 400 {
		t.Errorf("malformed batch id: got %d", rec.Code)
	}
}

func TestRejectionsAreMappedToStatusAndCode(t *testing.T) {
	rej := func(c, m string) func(int) ([]byte, error) {
		return func(int) ([]byte, error) { return nil, &LedgerError{Kind: KindRejected, Code: c, Message: m} }
	}
	h := newServer(t, &fakeLedger{submit: rej("ERR_INSUFFICIENT_QUANTITY", "requested 300, available 10")})
	rec := do(h, "POST", "/v1/transfers", transferJSON, nil)
	if rec.Code != 409 || code(t, rec) != "ERR_INSUFFICIENT_QUANTITY" || !strings.Contains(rec.Body.String(), "available 10") {
		t.Errorf("got %d %s", rec.Code, rec.Body.String())
	}
	// a rejection is final: no retries
	l := &fakeLedger{submit: rej("ERR_ROLE_NOT_ALLOWED", "no")}
	do(newServer(t, l), "POST", "/v1/transfers", transferJSON, nil)
	if l.nsub != 1 {
		t.Errorf("rejections must not be retried, got %d attempts", l.nsub)
	}
	nf := newServer(t, &fakeLedger{eval: func() ([]byte, error) {
		return nil, &LedgerError{Kind: KindRejected, Code: "ERR_NOT_FOUND", Message: "batch B9 is not registered"}
	}})
	if rec := do(nf, "GET", "/v1/batches/B9", "", nil); rec.Code != 404 || code(t, rec) != "ERR_NOT_FOUND" {
		t.Errorf("not found: got %d %s", rec.Code, rec.Body.String())
	}
	// raw Fabric-style error text is classified too
	raw := newServer(t, &fakeLedger{submit: func(int) ([]byte, error) {
		return nil, errors.New(`endorsement failure during invoke. response: status:500 message:"ERR_NOT_RECIPIENT: caller is not the addressed recipient"`)
	}})
	if rec := do(raw, "POST", "/v1/transfers", transferJSON, nil); rec.Code != 409 || code(t, rec) != "ERR_NOT_RECIPIENT" {
		t.Errorf("raw text: got %d %s", rec.Code, rec.Body.String())
	}
}

func TestConflictsAreRetriedThenSucceed(t *testing.T) {
	l := &fakeLedger{submit: func(n int) ([]byte, error) {
		if n <= 2 {
			return nil, &LedgerError{Kind: KindConflict, Code: CodeConflict}
		}
		return []byte(`{"ok":true}`), nil
	}}
	rec := do(newServer(t, l), "POST", "/v1/transfers", transferJSON, nil)
	if rec.Code != 200 || l.nsub != 3 {
		t.Fatalf("got %d after %d attempts", rec.Code, l.nsub)
	}
	for _, c := range l.calls {
		if strings.Join(c.args, "|") != strings.Join(l.calls[0].args, "|") {
			t.Error("a retry must resubmit identical arguments (same request id)")
		}
	}
}

func TestPersistentConflictBecomes503WithRetryAfter(t *testing.T) {
	l := &fakeLedger{submit: func(int) ([]byte, error) { return nil, errors.New("commit status: MVCC_READ_CONFLICT") }}
	rec := do(newServer(t, l), "POST", "/v1/transfers", transferJSON, nil)
	if rec.Code != 503 || code(t, rec) != CodeConflict || rec.Header().Get("Retry-After") == "" {
		t.Fatalf("got %d %s", rec.Code, rec.Body.String())
	}
	if l.nsub != 4 { // 1 + MaxRetries(3)
		t.Errorf("expected 4 attempts, got %d", l.nsub)
	}
}

func TestInfrastructureFailureIsNotRetriedAndDoesNotLeakDetails(t *testing.T) {
	l := &fakeLedger{submit: func(int) ([]byte, error) {
		return nil, errors.New("dial tcp 10.0.0.5:7051: connect: connection refused (secret-internal-host)")
	}}
	rec := do(newServer(t, l), "POST", "/v1/transfers", transferJSON, nil)
	if rec.Code != 502 || code(t, rec) != CodeUnavailable {
		t.Fatalf("got %d %s", rec.Code, rec.Body.String())
	}
	if strings.Contains(rec.Body.String(), "10.0.0.5") || strings.Contains(rec.Body.String(), "secret-internal-host") {
		t.Errorf("internal details leaked to the client: %s", rec.Body.String())
	}
	if l.nsub != 1 {
		t.Errorf("unknown-outcome failures must not be blindly retried, got %d attempts", l.nsub)
	}
}

func TestCancellationStopsRetrying(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	l := &fakeLedger{submit: func(n int) ([]byte, error) {
		cancel()
		return nil, &LedgerError{Kind: KindConflict, Code: CodeConflict}
	}}
	h := newServer(t, l, func(c *Config) { c.RetryBackoff = time.Hour; c.MaxRetries = 10 })
	req := httptest.NewRequest("POST", "/v1/transfers", bytes.NewBufferString(transferJSON)).WithContext(ctx)
	req.Header.Set("Authorization", "Bearer s3cret")
	req.Header.Set("X-Fabric-Org", "manufacturer")
	rec := httptest.NewRecorder()
	done := make(chan struct{})
	go func() { h.ServeHTTP(rec, req); close(done) }()
	select {
	case <-done:
	case <-time.After(3 * time.Second):
		t.Fatal("request did not stop after cancellation")
	}
	if rec.Code != 502 {
		t.Errorf("got %d", rec.Code)
	}
}

func TestNonJSONChaincodeResultIsReturnedAsString(t *testing.T) {
	l := &fakeLedger{submit: func(int) ([]byte, error) { return []byte("plain text"), nil }}
	rec := do(newServer(t, l), "POST", "/v1/tx/UpdateStatus", `{"args":["r","B1","QUARANTINED","why"]}`, nil)
	var out map[string]string
	_ = json.Unmarshal(rec.Body.Bytes(), &out)
	if rec.Code != 200 || out["result"] != "plain text" {
		t.Errorf("got %d %s", rec.Code, rec.Body.String())
	}
}
