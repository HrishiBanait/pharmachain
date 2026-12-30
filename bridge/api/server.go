package api

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// Argument counts of the chaincode functions (state-changing and read-only). Anything else is refused.
var txArgs = map[string]int{
	"SetParticipantStatus": 4, "RegisterProduct": 6, "RegisterBatch": 7, "TransferCustody": 11,
	"ReceiveShipment": 4, "UpdateStatus": 4, "ReportDamaged": 3, "ResolveInTransit": 4, "FlagDuplicateScan": 5,
}
var queryArgs = map[string]int{"VerifyIdentifier": 1, "GetHistory": 1}

var idRe = regexp.MustCompile(`^[A-Za-z0-9._-]{1,128}$`)

type Config struct {
	Token          string        // required bearer token shared with the backend
	Orgs           []string      // organization keys allowed in X-Fabric-Org
	Users          []string      // allowed X-Fabric-User values (default: appuser)
	MaxRetries     int           // extra attempts after a commit conflict (default 5)
	RetryBackoff   time.Duration // base back-off between attempts (default 200ms)
	RequestTimeout time.Duration // per request (default 90s)
	Logf           func(format string, args ...any)
}

type server struct {
	ledger Ledger
	cfg    Config
	orgs   map[string]bool
	users  map[string]bool
}

// NewHandler returns the bridge's HTTP handler. It refuses to be built without a token (secure by default).
func NewHandler(l Ledger, cfg Config) (http.Handler, error) {
	if cfg.Token == "" {
		return nil, errors.New("api: a bearer token is required")
	}
	if len(cfg.Orgs) == 0 {
		return nil, errors.New("api: at least one organization is required")
	}
	if len(cfg.Users) == 0 {
		cfg.Users = []string{"appuser"}
	}
	if cfg.MaxRetries <= 0 {
		cfg.MaxRetries = 5
	}
	if cfg.RetryBackoff <= 0 {
		cfg.RetryBackoff = 200 * time.Millisecond
	}
	if cfg.RequestTimeout <= 0 {
		cfg.RequestTimeout = 90 * time.Second
	}
	if cfg.Logf == nil {
		cfg.Logf = log.Printf
	}
	s := &server{ledger: l, cfg: cfg, orgs: set(cfg.Orgs), users: set(cfg.Users)}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) { writeJSON(w, 200, map[string]string{"status": "ok"}) })
	mux.HandleFunc("POST /v1/transfers", s.guard(s.postTransfer))
	mux.HandleFunc("POST /v1/tx/{fn}", s.guard(s.postTx))
	mux.HandleFunc("GET /v1/batches/{id}", s.guard(func(w http.ResponseWriter, r *http.Request, id Identity) {
		s.query(w, r, id, "VerifyIdentifier", []string{r.PathValue("id")})
	}))
	mux.HandleFunc("GET /v1/batches/{id}/history", s.guard(func(w http.ResponseWriter, r *http.Request, id Identity) {
		s.query(w, r, id, "GetHistory", []string{r.PathValue("id")})
	}))
	mux.HandleFunc("GET /v1/holdings", s.guard(func(w http.ResponseWriter, r *http.Request, id Identity) {
		s.evaluate(w, r, id, "ListHoldings")
	}))
	mux.HandleFunc("GET /v1/incoming", s.guard(func(w http.ResponseWriter, r *http.Request, id Identity) {
		s.evaluate(w, r, id, "ListIncoming")
	}))
	return mux, nil
}

func set(xs []string) map[string]bool {
	m := make(map[string]bool, len(xs))
	for _, x := range xs {
		m[x] = true
	}
	return m
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, status int, code, msg string) {
	writeJSON(w, status, map[string]string{"code": code, "message": msg})
}

// guard authenticates the caller (bearer token) and resolves the signing identity from headers.
func (s *server) guard(next func(http.ResponseWriter, *http.Request, Identity)) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		got := strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
		if r.Header.Get("Authorization") == got || subtle.ConstantTimeCompare([]byte(got), []byte(s.cfg.Token)) != 1 {
			writeError(w, http.StatusUnauthorized, "UNAUTHORIZED", "missing or invalid bearer token")
			return
		}
		org, user := r.Header.Get("X-Fabric-Org"), r.Header.Get("X-Fabric-User")
		if user == "" {
			user = "appuser"
		}
		if !s.orgs[org] || !s.users[user] {
			writeError(w, http.StatusBadRequest, "BAD_IDENTITY", "unknown X-Fabric-Org or X-Fabric-User")
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), s.cfg.RequestTimeout)
		defer cancel()
		next(w, r.WithContext(ctx), Identity{Org: org, User: user})
	}
}

func decode(w http.ResponseWriter, r *http.Request, v any) bool {
	dec := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20))
	dec.DisallowUnknownFields()
	if err := dec.Decode(v); err != nil {
		writeError(w, http.StatusBadRequest, "BAD_REQUEST", "invalid JSON body: "+err.Error())
		return false
	}
	if _, err := dec.Token(); err != io.EOF {
		writeError(w, http.StatusBadRequest, "BAD_REQUEST", "unexpected data after the JSON body")
		return false
	}
	return true
}

