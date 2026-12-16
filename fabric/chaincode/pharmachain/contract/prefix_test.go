package contract

import (
	"math/rand"
	"strings"
	"testing"
)

// The Fabric adapter lists keys with GetStateByRange(prefix, PrefixEnd(prefix)); this must select
// exactly the keys that start with prefix.
func TestPrefixEndSelectsExactlyPrefixedKeys(t *testing.T) {
	alphabet := []byte{'A', 'B', '1', '0', '~', '-', 0x00, 0x7f, 0xfe, 0xff}
	rng := rand.New(rand.NewSource(1))
	word := func(max int) string {
		n := rng.Intn(max + 1)
		b := make([]byte, n)
		for i := range b {
			b[i] = alphabet[rng.Intn(len(alphabet))]
		}
		return string(b)
	}
	for i := 0; i < 20000; i++ {
		p, k := word(4), word(7)
		end := PrefixEnd(p)
		inRange := k >= p && (end == "" || k < end)
		if inRange != strings.HasPrefix(k, p) {
			t.Fatalf("prefix %q key %q end %q: inRange=%v hasPrefix=%v", p, k, end, inRange, strings.HasPrefix(k, p))
		}
	}
	if PrefixEnd("HOLD~B1~") != "HOLD~B1\x7f" {
		t.Fatalf("unexpected end for HOLD~B1~: %q", PrefixEnd("HOLD~B1~"))
	}
	for _, k := range []string{"HOLD~B1~Org", "HOLD~B1~"} {
		if k < "HOLD~B1~" || k >= PrefixEnd("HOLD~B1~") {
			t.Errorf("%q should be in range", k)
		}
	}
	for _, k := range []string{"HOLD~B10~Org", "HOLD~B2~Org", "HOLD~B1"} {
		if k >= "HOLD~B1~" && k < PrefixEnd("HOLD~B1~") {
			t.Errorf("%q must be out of range", k)
		}
	}
}
