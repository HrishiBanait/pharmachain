package api

import (
	"strings"
	"testing"
)

func TestFlagDuplicateScanIsAllowListedWithFiveArguments(t *testing.T) {
	l := &fakeLedger{}
	h := newServer(t, l)
	hdr := map[string]string{"X-Fabric-Org": "auditor"}
	args := `"r1","B1","` + strings.Repeat("ab", 32) + `","2","2026-12-20T10:00:00Z"`
	if rec := do(h, "POST", "/v1/tx/FlagDuplicateScan", `{"args":[`+args+`]}`, hdr); rec.Code != 200 {
		t.Fatalf("valid call: %d %s", rec.Code, rec.Body.String())
	}
	if c := l.calls[0]; c.kind != "submit" || c.fn != "FlagDuplicateScan" || len(c.args) != 5 || c.id.Org != "auditor" {
		t.Fatalf("unexpected call %+v", c)
	}
	if rec := do(h, "POST", "/v1/tx/FlagDuplicateScan", `{"args":["r1","B1"]}`, hdr); rec.Code != 400 {
		t.Fatalf("a call with too few arguments must be refused, got %d", rec.Code)
	}
	if len(l.calls) != 1 {
		t.Fatalf("only the valid call may reach the ledger, got %d", len(l.calls))
	}
}
