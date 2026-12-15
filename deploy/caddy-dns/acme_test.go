package main

import (
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/caddyserver/certmagic"
	"github.com/miekg/dns"
)

type txtRecord struct {
	ID      string `json:"id"`
	Type    string `json:"type"`
	Name    string `json:"name"`
	Content string `json:"content"`
	TTL     uint32 `json:"ttl"`
}

type dnsLab struct {
	mu         sync.Mutex
	records    map[string]txtRecord
	appended   int
	deleted    int
	outage     bool
	rejections int
}

const delegated = "validation.ingress.test."

func (lab *dnsLab) api(req *http.Request) (*http.Response, error) {
	lab.mu.Lock()
	defer lab.mu.Unlock()
	if req.Header.Get("Authorization") != "Bearer "+fixtureCredentials("cloudflare")["CF_API_TOKEN"] {
		return nil, errors.New("missing synthetic provider authentication")
	}
	success := func(value any) (*http.Response, error) {
		bytes, err := json.Marshal(map[string]any{"success": true, "result": value})
		return response(req, http.StatusOK, string(bytes)), err
	}
	const prefix = "/client/v4/zones/lab/dns_records"
	switch {
	case req.Method == "GET" && req.URL.Path == "/client/v4/zones":
		return success([]map[string]string{{"id": "lab", "name": "ingress.test"}})
	case req.Method == "GET" && req.URL.Path == prefix:
		query := req.URL.Query()
		matches := []txtRecord{}
		for _, record := range lab.records {
			if record.Type == query.Get("type") && dns.Fqdn(record.Name) == dns.Fqdn(query.Get("name")) &&
				strings.Contains(record.Content, query.Get("content.contains")) {
				matches = append(matches, record)
			}
		}
		return success(matches)
	case req.Method == "POST" && req.URL.Path == prefix:
		if lab.outage {
			lab.rejections++
			return response(req, http.StatusServiceUnavailable, `{"success":false,"errors":[{"message":"simulated DNS API outage"}]}`), nil
		}
		var record txtRecord
		if err := json.NewDecoder(req.Body).Decode(&record); err != nil || record.Type != "TXT" ||
			(record.Name != "validation" && dns.Fqdn(record.Name) != delegated) {
			return nil, errors.New("attempted to modify a record outside the delegated test target")
		}
		// libdns submits names relative to the selected zone. Like Cloudflare,
		// return the canonical name on both create and list for exact cleanup.
		record.Name = strings.TrimSuffix(delegated, ".")
		lab.appended++
		record.ID = fmt.Sprintf("challenge-%d", lab.appended)
		lab.records[record.ID] = record
		return success(record)
	case req.Method == "DELETE" && strings.HasPrefix(req.URL.Path, prefix+"/"):
		id := strings.TrimPrefix(req.URL.Path, prefix+"/")
		if !strings.HasPrefix(id, "challenge-") || lab.records[id].ID != id {
			return nil, errors.New("attempted to delete an unrelated test record")
		}
		delete(lab.records, id)
		lab.deleted++
		return success(map[string]string{"id": id})
	default:
		return nil, errors.New("unexpected DNS provider operation")
	}
}

func (lab *dnsLab) serve(writer dns.ResponseWriter, query *dns.Msg) {
	lab.mu.Lock()
	defer lab.mu.Unlock()
	reply := new(dns.Msg).SetReply(query)
	reply.Authoritative = true
	for _, question := range query.Question {
		switch question.Qtype {
		case dns.TypeA:
			if strings.HasSuffix(question.Name, ".ingress.test.") {
				reply.Answer = append(reply.Answer, &dns.A{
					Hdr: dns.RR_Header{Name: question.Name, Rrtype: dns.TypeA, Class: dns.ClassINET, Ttl: 1},
					A:   net.IPv4(127, 0, 0, 1),
				})
			}
		case dns.TypeNS:
			if question.Name == "ingress.test." {
				reply.Answer = append(reply.Answer, &dns.NS{Hdr: dns.RR_Header{Name: question.Name, Rrtype: dns.TypeNS, Class: dns.ClassINET, Ttl: 1}, Ns: "ns.ingress.test."})
			}
		case dns.TypeSOA:
			if question.Name == "ingress.test." {
				reply.Answer = append(reply.Answer, &dns.SOA{
					Hdr: dns.RR_Header{Name: question.Name, Rrtype: dns.TypeSOA, Class: dns.ClassINET, Ttl: 1},
					Ns:  "ns.ingress.test.", Mbox: "hostmaster.ingress.test.", Serial: 1, Minttl: 1,
				})
			}
		case dns.TypeTXT, dns.TypeCNAME:
			name := question.Name
			if strings.HasPrefix(name, "_acme-challenge.") {
				reply.Answer = append(reply.Answer, &dns.CNAME{
					Hdr:    dns.RR_Header{Name: name, Rrtype: dns.TypeCNAME, Class: dns.ClassINET, Ttl: 1},
					Target: delegated,
				})
				name = delegated
			}
			if question.Qtype == dns.TypeTXT && name == delegated {
				for _, record := range lab.records {
					text, err := strconv.Unquote(record.Content)
					if err != nil {
						text = record.Content
					}
					reply.Answer = append(reply.Answer, &dns.TXT{
						Hdr: dns.RR_Header{Name: name, Rrtype: dns.TypeTXT, Class: dns.ClassINET, Ttl: 1},
						Txt: []string{text},
					})
				}
			}
		}
	}
	_ = writer.WriteMsg(reply)
}

