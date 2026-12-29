// Command bridge exposes the PharmaChain chaincode to the backend over authenticated HTTP, using the Fabric Gateway.
package main

import (
	"context"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/pharmachain/bridge/api"
	"github.com/pharmachain/bridge/config"
)

func main() {
	cfg, err := config.Load(os.Getenv)
	if err != nil {
		log.Fatalf("configuration: %v", err)
	}
	if err := cfg.CheckFiles(); err != nil {
		log.Fatalf("wallet: %v (is FABRIC_NETWORK_DIR correct and the network enrolled?)", err)
	}
	ledger := newGatewayLedger(cfg)
	defer ledger.Close()
	handler, err := api.NewHandler(ledger, api.Config{Token: cfg.Token, Orgs: cfg.OrgKeys(), MaxRetries: cfg.MaxRetries})
	if err != nil {
		log.Fatal(err)
	}
	srv := &http.Server{Addr: cfg.Addr, Handler: handler, ReadHeaderTimeout: 10 * time.Second, ReadTimeout: 30 * time.Second,
		WriteTimeout: 150 * time.Second, IdleTimeout: 60 * time.Second}
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	go func() {
		<-ctx.Done()
		shutdown, cancel := context.WithTimeout(context.Background(), 30*time.Second)
		defer cancel()
		_ = srv.Shutdown(shutdown)
	}()
	log.Printf("bridge listening on %s (channel %s, chaincode %s)", cfg.Addr, cfg.Channel, cfg.Chaincode)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}
