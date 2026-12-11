package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"

	"github.com/caddyserver/caddy/v2"
	"github.com/libdns/libdns"
)

var credentialFields = map[string]map[string]string{
	"alidns": {
		"ALIYUN_ACCESS_KEY_ID": "access_key_id", "ALIYUN_ACCESS_KEY_SECRET": "access_key_secret",
	},
	"cloudflare": {
		"CF_API_TOKEN": "api_token",
	},
	"huaweicloud": {
		"HUAWEICLOUD_ACCESS_KEY_ID": "access_key_id", "HUAWEICLOUD_SECRET_ACCESS_KEY": "secret_access_key",
	},
	"tencentcloud": {
		"TENCENTCLOUD_SECRET_ID": "SecretId", "TENCENTCLOUD_SECRET_KEY": "SecretKey",
	},
}

func dnsProvider(ctx context.Context, name string, credentials map[string]string) (caddy.Module, error) {
	fields, ok := credentialFields[name]
	if !ok || len(fields) != len(credentials) {
		return nil, errors.New("invalid DNS credentials")
	}
	settings := make(map[string]string, len(fields))
	for key, field := range fields {
		if credentials[key] == "" {
			return nil, errors.New("invalid DNS credentials")
		}
		settings[field] = credentials[key]
	}
	info, err := caddy.GetModule("dns.providers." + name)
	if err != nil {
		return nil, errors.New("DNS provider module unavailable")
	}
	provider := info.New()
	raw, err := json.Marshal(settings)
	if err != nil {
		return nil, errors.New("invalid DNS credentials")
	}
	if err := json.Unmarshal(raw, provider); err != nil {
		return nil, errors.New("invalid DNS credentials")
	}
	if provision, ok := provider.(caddy.Provisioner); ok {
		if err := provision.Provision(caddy.Context{Context: ctx}); err != nil {
			return nil, errors.New("invalid DNS credentials")
		}
	}
	return provider, nil
}

func readZone(providerName string, file string, zones []string) error {
	config, err := os.Open(file)
	if err != nil {
		return errors.New("DNS credential file unavailable")
	}
	defer config.Close()
	values := make(map[string]string)
	scanner := bufio.NewScanner(config)
	scanner.Buffer(make([]byte, 4096), 8192)
	for scanner.Scan() {
		key, value, ok := strings.Cut(scanner.Text(), "=")
		if !ok || values[key] != "" {
			return errors.New("invalid DNS credentials")
		}
		values[key] = value
	}
	if scanner.Err() != nil {
		return errors.New("invalid DNS credentials")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	if err := verifyZones(ctx, providerName, values, zones); err != nil {
		return err
	}
	fmt.Println("DNS zone access verified")
	return nil
}

func verifyZones(ctx context.Context, providerName string, values map[string]string, zones []string) error {
	original := http.DefaultClient.Transport
	base := original
	if base == nil {
		base = http.DefaultTransport
	}
	http.DefaultClient.Transport = verifyTransport{base: base, tencent: providerName == "tencentcloud"}
	defer func() { http.DefaultClient.Transport = original }()
	module, err := dnsProvider(ctx, providerName, values)
	if err != nil {
		return err
	}
	getter, ok := module.(libdns.RecordGetter)
	if !ok {
		return errors.New("DNS provider cannot verify zone access")
	}
	for _, zone := range zones {
		if _, err := getter.GetRecords(ctx, strings.TrimSuffix(zone, ".")+"."); err != nil {
			return errors.New("DNS provider could not read the selected zone")
		}
	}
	return nil
}

type verifyTransport struct {
	base    http.RoundTripper
	tencent bool
}

func (transport verifyTransport) RoundTrip(request *http.Request) (*http.Response, error) {
	response, err := transport.base.RoundTrip(request)
	if err != nil {
		return nil, err
	}
	denied := errors.New("DNS provider rejected the zone query")
	if response.StatusCode < 200 || response.StatusCode >= 300 {
		_ = response.Body.Close()
		return nil, denied
	}
	if transport.tencent {
		// Tencent can return an API error in a successful HTTP response.
		data, readErr := io.ReadAll(io.LimitReader(response.Body, 8*1024*1024+1))
		_ = response.Body.Close()
		var envelope struct {
			Response *struct{ Error json.RawMessage }
		}
		if readErr != nil || len(data) > 8*1024*1024 || json.Unmarshal(data, &envelope) != nil ||
			envelope.Response == nil || (len(envelope.Response.Error) != 0 && string(envelope.Response.Error) != "null") {
			return nil, denied
		}
		response.Body = io.NopCloser(bytes.NewReader(data))
	}
	return response, nil
}
