package contract

import (
	"strings"
	"time"

	"github.com/pharmachain/chaincode/rules"
)

// ErrStaleScan: the ledger already holds this serial's scan count or a higher one (so an old retry is harmless).
const ErrStaleScan rules.Code = "ERR_STALE_SCAN"

// SerialFlag is the on-chain anomaly record for a serial that was scanned more than once. Only the peppered hash of the
// serial is stored, never the serial id itself. It is a flag for investigation, not proof of copying.
type SerialFlag struct {
	SerialHash    string    `json:"serialHash"`
	BatchID       string    `json:"batchId"`
	ScanCount     int64     `json:"scanCount"`
	FirstScanTs   string    `json:"firstScanTs"`
	FlagCount     int64     `json:"flagCount"`
	LastFlaggedTs time.Time `json:"lastFlaggedTs"`
	FlaggedBy     string    `json:"flaggedBy"`
	LastTx        string    `json:"lastTx"`
}

// FlagDuplicateScan records (or raises) the scan count of a serial. Only an auditor identity (the backend's service
// identity) may call it; scan counts must strictly increase.
func FlagDuplicateScan(l Ledger, c Caller, requestID, batchID, serialHash string, scanCount int64, firstScanTs string) (*SerialFlag, error) {
	if _, err := authenticate(l, c, []rules.Role{rules.RoleAuditor}); err != nil {
		return nil, err
	}
	if err := validID("batchId", batchID); err != nil {
		return nil, err
	}
	if !hexRe.MatchString(serialHash) {
		return nil, rules.Fail(rules.ErrInvalidInput, "serialHash must be a 64-character hex digest")
	}
	if scanCount < 2 {
		return nil, rules.Fail(rules.ErrInvalidInput, "a duplicate flag needs a scan count of at least 2, got %d", scanCount)
	}
	if _, err := time.Parse(time.RFC3339, firstScanTs); err != nil {
		return nil, rules.Fail(rules.ErrInvalidInput, "firstScanTs must be an RFC 3339 timestamp")
	}
	if err := useRequestID(l, requestID); err != nil {
		return nil, err
	}
	if _, err := loadBatch(l, batchID); err != nil {
		return nil, err
	}
	hash := strings.ToLower(serialHash)
	k := key("SER", batchID, hash)
	f, err := getJSON[SerialFlag](l, k)
	if err != nil {
		return nil, err
	}
	if f != nil && scanCount <= f.ScanCount {
		return nil, rules.Fail(ErrStaleScan, "the ledger already holds scan count %d for this serial", f.ScanCount)
	}
	if f == nil {
		f = &SerialFlag{SerialHash: hash, BatchID: batchID}
	}
	f.ScanCount, f.FirstScanTs, f.FlagCount = scanCount, firstScanTs, f.FlagCount+1
	f.LastFlaggedTs, f.FlaggedBy, f.LastTx = l.TxTime(), c.Org, l.TxID()
	return f, putJSON(l, k, f)
}
