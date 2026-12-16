package contract

import (
	"encoding/json"
	"regexp"
	"strings"
	"time"

	"github.com/pharmachain/chaincode/rules"
)

var (
	idRe  = regexp.MustCompile(`^[A-Za-z0-9._-]{1,64}$`)
	reqRe = regexp.MustCompile(`^[A-Za-z0-9._-]{1,128}$`)
	hexRe = regexp.MustCompile(`^[0-9a-fA-F]{64}$`)
)

var holderRoles = []rules.Role{rules.RoleManufacturer, rules.RoleWholesaler, rules.RoleDistributor, rules.RolePharmacy}
var allRoles = append(append([]rules.Role{}, holderRoles...), rules.RoleAuditor)

// PrefixEnd returns the exclusive upper bound for a range query over all keys with the given
// prefix (the smallest string greater than every string starting with prefix). "" means unbounded.
func PrefixEnd(prefix string) string {
	b := []byte(prefix)
	for len(b) > 0 {
		if b[len(b)-1] < 0xff {
			b[len(b)-1]++
			return string(b)
		}
		b = b[:len(b)-1]
	}
	return ""
}

func key(parts ...string) string { return strings.Join(parts, "~") }

func decodeJSON[T any](k string, b []byte) (*T, error) {
	var v T
	if err := json.Unmarshal(b, &v); err != nil {
		return nil, rules.Fail(rules.ErrInvalidInput, "corrupt state at %s: %v", k, err)
	}
	return &v, nil
}

func getJSON[T any](l Ledger, k string) (*T, error) {
	b, err := l.GetState(k)
	if err != nil || b == nil {
		return nil, err
	}
	return decodeJSON[T](k, b)
}

func putJSON(l Ledger, k string, v any) error {
	b, err := json.Marshal(v)
	if err != nil {
		return err
	}
	return l.PutState(k, b)
}

func validID(name, v string) error {
	if !idRe.MatchString(v) {
		return rules.Fail(rules.ErrInvalidInput, "%s must match [A-Za-z0-9._-]{1,64}", name)
	}
	return nil
}

// useRequestID is the replay guard: a request id may change state at most once.
func useRequestID(l Ledger, requestID string) error {
	if !reqRe.MatchString(requestID) {
		return rules.Fail(rules.ErrInvalidInput, "requestId must match [A-Za-z0-9._-]{1,128}")
	}
	k := key("REQ", requestID)
	if b, err := l.GetState(k); err != nil {
		return err
	} else if b != nil {
		return rules.Fail(rules.ErrDuplicateRequest, "request %s was already processed", requestID)
	}
	return putJSON(l, k, map[string]string{"txId": l.TxID()})
}

func contains(rs []rules.Role, r rules.Role) bool {
	for _, x := range rs {
		if x == r {
			return true
		}
	}
	return false
}

// authenticate checks that the caller is a registered, ACTIVE participant whose certificate role
// matches the registered role and is in the allowed list.
func authenticate(l Ledger, c Caller, allowed []rules.Role) (*Participant, error) {
	if c.Org == "" || c.Role == "" {
		return nil, rules.Fail(rules.ErrNotParticipant, "caller identity is incomplete")
	}
	p, err := getJSON[Participant](l, key("PART", c.Org))
	if err != nil {
		return nil, err
	}
	if p == nil {
		return nil, rules.Fail(rules.ErrNotParticipant, "organization %s is not registered", c.Org)
	}
	if p.Role != c.Role {
		return nil, rules.Fail(rules.ErrRoleNotAllowed, "certificate role %s differs from registered role %s", c.Role, p.Role)
	}
	if !contains(allowed, c.Role) {
		return nil, rules.Fail(rules.ErrRoleNotAllowed, "role %s may not perform this operation", c.Role)
	}
	if p.Status != rules.CredActive {
		return nil, rules.Fail(rules.ErrCallerNotActive, "participant %s is %s", c.Org, p.Status)
	}
	return p, nil
}

func parseDate(s string) (time.Time, error) {
	t, err := time.Parse("2006-01-02", s)
	if err != nil {
		return time.Time{}, rules.Fail(rules.ErrInvalidDates, "date %q must be YYYY-MM-DD", s)
	}
	return t.UTC(), nil
}

func loadBatch(l Ledger, id string) (*Batch, error) {
	b, err := getJSON[Batch](l, key("BATCH", id))
	if err != nil {
		return nil, err
	}
	if b == nil {
		return nil, rules.Fail(rules.ErrNotFound, "batch %s is not registered", id)
	}
	return b, nil
}

func loadHolding(l Ledger, batch, org string) (*HoldingRecord, error) {
	h, err := getJSON[HoldingRecord](l, key("HOLD", batch, org))
	if err != nil {
		return nil, err
	}
	if h == nil {
		h = &HoldingRecord{BatchID: batch, Org: org}
	}
	return h, nil
}

func saveHolding(l Ledger, h *HoldingRecord) error {
	return putJSON(l, key("HOLD", h.BatchID, h.Org), h)
}