func ephemeralAddress(t *testing.T) string {
	t.Helper()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	return listener.Addr().String()
}

func ephemeralPort(t *testing.T) int {
	t.Helper()
	_, raw, err := net.SplitHostPort(ephemeralAddress(t))
	if err != nil {
		t.Fatal(err)
	}
	port, err := strconv.Atoi(raw)
	if err != nil {
		t.Fatal(err)
	}
	return port
}

func startPebble(t *testing.T, binary, resolver string, httpPort int) (string, *x509.CertPool) {
	t.Helper()
	cert := os.Getenv("PEBBLE_TEST_CERT")
	key := os.Getenv("PEBBLE_TEST_KEY")
	ca := x509.NewCertPool()
	pem, err := os.ReadFile(cert)
	if err != nil || !ca.AppendCertsFromPEM(pem) {
		t.Fatal("missing Pebble test server certificate")
	}
	address := ephemeralAddress(t)
	cfg, err := json.Marshal(map[string]any{"pebble": map[string]any{
		"listenAddress": address, "managementListenAddress": "127.0.0.1:0",
		"certificate": cert, "privateKey": key, "httpPort": httpPort, "tlsPort": 18443,
		"profiles": map[string]any{"default": map[string]any{"description": "short integration test certificates", "validityPeriod": 30}},
	}})
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	config := filepath.Join(dir, "pebble.json")
	if err := os.WriteFile(config, cfg, 0600); err != nil {
		t.Fatal(err)
	}
	log, err := os.Create(filepath.Join(dir, "pebble.log"))
	if err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command(binary, "-config", config, "-dnsserver", resolver)
	cmd.Env = append(os.Environ(), "PEBBLE_VA_NOSLEEP=1", "PEBBLE_WFE_NONCEREJECT=0", "PEBBLE_AUTHZREUSE=0")
	cmd.Stdout, cmd.Stderr = log, log
	if err := cmd.Start(); err != nil {
		_ = log.Close()
		t.Fatal(err)
	}
	t.Cleanup(func() {
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		_ = log.Close()
		if t.Failed() {
			bytes, _ := os.ReadFile(log.Name())
			t.Log(string(bytes))
		}
	})
	url := "https://" + address + "/dir"
	client := http.Client{Timeout: time.Second, Transport: &http.Transport{TLSClientConfig: &tls.Config{RootCAs: ca}}}
	for range 80 {
		resp, err := client.Get(url)
		if err == nil {
			_ = resp.Body.Close()
			if resp.StatusCode == http.StatusOK {
				return url, ca
			}
		}
		time.Sleep(100 * time.Millisecond)
	}
	t.Fatal("Pebble directory did not become ready")
	return "", nil
}

func pebbleLab(t *testing.T, httpPort int) (*dnsLab, string, string, *x509.CertPool) {
	binary := os.Getenv("PEBBLE_TEST_BINARY")
	if binary == "" {
		t.Skip("Pebble fixture is supplied by the DNS ingress integration job")
	}
	lab := &dnsLab{records: map[string]txtRecord{"operator": {ID: "operator", Content: "existing-value"}}}
	conn, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	server := &dns.Server{PacketConn: conn, Handler: dns.HandlerFunc(lab.serve)}
	go func() { _ = server.ActivateAndServe() }()
	t.Cleanup(func() { _ = server.Shutdown() })
	resolver := conn.LocalAddr().String()
	listener, err := net.Listen("tcp", resolver)
	if err != nil {
		t.Fatal(err)
	}
	tcpServer := &dns.Server{Listener: listener, Handler: dns.HandlerFunc(lab.serve)}
	go func() { _ = tcpServer.ActivateAndServe() }()
	t.Cleanup(func() { _ = tcpServer.Shutdown() })

	url, root := startPebble(t, binary, resolver, httpPort)
	return lab, resolver, url, root
}

