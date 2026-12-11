package contract

import (
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"testing"
	"time"

	"github.com/pharmachain/chaincode/rules"
)

// memStore mimics Fabric semantics that matter here: a transaction's writes are applied only if
// the transaction returns nil; otherwise they are discarded (nothing partial is committed).
type memStore struct {
	data map[string][]byte
	hist map[string][]HistoryEntry
	seq  int
	now  time.Time
}

func newStore(now time.Time) *memStore {
	return &memStore{data: map[string][]byte{}, hist: map[string][]HistoryEntry{}, now: now}
}

type memTx struct {
	s      *memStore
	id     string
	writes map[string][]byte
}

func (t *memTx) GetState(k string) ([]byte, error) {
	if v, ok := t.writes[k]; ok {
		return v, nil
	}
	return t.s.data[k], nil
}
func (t *memTx) PutState(k string, v []byte) error {
	t.writes[k] = append([]byte(nil), v...)
	return nil
}
func (t *memTx) TxID() string      { return t.id }
func (t *memTx) TxTime() time.Time { return t.s.now }
func (t *memTx) ListByPrefix(p string) ([]KV, error) {
	seen := map[string]bool{}
	var keys []string
	for k := range t.s.data {
		if strings.HasPrefix(k, p) {
			seen[k] = true
			keys = append(keys, k)
		}
	}
	for k := range t.writes {
		if strings.HasPrefix(k, p) && !seen[k] {
			keys = append(keys, k)
		}
	}
	sort.Strings(keys)
	out := make([]KV, 0, len(keys))
	for _, k := range keys {
		v, _ := t.GetState(k)
		out = append(out, KV{k, v})
	}
	return out, nil
}
func (t *memTx) History(k string) ([]HistoryEntry, error) {
	return append([]HistoryEntry(nil), t.s.hist[k]...), nil
}

// Run executes fn as one transaction.
func (s *memStore) Run(fn func(l Ledger) error) error {
	s.seq++
	tx := &memTx{s: s, id: fmt.Sprintf("tx%05d", s.seq), writes: map[string][]byte{}}
	if err := fn(tx); err != nil {
		return err
	}
	for k, v := range tx.writes {
		s.data[k] = v
		s.hist[k] = append(s.hist[k], HistoryEntry{TxID: tx.id, Timestamp: s.now, Value: json.RawMessage(v)})
	}
	return nil
}

func (s *memStore) snapshot() map[string]string {
	m := make(map[string]string, len(s.data))
	for k, v := range s.data {
		m[k] = string(v)
	}
	return m
}

// checkInvariants verifies, for every batch: quantity conservation, no negative counters, and that
// each holder's InTransitOut equals the sum of its PENDING transfers.
func (s *memStore) checkInvariants(t testing.TB) {
	t.Helper()
	for k, v := range s.data {
		if !strings.HasPrefix(k, "BATCH~") {
			continue
		}
		var b Batch
		_ = json.Unmarshal(v, &b)
		var hs []rules.Holding
		pending := map[string]int64{}
		held := map[string]rules.Holding{}
		for hk, hv := range s.data {
			if strings.HasPrefix(hk, "HOLD~"+b.BatchID+"~") {
				var h HoldingRecord
				_ = json.Unmarshal(hv, &h)
				hs = append(hs, h.Holding)
				held[h.Org] = h.Holding
			}
			if strings.HasPrefix(hk, "XFER~"+b.BatchID+"~") {
				var tr Transfer
				_ = json.Unmarshal(hv, &tr)
				if tr.Status == rules.TransferPending {
					pending[tr.FromOrg] += tr.Qty
				}
			}
		}
		if err := rules.CheckConservation(b.InitialQty, hs...); err != nil {
			t.Fatalf("batch %s: %v", b.BatchID, err)
		}
		for org, h := range held {
			if h.InTransitOut != pending[org] {
				t.Fatalf("batch %s org %s: inTransitOut %d != pending transfers %d", b.BatchID, org, h.InTransitOut, pending[org])
			}
		}
	}
}
