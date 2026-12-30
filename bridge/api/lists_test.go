package api

import (
	"encoding/json"
	"testing"
)

func TestListEndpointsEvaluateWithNoArguments(t *testing.T) {
	l := &fakeLedger{eval: func() ([]byte, error) { return []byte(`[{"batchId":"B1"}]`), nil }}
	h := newServer(t, l)
	for path, fn := range map[string]string{"/v1/holdings": "ListHoldings", "/v1/incoming": "ListIncoming"} {
		rec := do(h, "GET", path, "", map[string]string{"X-Fabric-Org": "wholesaler"})
		if rec.Code != 200 {
			t.Fatalf("%s: %d %s", path, rec.Code, rec.Body.String())
		}
		c := l.calls[len(l.calls)-1]
		if c.kind != "evaluate" || c.fn != fn || len(c.args) != 0 || c.id.Org != "wholesaler" {
			t.Fatalf("%s: unexpected call %+v", path, c)
		}
		var out struct{ Result []map[string]string }
		if err := json.Unmarshal(rec.Body.Bytes(), &out); err != nil || len(out.Result) != 1 || out.Result[0]["batchId"] != "B1" {
			t.Fatalf("%s: result not passed through: %s", path, rec.Body.String())
		}
	}
}

func TestListEndpointsRequireAuthentication(t *testing.T) {
	l := &fakeLedger{}
	h := newServer(t, l)
	for _, path := range []string{"/v1/holdings", "/v1/incoming"} {
		if rec := do(h, "GET", path, "", map[string]string{"Authorization": ""}); rec.Code != 401 {
			t.Errorf("%s: got %d want 401", path, rec.Code)
		}
	}
	if len(l.calls) != 0 {
		t.Errorf("unauthenticated requests must not reach the ledger, got %d calls", len(l.calls))
	}
}
