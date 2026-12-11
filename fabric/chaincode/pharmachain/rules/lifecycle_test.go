package rules

import (
	"testing"
	"time"
)

var (
	d      = func(y int, m time.Month, day int) time.Time { return time.Date(y, m, day, 0, 0, 0, 0, time.UTC) }
	expiry = d(2027, 6, 30)
	today  = d(2026, 12, 5)
)

func TestIsExpired(t *testing.T) {
	cases := []struct {
		name string
		now  time.Time
		want bool
	}{
		{"well before", today, false},
		{"expiry day 00:00", d(2027, 6, 30), false},
		{"expiry day 23:59:59", time.Date(2027, 6, 30, 23, 59, 59, 0, time.UTC), false},
		{"day after 00:00", d(2027, 7, 1), true},
	}
	for _, c := range cases {
		if got := IsExpired(c.now, expiry); got != c.want {
			t.Errorf("%s: IsExpired=%v want %v", c.name, got, c.want)
		}
	}
}

func TestValidateBatchDates(t *testing.T) {
	cases := []struct {
		name          string
		mfg, exp, now time.Time
		want          Code
	}{
		{"ok", d(2026, 11, 1), expiry, today, ""},
		{"missing mfg", time.Time{}, expiry, today, ErrInvalidDates},
		{"expiry before mfg", d(2026, 11, 1), d(2026, 10, 1), today, ErrInvalidDates},
		{"mfg in future", d(2027, 1, 1), expiry, today, ErrInvalidDates},
		{"already expired", d(2024, 1, 1), d(2025, 1, 1), today, ErrBatchExpired},
	}
	for _, c := range cases {
		if got := CodeOf(ValidateBatchDates(c.mfg, c.exp, c.now)); got != c.want {
			t.Errorf("%s: got %q want %q", c.name, got, c.want)
		}
	}
}

func TestValidateTransition(t *testing.T) {
	afterExpiry := d(2027, 7, 2)
	cases := []struct {
		name     string
		from, to BatchStatus
		actor    Role
		reason   string
		now      time.Time
		want     Code
	}{
		{"mfg quarantines", StatusActive, StatusQuarantined, RoleManufacturer, "", today, ""},
		{"auditor quarantines", StatusActive, StatusQuarantined, RoleAuditor, "", today, ""},
		{"pharmacy cannot quarantine", StatusActive, StatusQuarantined, RolePharmacy, "", today, ErrRoleNotAllowed},
		{"auditor releases with reason", StatusQuarantined, StatusActive, RoleAuditor, "lab test passed", today, ""},
		{"auditor releases without reason", StatusQuarantined, StatusActive, RoleAuditor, "", today, ErrReasonRequired},
		{"manufacturer cannot release", StatusQuarantined, StatusActive, RoleManufacturer, "ok", today, ErrRoleNotAllowed},
		{"active -> active", StatusActive, StatusActive, RoleAuditor, "x", today, ErrInvalidTransition},
		{"active recalled", StatusActive, StatusRecalled, RoleManufacturer, "", today, ""},
		{"quarantined recalled", StatusQuarantined, StatusRecalled, RoleAuditor, "", today, ""},
		{"wholesaler cannot recall", StatusActive, StatusRecalled, RoleWholesaler, "", today, ErrRoleNotAllowed},
		{"recalled is terminal (to active)", StatusRecalled, StatusActive, RoleAuditor, "x", today, ErrInvalidTransition},
		{"recalled is terminal (to quarantined)", StatusRecalled, StatusQuarantined, RoleAuditor, "", today, ErrInvalidTransition},
		{"expired is terminal", StatusExpired, StatusActive, RoleAuditor, "x", today, ErrInvalidTransition},
		{"expire before date", StatusActive, StatusExpired, RolePharmacy, "", today, ErrNotYetExpired},
		{"expire after date, any role", StatusActive, StatusExpired, RolePharmacy, "", afterExpiry, ""},
		{"quarantined expires after date", StatusQuarantined, StatusExpired, RoleAuditor, "", afterExpiry, ""},
		{"active released (not quarantined)", StatusActive, StatusActive, RoleAuditor, "x", today, ErrInvalidTransition},
		{"unknown status", BatchStatus("BOGUS"), StatusActive, RoleAuditor, "x", today, ErrInvalidInput},
		{"unknown role", StatusActive, StatusQuarantined, Role("hacker"), "", today, ErrRoleNotAllowed},
	}
	for _, c := range cases {
		got := CodeOf(ValidateTransition(c.from, c.to, c.actor, c.reason, c.now, expiry))
		if got != c.want {
			t.Errorf("%s: got %q want %q", c.name, got, c.want)
		}
	}
}
