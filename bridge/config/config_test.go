package config

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func env(m map[string]string) func(string) string { return func(k string) string { return m[k] } }

var good = map[string]string{"BRIDGE_TOKEN": "0123456789abcdef0123", "FABRIC_NETWORK_DIR": "/n"}

func TestDefaultsAndDerivedPaths(t *testing.T) {
	c, err := Load(env(good))
	if err != nil {
		t.Fatal(err)
	}
	if c.Addr != "127.0.0.1:8088" || c.Channel != "pharmachannel" || c.Chaincode != "pharma" || c.MaxRetries != 5 || len(c.Orgs) != 5 {
		t.Fatalf("unexpected defaults: %+v", c)
	}
	m := c.Orgs[0]
	if m.Key != "manufacturer" || m.MSPID != "ManufacturerMSP" || m.PeerEndpoint != "localhost:7051" || m.PeerName != "peer0.manufacturer.pharmachain.example" {
		t.Fatalf("manufacturer: %+v", m)
	}
	if m.UserCertPath != "/n/organizations/peerOrganizations/manufacturer.pharmachain.example/users/appuser@manufacturer.pharmachain.example/msp/signcerts/cert.pem" ||
		m.TLSCAPath != "/n/organizations/peerOrganizations/manufacturer.pharmachain.example/peers/peer0.manufacturer.pharmachain.example/tls/ca.crt" {
		t.Fatalf("paths: %+v", m)
	}
	if got := strings.Join(c.OrgKeys(), ","); got != "manufacturer,wholesaler,distributor,pharmacy,auditor" {
		t.Fatal(got)
	}
	if c.Orgs[4].PeerEndpoint != "localhost:11051" || c.Orgs[4].MSPID != "AuditorMSP" {
		t.Fatalf("auditor: %+v", c.Orgs[4])
	}
}

func TestRejectsWeakOrMissingSettings(t *testing.T) {
	with := func(k, v string) map[string]string {
		m := map[string]string{}
		for a, b := range good {
			m[a] = b
		}
		m[k] = v
		return m
	}
	for name, m := range map[string]map[string]string{
		"missing token": with("BRIDGE_TOKEN", ""), "short token": with("BRIDGE_TOKEN", "short"), "missing dir": with("FABRIC_NETWORK_DIR", ""),
		"bad retries": with("BRIDGE_MAX_RETRIES", "many"), "negative retries": with("BRIDGE_MAX_RETRIES", "-1"),
		"unknown org port": with("FABRIC_PEER_PORTS", "hacker=1234"), "bad port": with("FABRIC_PEER_PORTS", "manufacturer=99999"),
		"malformed ports": with("FABRIC_PEER_PORTS", "manufacturer"),
	} {
		if _, err := Load(env(m)); err == nil {
			t.Errorf("%s: expected an error", name)
		}
	}
}

func TestOverrides(t *testing.T) {
	m := map[string]string{"BRIDGE_ADDR": "0.0.0.0:9000", "BRIDGE_MAX_RETRIES": "9", "FABRIC_CHANNEL": "ch", "FABRIC_CHAINCODE": "cc",
		"FABRIC_PEER_HOST": "10.0.0.7", "FABRIC_PEER_PORTS": "wholesaler=18051, auditor=21051", "FABRIC_DOMAIN": "x.test"}
	for k, v := range good {
		m[k] = v
	}
	c, err := Load(env(m))
	if err != nil {
		t.Fatal(err)
	}
	if c.Addr != "0.0.0.0:9000" || c.MaxRetries != 9 || c.Channel != "ch" || c.Chaincode != "cc" ||
		c.Orgs[1].PeerEndpoint != "10.0.0.7:18051" || c.Orgs[4].PeerEndpoint != "10.0.0.7:21051" || c.Orgs[0].PeerEndpoint != "10.0.0.7:7051" ||
		c.Orgs[0].PeerName != "peer0.manufacturer.x.test" {
		t.Fatalf("unexpected: %+v", c)
	}
}

func TestCheckFilesNamesTheMissingPath(t *testing.T) {
	dir := t.TempDir()
	c, _ := Load(env(map[string]string{"BRIDGE_TOKEN": "0123456789abcdef0123", "FABRIC_NETWORK_DIR": dir}))
	err := c.CheckFiles()
	if err == nil || !strings.Contains(err.Error(), "manufacturer") {
		t.Fatalf("expected an error naming the first organization, got %v", err)
	}
	for _, o := range c.Orgs {
		for _, p := range []string{o.TLSCAPath, o.UserCertPath} {
			_ = os.MkdirAll(filepath.Dir(p), 0o755)
			_ = os.WriteFile(p, []byte("x"), 0o600)
		}
		_ = os.MkdirAll(o.UserKeyDir, 0o755)
	}
	if err := c.CheckFiles(); err != nil {
		t.Fatalf("all files exist now: %v", err)
	}
}

func TestPeerHostTemplate(t *testing.T) {
    m := map[string]string{"FABRIC_PEER_HOST_TEMPLATE": "peer0.{org}.{domain}", "FABRIC_PEER_HOST": "ignored.example"}
    for k, v := range good {
        m[k] = v
    }
    c, err := Load(env(m))
    if err != nil {
        t.Fatal(err)
    }
    if c.Orgs[0].PeerEndpoint != "peer0.manufacturer.pharmachain.example:7051" || c.Orgs[1].PeerEndpoint != "peer0.wholesaler.pharmachain.example:8051" {
        t.Fatalf("template not applied: %+v", c.Orgs[:2])
    }
    m["FABRIC_DOMAIN"] = "x.test"
    c, _ = Load(env(m))
    if c.Orgs[4].PeerEndpoint != "peer0.auditor.x.test:11051" {
        t.Fatalf("domain not substituted: %s", c.Orgs[4].PeerEndpoint)
    }
    for _, o := range c.Orgs { // the TLS server name must match the host the bridge dials
        if !strings.HasPrefix(o.PeerEndpoint, o.PeerName+":") {
            t.Errorf("%s: endpoint %s does not start with the TLS name %s", o.Key, o.PeerEndpoint, o.PeerName)
        }
    }
}