func TestPebbleHTTPChallenge(t *testing.T) {
	httpPort := ephemeralPort(t)
	_, _, url, root := pebbleLab(t, httpPort)
	for _, reachable := range []bool{false, true} {
		config := certmagic.NewDefault()
		config.Storage = &certmagic.FileStorage{Path: t.TempDir()}
		port := httpPort
		if !reachable {
			for port == httpPort {
				port = ephemeralPort(t)
			}
		}
		config.Issuers = []certmagic.Issuer{certmagic.NewACMEIssuer(config, certmagic.ACMEIssuer{
			CA: url, TestCA: url, Agreed: true, TrustedRoots: root, Email: "issuer@ingress.test",
			AltHTTPPort: port, DisableTLSALPNChallenge: true,
		})}
		for _, site := range []string{"app.ingress.test", "files.ingress.test"} {
			err := config.ObtainCertSync(t.Context(), site)
			if !reachable {
				if err == nil {
					t.Fatal("HTTP validation succeeded without a reachable challenge listener")
				}
				continue
			}
			if err != nil {
				t.Fatal(err)
			}
			leaf, err := config.CacheManagedCertificate(t.Context(), site)
			if err != nil || leaf.Leaf.VerifyHostname(site) != nil {
				t.Fatalf("HTTP-01 certificate missing for %s", site)
			}
		}
	}
}

func TestPebbleDNSIssuanceAndRenewal(t *testing.T) {
	lab, resolver, url, root := pebbleLab(t, ephemeralPort(t))
	original := http.DefaultClient.Transport
	t.Cleanup(func() { http.DefaultClient.Transport = original })
	http.DefaultClient.Transport = roundTripFunc(func(req *http.Request) (*http.Response, error) {
		if req.URL.Hostname() != "api.cloudflare.com" {
			return nil, errors.New("unexpected request to DNS provider")
		}
		return lab.api(req)
	})
	provider, err := dnsProvider(t.Context(), "cloudflare", fixtureCredentials("cloudflare"))
	if err != nil {
		t.Fatal(err)
	}
	var config *certmagic.Config
	cache := certmagic.NewCache(certmagic.CacheOptions{
		GetConfigForCert:   func(certmagic.Certificate) (*certmagic.Config, error) { return config, nil },
		RenewCheckInterval: time.Second,
	})
	defer cache.Stop()
	config = certmagic.New(cache, certmagic.Config{
		Storage: &certmagic.FileStorage{Path: t.TempDir()}, DisableARI: true, RenewalWindowRatio: 0.8,
	})
	issuer := certmagic.NewACMEIssuer(config, certmagic.ACMEIssuer{
		CA: url, TestCA: url, Agreed: true, TrustedRoots: root, Email: "issuer@ingress.test",
		DisableHTTPChallenge: true, DisableTLSALPNChallenge: true,
		DNS01Solver: &certmagic.DNS01Solver{DNSManager: certmagic.DNSManager{
			DNSProvider: provider.(certmagic.DNSProvider), OverrideDomain: strings.TrimSuffix(delegated, "."), Resolvers: []string{resolver},
			PropagationTimeout: -1, TTL: time.Minute,
		}},
	})
	config.Issuers = []certmagic.Issuer{issuer}
	for _, site := range []string{"app.ingress.test", "files.ingress.test"} {
		if err := config.ObtainCertSync(t.Context(), site); err != nil {
			t.Fatal(err)
		}
		first, err := config.CacheManagedCertificate(t.Context(), site)
		if err != nil || first.Leaf.VerifyHostname(site) != nil {
			t.Fatalf("initial certificate did not match %s", site)
		}
		lab.mu.Lock()
		// Keep the outage active until we have verified the old certificate. A concurrent
		// scheduled renewal must not consume a one-shot failure intended for the sync path.
		lab.outage = true
		priorRejections := lab.rejections
		lab.mu.Unlock()
		if err := config.RenewCertSync(t.Context(), site, true); err == nil {
			t.Fatal("a failed DNS request unexpectedly renewed the certificate")
		}
		second, err := config.CacheManagedCertificate(t.Context(), site)
		if err != nil || second.Leaf.SerialNumber.Cmp(first.Leaf.SerialNumber) != 0 {
			t.Fatalf("DNS failure did not preserve the certificate for %s", site)
		}
		lab.mu.Lock()
		lab.outage = false
		rejected := lab.rejections > priorRejections
		lab.mu.Unlock()
		if !rejected {
			t.Fatal("renewal did not exercise the DNS API outage")
		}
		for until := time.Now().Add(25 * time.Second); time.Now().Before(until); {
			time.Sleep(200 * time.Millisecond)
			second, err = config.CacheManagedCertificate(t.Context(), site)
			if err == nil && second.Leaf.SerialNumber.Cmp(first.Leaf.SerialNumber) != 0 {
				break
			}
		}
		if err != nil || second.Leaf.VerifyHostname(site) != nil || second.Leaf.SerialNumber.Cmp(first.Leaf.SerialNumber) == 0 {
			t.Fatalf("automatic renewal did not replace the old certificate for %s", site)
		}
	}
	lab.mu.Lock()
	defer lab.mu.Unlock()
	if len(lab.records) != 1 || lab.records["operator"].Content != "existing-value" || lab.appended < 2 || lab.deleted != lab.appended {
		t.Fatal("DNS-01 did not clean up only the records it created")
	}
}
