// Package rules holds PharmaChain's deterministic business rules as pure Go
// (standard library only, no Fabric imports). The chaincode layer calls these
// functions, so the rules can be unit-tested without a running network.
// ML output never appears here: rules are authoritative (PDF section 5).
package rules

import (
	"errors"
	"fmt"
)

// Code is a stable machine-readable rejection reason. The backend stores it
// in the rejected-attempt audit log (design pack, section 7).
type Code string

const (
	ErrInvalidInput        Code = "ERR_INVALID_INPUT"
	ErrInvalidQuantity     Code = "ERR_INVALID_QUANTITY"
	ErrInvalidDates        Code = "ERR_INVALID_DATES"
	ErrInvalidRoute        Code = "ERR_INVALID_ROUTE"
	ErrSenderNotActive     Code = "ERR_SENDER_NOT_ACTIVE"
	ErrRecipientNotActive  Code = "ERR_RECIPIENT_NOT_ACTIVE"
	ErrBatchNotActive      Code = "ERR_BATCH_NOT_ACTIVE"
	ErrBatchExpired        Code = "ERR_BATCH_EXPIRED"
	ErrNotYetExpired       Code = "ERR_NOT_YET_EXPIRED"
	ErrInsufficientQty     Code = "ERR_INSUFFICIENT_QUANTITY"
	ErrInvalidTransition   Code = "ERR_INVALID_TRANSITION"
	ErrRoleNotAllowed      Code = "ERR_ROLE_NOT_ALLOWED"
	ErrReasonRequired      Code = "ERR_REASON_REQUIRED"
	ErrNotRecipient        Code = "ERR_NOT_RECIPIENT"
	ErrTransferNotPending  Code = "ERR_TRANSFER_NOT_PENDING"
	ErrReceivedExceedsSent Code = "ERR_RECEIVED_EXCEEDS_SENT"
	ErrConservation        Code = "ERR_CONSERVATION_VIOLATED"
	ErrNotFound            Code = "ERR_NOT_FOUND"
	ErrAlreadyExists       Code = "ERR_ALREADY_EXISTS"
	ErrDuplicateRequest    Code = "ERR_DUPLICATE_REQUEST"
	ErrNotOwner            Code = "ERR_NOT_OWNER"
	ErrNotParticipant      Code = "ERR_NOT_PARTICIPANT"
	ErrCallerNotActive     Code = "ERR_CALLER_NOT_ACTIVE"
	ErrInvalidRisk         Code = "ERR_INVALID_RISK_FIELDS"
	ErrNotResolvable       Code = "ERR_NOT_RESOLVABLE"
)

// RuleError is returned for every rule violation.
type RuleError struct {
	Code Code
	Msg  string
}

func (e *RuleError) Error() string { return string(e.Code) + ": " + e.Msg }

func fail(c Code, format string, args ...any) error {
	return &RuleError{Code: c, Msg: fmt.Sprintf(format, args...)}
}

// Fail builds a RuleError. Exported so the contract layer reports errors in the same format.
func Fail(c Code, format string, args ...any) error { return fail(c, format, args...) }

// CodeOf returns the rejection code of err, or "" if err is not a RuleError.
func CodeOf(err error) Code {
	var re *RuleError
	if errors.As(err, &re) {
		return re.Code
	}
	return ""
}
