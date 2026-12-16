package main

import (
	"encoding/json"
	"fmt"
	"time"

	"github.com/hyperledger/fabric-contract-api-go/v2/contractapi"

	"github.com/pharmachain/chaincode/contract"
)

// fabricLedger implements contract.Ledger on top of the Fabric chaincode stub.
type fabricLedger struct {
	ctx    contractapi.TransactionContextInterface
	txTime time.Time
}

func newLedger(ctx contractapi.TransactionContextInterface) (*fabricLedger, error) {
	ts, err := ctx.GetStub().GetTxTimestamp()
	if err != nil {
		return nil, fmt.Errorf("reading transaction timestamp: %w", err)
	}
	return &fabricLedger{ctx: ctx, txTime: ts.AsTime().UTC()}, nil
}

func (l *fabricLedger) TxID() string      { return l.ctx.GetStub().GetTxID() }
func (l *fabricLedger) TxTime() time.Time { return l.txTime }

// GetState returns (nil, nil) for a missing key, as contract.Ledger requires.
func (l *fabricLedger) GetState(key string) ([]byte, error) {
	b, err := l.ctx.GetStub().GetState(key)
	if err != nil {
		return nil, fmt.Errorf("reading %s: %w", key, err)
	}
	if len(b) == 0 {
		return nil, nil
	}
	return b, nil
}

func (l *fabricLedger) PutState(key string, value []byte) error {
	if err := l.ctx.GetStub().PutState(key, value); err != nil {
		return fmt.Errorf("writing %s: %w", key, err)
	}
	return nil
}

func (l *fabricLedger) ListByPrefix(prefix string) ([]contract.KV, error) {
	it, err := l.ctx.GetStub().GetStateByRange(prefix, contract.PrefixEnd(prefix))
	if err != nil {
		return nil, fmt.Errorf("listing %s*: %w", prefix, err)
	}
	defer it.Close()
	var out []contract.KV
	for it.HasNext() {
		kv, err := it.Next()
		if err != nil {
			return nil, fmt.Errorf("iterating %s*: %w", prefix, err)
		}
		out = append(out, contract.KV{Key: kv.Key, Value: kv.Value})
	}
	return out, nil
}

func (l *fabricLedger) History(key string) ([]contract.HistoryEntry, error) {
	it, err := l.ctx.GetStub().GetHistoryForKey(key)
	if err != nil {
		return nil, fmt.Errorf("history of %s: %w", key, err)
	}
	defer it.Close()
	var out []contract.HistoryEntry
	for it.HasNext() {
		km, err := it.Next()
		if err != nil {
			return nil, fmt.Errorf("iterating history of %s: %w", key, err)
		}
		e := contract.HistoryEntry{TxID: km.TxId, IsDelete: km.IsDelete, Timestamp: km.Timestamp.AsTime().UTC()}
		if !km.IsDelete && len(km.Value) > 0 {
			e.Value = json.RawMessage(km.Value)
		}
		out = append(out, e)
	}
	return out, nil
}
