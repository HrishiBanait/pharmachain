package main

import (
	"context"
	"crypto/x509"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/hyperledger/fabric-gateway/pkg/client"
	"github.com/hyperledger/fabric-gateway/pkg/hash"
	"github.com/hyperledger/fabric-gateway/pkg/identity"
	"github.com/hyperledger/fabric-protos-go-apiv2/gateway"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials"
	"google.golang.org/grpc/status"

	"github.com/pharmachain/bridge/api"
	"github.com/pharmachain/bridge/config"
)

// gatewayLedger implements api.Ledger with the Fabric Gateway client. One gateway (and gRPC connection to the
// organization's own peer) is created lazily per organization and identity, then reused.
type gatewayLedger struct {
	channel, chaincode string
	orgs               map[string]config.Org
	mu                 sync.Mutex
	conns              map[string]*grpc.ClientConn
	gateways           map[string]*client.Gateway
}

func newGatewayLedger(cfg config.Config) *gatewayLedger {
	orgs := make(map[string]config.Org, len(cfg.Orgs))
	for _, o := range cfg.Orgs {
		orgs[o.Key] = o
	}
	return &gatewayLedger{channel: cfg.Channel, chaincode: cfg.Chaincode, orgs: orgs,
		conns: map[string]*grpc.ClientConn{}, gateways: map[string]*client.Gateway{}}
}

func (l *gatewayLedger) Close() {
	l.mu.Lock()
	defer l.mu.Unlock()
	for _, g := range l.gateways {
		g.Close()
	}
	for _, c := range l.conns {
		_ = c.Close()
	}
}

func (l *gatewayLedger) gateway(id api.Identity) (*client.Gateway, error) {
	key := id.Org + "/" + id.User
	l.mu.Lock()
	defer l.mu.Unlock()
	if g, ok := l.gateways[key]; ok {
		return g, nil
	}
	o, ok := l.orgs[id.Org]
	if !ok {
		return nil, fmt.Errorf("no configuration for organization %q", id.Org)
	}
	certPEM, err := os.ReadFile(o.UserCertPath)
	if err != nil {
		return nil, fmt.Errorf("reading the user certificate: %w", err)
	}
	cert, err := identity.CertificateFromPEM(certPEM)
	if err != nil {
		return nil, err
	}
	id509, err := identity.NewX509Identity(o.MSPID, cert)
	if err != nil {
		return nil, err
	}
	keyFiles, err := os.ReadDir(o.UserKeyDir)
	if err != nil || len(keyFiles) == 0 {
		return nil, fmt.Errorf("no private key found in %s: %v", o.UserKeyDir, err)
	}
	keyPEM, err := os.ReadFile(filepath.Join(o.UserKeyDir, keyFiles[0].Name()))
	if err != nil {
		return nil, err
	}
	privateKey, err := identity.PrivateKeyFromPEM(keyPEM)
	if err != nil {
		return nil, err
	}
	sign, err := identity.NewPrivateKeySign(privateKey)
	if err != nil {
		return nil, err
	}
	caPEM, err := os.ReadFile(o.TLSCAPath)
	if err != nil {
		return nil, fmt.Errorf("reading the peer TLS CA: %w", err)
	}
	caCert, err := identity.CertificateFromPEM(caPEM)
	if err != nil {
		return nil, err
	}
	pool := x509.NewCertPool()
	pool.AddCert(caCert)
	conn, err := grpc.NewClient(o.PeerEndpoint, grpc.WithTransportCredentials(credentials.NewClientTLSFromCert(pool, o.PeerName)))
	if err != nil {
		return nil, err
	}
	gw, err := client.Connect(id509, client.WithSign(sign), client.WithHash(hash.SHA256), client.WithClientConnection(conn),
		client.WithEvaluateTimeout(10*time.Second), client.WithEndorseTimeout(30*time.Second),
		client.WithSubmitTimeout(15*time.Second), client.WithCommitStatusTimeout(60*time.Second))
	if err != nil {
		_ = conn.Close()
		return nil, err
	}
	l.conns[key], l.gateways[key] = conn, gw
	return gw, nil
}

func (l *gatewayLedger) contract(id api.Identity) (*client.Contract, error) {
	gw, err := l.gateway(id)
	if err != nil {
		return nil, err
	}
	return gw.GetNetwork(l.channel).GetContract(l.chaincode), nil
}

// translate classifies a Gateway error. The chaincode's message travels in the gRPC status details, so those are
// appended to the error text before classification.
func translate(err error) error {
	var detail strings.Builder
	for _, d := range status.Convert(err).Details() {
		if ed, ok := d.(*gateway.ErrorDetail); ok {
			detail.WriteString(ed.GetMessage())
			detail.WriteString(" ")
		}
	}
	return api.ClassifyError(err, detail.String())
}

func unavailable(err error) error {
	return &api.LedgerError{Kind: api.KindUnavailable, Code: api.CodeUnavailable, Message: "wallet or connection error", Err: err}
}

// Submit endorses, orders and WAITS for the commit result. An invalidated transaction (for example a read conflict)
// comes back as an error and is classified by translate.
func (l *gatewayLedger) Submit(_ context.Context, id api.Identity, fn string, args []string) ([]byte, error) {
	c, err := l.contract(id)
	if err != nil {
		return nil, unavailable(err)
	}
	out, err := c.SubmitTransaction(fn, args...)
	if err != nil {
		return nil, translate(err)
	}
	return out, nil
}

func (l *gatewayLedger) Evaluate(_ context.Context, id api.Identity, fn string, args []string) ([]byte, error) {
	c, err := l.contract(id)
	if err != nil {
		return nil, unavailable(err)
	}
	out, err := c.EvaluateTransaction(fn, args...)
	if err != nil {
		return nil, translate(err)
	}
	return out, nil
}
