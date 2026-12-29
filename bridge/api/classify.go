package api

import (
	"errors"
	"regexp"
	"strings"
)

var (
	codeRe     = regexp.MustCompile(`(ERR_[A-Z0-9_]+):? ?([^"\\\n]*)`)
	conflictRe = regexp.MustCompile(`MVCC_READ_CONFLICT|PHANTOM_READ_CONFLICT`)
)

const (
	CodeConflict    = "ERR_MVCC_CONFLICT"
	CodeUnavailable = "BRIDGE_UNAVAILABLE"
)

// ClassifyText extracts the chaincode error code and message from any Fabric/gRPC error text.
func ClassifyText(text string) (code, msg string, ok bool) {
	m := codeRe.FindStringSubmatch(text)
	if m == nil {
		return "", "", false
	}
	return m[1], strings.TrimSpace(m[2]), true
}

// ClassifyError turns an error (and optional extra detail text, for example gRPC status details) into a *LedgerError:
// a chaincode rejection, a retryable commit conflict, or an infrastructure failure.
func ClassifyError(err error, detail string) *LedgerError {
	var le *LedgerError
	if errors.As(err, &le) {
		return le
	}
	text := err.Error() + " " + detail
	if code, msg, ok := ClassifyText(text); ok {
		return &LedgerError{Kind: KindRejected, Code: code, Message: msg, Err: err}
	}
	if conflictRe.MatchString(text) {
		return &LedgerError{Kind: KindConflict, Code: CodeConflict, Message: "transaction invalidated by a read conflict", Err: err}
	}
	return &LedgerError{Kind: KindUnavailable, Code: CodeUnavailable, Message: "ledger unavailable", Err: err}
}
