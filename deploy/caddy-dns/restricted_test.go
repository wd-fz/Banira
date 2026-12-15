package main

import (
	"crypto/tls"
	"crypto/x509"
	"errors"
	"io"
	"net/http"
	"net/http/httputil"
	"os"
	"testing"
	"time"

	"github.com/miekg/dns"
)

// This fixture is compiled as a test binary for the disposable KVM guest.
// It cannot run in a release server or on a normally routed machine.
func TestRestrictedGuest(t *testing.T) {
	if os.Getenv("BANIRA_DISCONNECTED_GUEST") != "1" {
		t.Skip("requires the disconnected Debian guest")
	}
	cert, key := "/root/lab/server.pem", "/root/lab/server.key"
	ca, err := os.ReadFile("/root/lab/ca.crt")
	roots := x509.NewCertPool()
	if err != nil || !roots.AppendCertsFromPEM(ca) {
		t.Fatal("missing fixture CA")
	}
	lab := &dnsLab{records: map[string]txtRecord{"operator": {ID: "operator", Content: "existing-value"}}}
	failed := make(chan error, 4)
	for _, network := range []string{"tcp", "udp"} {
		server := &dns.Server{Addr: "10.203.0.1:53", Net: network, Handler: dns.HandlerFunc(lab.serve)}
		go func() { failed <- server.ListenAndServe() }()
	}
	proxy := &httputil.ReverseProxy{
		Director: func(req *http.Request) {
			req.URL.Scheme = "https"
			req.URL.Host = "127.0.0.1:14000"
			if req.URL.Path == "/directory" {
				req.URL.Path = "/dir"
			}
		},
		Transport: &http.Transport{TLSClientConfig: &tls.Config{RootCAs: roots, MinVersion: tls.VersionTLS12}},
	}
	acme := &http.Server{Addr: "10.203.0.1:443", Handler: proxy, ReadHeaderTimeout: 5 * time.Second}
	go func() { failed <- acme.ListenAndServeTLS(cert, key) }()
	provider := &http.Server{Addr: "10.203.0.2:443", ReadHeaderTimeout: 5 * time.Second,
		Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Method == "HEAD" && r.URL.Path == "/client/v4/" && r.Header.Get("Authorization") == "" {
				w.WriteHeader(http.StatusUnauthorized)
				return
			}
			result, err := lab.api(r)
			if err != nil {
				http.Error(w, "invalid fixture request", 400)
				return
			}
			defer result.Body.Close()
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(result.StatusCode)
			_, _ = io.Copy(w, result.Body)
		})}
	go func() { failed <- provider.ListenAndServeTLS(cert, key) }()
	monitor := time.NewTicker(200 * time.Millisecond)
	defer monitor.Stop()
	for {
		select {
		case err := <-failed:
			t.Fatal(err)
		case <-monitor.C:
			if _, err := os.Stat("/root/lab/finish"); errors.Is(err, os.ErrNotExist) {
				continue
			}
			lab.mu.Lock()
			defer lab.mu.Unlock()
			if lab.appended < 2 || lab.deleted != lab.appended || len(lab.records) != 1 || lab.records["operator"].Content != "existing-value" {
				t.Fatal("incomplete dual-origin validation or unclean DNS records")
			}
			return
		}
	}
}
