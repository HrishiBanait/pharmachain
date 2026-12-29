// Package api is the HTTP layer of the PharmaChain Fabric bridge. It uses only the standard library and talks to the
// ledger through the Ledger interface, so authentication, validation, error mapping and conflict retries can be tested
// without a Fabric network. The Fabric Gateway implementation of Ledger lives in the main package.
package api

import (
	"context"
	"fmt"
)

// Identity selects the wallet entry used to sign: Org is the organization key (manufacturer, wholesaler, ...).
type Identity struct{ Org, User string }

type Kind int

const (
	// KindRejected: the chaincode refused the request (an ERR_* code). Retrying the same request will not help.
	KindRejected Kind = iota + 1
	// KindConflict: the transaction was invalidated at commit time by a read conflict. It changed nothing; resubmitting is safe.
	KindConflict
	// KindUnavailable: network, timeout or other infrastructure failure. The outcome may be unknown.
	KindUnavailable
)

// LedgerError is what a Ledger implementation returns for any failure it can classify.
type LedgerError struct {
	Kind    Kind
	Code    string
	Message string
	Err     error
}

func (e *LedgerError) Error() string {
	if e.Err != nil {
		return fmt.Sprintf("%s: %s (%v)", e.Code, e.Message, e.Err)
	}
	return fmt.Sprintf("%s: %s", e.Code, e.Message)
}
func (e *LedgerError) Unwrap() error { return e.Err }

// Ledger submits transactions (waiting for the commit result) and evaluates read-only calls.
type Ledger interface {
	Submit(ctx context.Context, id Identity, fn string, args []string) ([]byte, error)
	Evaluate(ctx context.Context, id Identity, fn string, args []string) ([]byte, error)
}
