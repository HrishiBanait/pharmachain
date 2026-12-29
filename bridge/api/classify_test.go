package api

import (
	"errors"
	"testing"
)

func TestClassifyTextOnRealFabricMessages(t *testing.T) {
	cases := []struct{ in, code, msg string }{
		{`Error: endorsement failure during invoke. response: status:500 message:"ERR_NOT_FOUND: batch B-1 is not registered"`, "ERR_NOT_FOUND", "batch B-1 is not registered"},
		{`rpc error: code = Aborted desc = failed to endorse: chaincode response 500, ERR_INVALID_ROUTE: FORWARD transfer pharmacy -> distributor is not allowed`, "ERR_INVALID_ROUTE", "FORWARD transfer pharmacy -> distributor is not allowed"},
		{`message:\"ERR_DUPLICATE_REQUEST: request r1 was already processed\"`, "ERR_DUPLICATE_REQUEST", "request r1 was already processed"},
		{`ERR_CALLER_NOT_ACTIVE`, "ERR_CALLER_NOT_ACTIVE", ""},
	}
	for _, c := range cases {
		code, msg, ok := ClassifyText(c.in)
		if !ok || code != c.code || msg != c.msg {
			t.Errorf("%q -> %q %q %v", c.in, code, msg, ok)
		}
	}
	if _, _, ok := ClassifyText("connection refused"); ok {
		t.Error("text without an ERR_ code must not classify as a rejection")
	}
}

func TestClassifyErrorKinds(t *testing.T) {
	if le := ClassifyError(errors.New("x ERR_NOT_OWNER: nope"), ""); le.Kind != KindRejected || le.Code != "ERR_NOT_OWNER" {
		t.Errorf("rejection: %+v", le)
	}
	if le := ClassifyError(errors.New("failed to commit with status code 11 (MVCC_READ_CONFLICT)"), ""); le.Kind != KindConflict {
		t.Errorf("conflict: %+v", le)
	}
	if le := ClassifyError(errors.New("PHANTOM_READ_CONFLICT"), ""); le.Kind != KindConflict {
		t.Errorf("phantom: %+v", le)
	}
	if le := ClassifyError(errors.New("context deadline exceeded"), ""); le.Kind != KindUnavailable {
		t.Errorf("infra: %+v", le)
	}
	// extra gRPC detail text is considered (Fabric puts the chaincode message in status details)
	if le := ClassifyError(errors.New("failed to endorse transaction, see attached details"), `chaincode response 500, ERR_NOT_RECIPIENT: no`); le.Kind != KindRejected || le.Code != "ERR_NOT_RECIPIENT" {
		t.Errorf("detail: %+v", le)
	}
	// an endorsement-policy failure is NOT retryable and NOT a business rejection
	if le := ClassifyError(errors.New("ENDORSEMENT_POLICY_FAILURE"), ""); le.Kind != KindUnavailable {
		t.Errorf("policy failure: %+v", le)
	}
	orig := &LedgerError{Kind: KindRejected, Code: "ERR_X"}
	if ClassifyError(orig, "") != orig {
		t.Error("an existing LedgerError must pass through unchanged")
	}
}