type transferBody struct {
	RequestID        string `json:"requestId"`
	TransferID       string `json:"transferId"`
	BatchID          string `json:"batchId"`
	ToOrg            string `json:"toOrg"`
	Qty              int64  `json:"qty"`
	Type             string `json:"type"`
	ShipmentRef      string `json:"shipmentRef"`
	RiskAssessmentID string `json:"riskAssessmentId"`
	RiskHash         string `json:"riskHash"`
	ModelVersion     string `json:"modelVersion"`
	RiskBand         string `json:"riskBand"`
}

func (s *server) postTransfer(w http.ResponseWriter, r *http.Request, id Identity) {
	var b transferBody
	if !decode(w, r, &b) {
		return
	}
	for name, v := range map[string]string{"requestId": b.RequestID, "transferId": b.TransferID, "batchId": b.BatchID, "toOrg": b.ToOrg} {
		if !idRe.MatchString(v) {
			writeError(w, http.StatusBadRequest, "BAD_REQUEST", name+" is missing or malformed")
			return
		}
	}
	if b.Qty <= 0 {
		writeError(w, http.StatusBadRequest, "BAD_REQUEST", "qty must be positive")
		return
	}
	// Same order as PharmaContract.TransferCustody.
	args := []string{b.RequestID, b.TransferID, b.BatchID, b.ToOrg, strconv.FormatInt(b.Qty, 10), b.Type, b.ShipmentRef,
		b.RiskAssessmentID, b.RiskHash, b.ModelVersion, b.RiskBand}
	s.submit(w, r, id, "TransferCustody", args)
}

func (s *server) postTx(w http.ResponseWriter, r *http.Request, id Identity) {
	fn := r.PathValue("fn")
	n, ok := txArgs[fn]
	if !ok {
		writeError(w, http.StatusNotFound, "UNKNOWN_FUNCTION", "not a state-changing chaincode function")
		return
	}
	var b struct {
		Args []string `json:"args"`
	}
	if !decode(w, r, &b) {
		return
	}
	if len(b.Args) != n {
		writeError(w, http.StatusBadRequest, "BAD_REQUEST", fmt.Sprintf("%s takes %d arguments, got %d", fn, n, len(b.Args)))
		return
	}
	s.submit(w, r, id, fn, b.Args)
}

func (s *server) query(w http.ResponseWriter, r *http.Request, id Identity, fn string, args []string) {
	if n := queryArgs[fn]; len(args) != n || !idRe.MatchString(args[0]) {
		writeError(w, http.StatusBadRequest, "BAD_REQUEST", "malformed batch id")
		return
	}
	out, err := s.ledger.Evaluate(r.Context(), id, fn, args)
	s.reply(w, out, err)
}

// submit sends the transaction, waits for the commit result, and retries ONLY when the commit was invalidated by a
// read conflict (the transaction changed nothing, so resubmitting is safe).
func (s *server) submit(w http.ResponseWriter, r *http.Request, id Identity, fn string, args []string) {
	var out []byte
	var err error
	for attempt := 0; ; attempt++ {
		out, err = s.ledger.Submit(r.Context(), id, fn, args)
		if err == nil {
			break
		}
		le := ClassifyError(err, "")
		if le.Kind != KindConflict || attempt >= s.cfg.MaxRetries {
			err = le
			break
		}
		select {
		case <-time.After(s.cfg.RetryBackoff * time.Duration(attempt+1)):
		case <-r.Context().Done():
			err = &LedgerError{Kind: KindUnavailable, Code: CodeUnavailable, Message: "request cancelled while retrying", Err: r.Context().Err()}
			s.reply(w, nil, err)
			return
		}
	}
	s.reply(w, out, err)
}

func (s *server) reply(w http.ResponseWriter, out []byte, err error) {
	if err == nil {
		if json.Valid(out) {
			writeJSON(w, http.StatusOK, map[string]json.RawMessage{"result": out})
		} else {
			writeJSON(w, http.StatusOK, map[string]string{"result": string(out)})
		}
		return
	}
	le := ClassifyError(err, "")
	switch le.Kind {
	case KindRejected:
		status := http.StatusConflict
		if le.Code == "ERR_NOT_FOUND" {
			status = http.StatusNotFound
		}
		writeError(w, status, le.Code, le.Message)
	case KindConflict:
		w.Header().Set("Retry-After", "1")
		writeError(w, http.StatusServiceUnavailable, CodeConflict, "the ledger kept reporting a read conflict; retry the request")
	default:
		s.cfg.Logf("bridge: ledger unavailable: %v", le)
		writeError(w, http.StatusBadGateway, CodeUnavailable, "ledger unavailable; the outcome of a submitted transaction may be unknown")
	}
}

// evaluate runs a read-only chaincode function that takes no arguments (the caller's identity selects the data).
func (s *server) evaluate(w http.ResponseWriter, r *http.Request, id Identity, fn string) {
	out, err := s.ledger.Evaluate(r.Context(), id, fn, []string{})
	s.reply(w, out, err)
}
