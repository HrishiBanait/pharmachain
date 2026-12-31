// Package config reads the bridge's settings from environment variables (standard library only, so it is unit-tested).
package config

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

var orgKeys = []string{"manufacturer", "wholesaler", "distributor", "pharmacy", "auditor"}

// Default host ports of the organizations' peers; they must match fabric/network/network.env.
var defaultPorts = map[string]string{"manufacturer": "7051", "wholesaler": "8051", "distributor": "9051", "pharmacy": "10051", "auditor": "11051"}

type Org struct {
	Key, MSPID, PeerEndpoint, PeerName  string
	TLSCAPath, UserCertPath, UserKeyDir string
}

type Config struct {
	Addr, Token, Channel, Chaincode string
	MaxRetries                      int
	Orgs                            []Org
}

func (c Config) OrgKeys() []string {
	ks := make([]string, len(c.Orgs))
	for i, o := range c.Orgs {
		ks[i] = o.Key
	}
	return ks
}

// Load builds the configuration. getenv is os.Getenv in production.
func Load(getenv func(string) string) (Config, error) {
	def := func(k, d string) string {
		if v := getenv(k); v != "" {
			return v
		}
		return d
	}
	c := Config{Addr: def("BRIDGE_ADDR", "127.0.0.1:8088"), Token: getenv("BRIDGE_TOKEN"),
		Channel: def("FABRIC_CHANNEL", "pharmachannel"), Chaincode: def("FABRIC_CHAINCODE", "pharma"), MaxRetries: 5}
	if len(c.Token) < 16 {
		return c, errors.New("BRIDGE_TOKEN must be set and at least 16 characters (for example: openssl rand -hex 24)")
	}
	if v := getenv("BRIDGE_MAX_RETRIES"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 0 || n > 50 {
			return c, fmt.Errorf("BRIDGE_MAX_RETRIES must be an integer from 0 to 50, got %q", v)
		}
		c.MaxRetries = n
	}
	dir := getenv("FABRIC_NETWORK_DIR")
	if dir == "" {
		return c, errors.New("FABRIC_NETWORK_DIR must point at fabric/network (the directory containing organizations/)")
	}
	domain, host := def("FABRIC_DOMAIN", "pharmachain.example"), def("FABRIC_PEER_HOST", "localhost")
	template := getenv("FABRIC_PEER_HOST_TEMPLATE") // for example peer0.{org}.{domain} inside the Docker network
	peerHost := func(org string) string {
		if template == "" {
			return host
		}
		return strings.NewReplacer("{org}", org, "{domain}", domain).Replace(template)
	}
	ports := map[string]string{}
	for k, v := range defaultPorts {
		ports[k] = v
	}
	if spec := getenv("FABRIC_PEER_PORTS"); spec != "" {
		for _, kv := range strings.Split(spec, ",") {
			k, v, ok := strings.Cut(strings.TrimSpace(kv), "=")
			if _, known := ports[k]; !ok || !known {
				return c, fmt.Errorf("FABRIC_PEER_PORTS: bad entry %q (expected org=port for one of %v)", kv, orgKeys)
			}
			if n, err := strconv.Atoi(v); err != nil || n < 1 || n > 65535 {
				return c, fmt.Errorf("FABRIC_PEER_PORTS: bad port in %q", kv)
			}
			ports[k] = v
		}
	}
	for _, k := range orgKeys {
		dom := k + "." + domain
		base := filepath.Join(dir, "organizations", "peerOrganizations", dom)
		user := filepath.Join(base, "users", "appuser@"+dom, "msp")
		c.Orgs = append(c.Orgs, Org{
			Key: k, MSPID: strings.ToUpper(k[:1]) + k[1:] + "MSP", PeerEndpoint: peerHost(k) + ":" + ports[k], PeerName: "peer0." + dom,
			TLSCAPath:    filepath.Join(base, "peers", "peer0."+dom, "tls", "ca.crt"),
			UserCertPath: filepath.Join(user, "signcerts", "cert.pem"), UserKeyDir: filepath.Join(user, "keystore"),
		})
	}
	return c, nil
}

// CheckFiles fails fast, with the missing path, if any wallet file does not exist.
func (c Config) CheckFiles() error {
	for _, o := range c.Orgs {
		for _, p := range []string{o.TLSCAPath, o.UserCertPath, o.UserKeyDir} {
			if _, err := os.Stat(p); err != nil {
				return fmt.Errorf("organization %s: %w", o.Key, err)
			}
		}
	}
	return nil
}
