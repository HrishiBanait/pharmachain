package rules

import "time"

// IsExpired reports whether a batch is expired at time now. The expiry date is
// valid through the end of that calendar day (UTC), so a batch is expired once
// now is on or after the following midnight. now comes from the transaction
// proposal timestamp, which the client supplies (a documented limitation).
func IsExpired(now, expiry time.Time) bool {
	return !now.UTC().Before(expiry.UTC().AddDate(0, 0, 1))
}

// ValidateBatchDates checks registration dates.
func ValidateBatchDates(mfg, expiry, now time.Time) error {
	if mfg.IsZero() || expiry.IsZero() {
		return fail(ErrInvalidDates, "manufacturing and expiry dates are required")
	}
	if !expiry.After(mfg) {
		return fail(ErrInvalidDates, "expiry date must be after manufacturing date")
	}
	if mfg.UTC().After(now.UTC()) {
		return fail(ErrInvalidDates, "manufacturing date is in the future")
	}
	if IsExpired(now, expiry) {
		return fail(ErrBatchExpired, "cannot register an already expired batch")
	}
	return nil
}

func mfgOrAuditor(r Role) bool { return r == RoleManufacturer || r == RoleAuditor }

func knownRole(r Role) bool {
	switch r {
	case RoleManufacturer, RoleWholesaler, RoleDistributor, RolePharmacy, RoleAuditor:
		return true
	}
	return false
}

// ValidateTransition enforces the batch lifecycle table:
//
//	ACTIVE      -> QUARANTINED  manufacturer, auditor
//	QUARANTINED -> ACTIVE       auditor only, reason required
//	ACTIVE|QUARANTINED -> RECALLED  manufacturer, auditor (terminal)
//	ACTIVE|QUARANTINED -> EXPIRED   any known role, only once expiry has passed (terminal)
//
// Every other pair is rejected. Ownership of the batch by the manufacturer is
// checked by the chaincode layer, not here.
func ValidateTransition(from, to BatchStatus, actor Role, reason string, now, expiry time.Time) error {
	if !validBatchStatus(from) || !validBatchStatus(to) {
		return fail(ErrInvalidInput, "unknown status %q -> %q", from, to)
	}
	if !knownRole(actor) {
		return fail(ErrRoleNotAllowed, "unknown role %q", actor)
	}
	if from == to {
		return fail(ErrInvalidTransition, "batch is already %s", from)
	}
	if from == StatusRecalled || from == StatusExpired {
		return fail(ErrInvalidTransition, "%s is terminal", from)
	}
	switch to {
	case StatusQuarantined:
		if from != StatusActive {
			return fail(ErrInvalidTransition, "%s -> %s not allowed", from, to)
		}
		if !mfgOrAuditor(actor) {
			return fail(ErrRoleNotAllowed, "role %s cannot quarantine", actor)
		}
	case StatusActive:
		if from != StatusQuarantined {
			return fail(ErrInvalidTransition, "%s -> %s not allowed", from, to)
		}
		if actor != RoleAuditor {
			return fail(ErrRoleNotAllowed, "only the auditor can release a quarantine")
		}
		if reason == "" {
			return fail(ErrReasonRequired, "a reason is required to release a quarantine")
		}
	case StatusRecalled:
		if !mfgOrAuditor(actor) {
			return fail(ErrRoleNotAllowed, "role %s cannot recall", actor)
		}
	case StatusExpired:
		if !IsExpired(now, expiry) {
			return fail(ErrNotYetExpired, "batch expiry date has not passed")
		}
	}
	return nil
}
