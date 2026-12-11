package main

import (
	"errors"
	"io"
	"net/http"
	"strings"
	"testing"
)

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(req *http.Request) (*http.Response, error) { return f(req) }

func response(request *http.Request, status int, body string) *http.Response {
	return &http.Response{
		Request: request, StatusCode: status, Header: http.Header{"Content-Type": {"application/json"}},
		Body: io.NopCloser(strings.NewReader(body)),
	}
}

func fixtureCredentials(name string) map[string]string {
	result := map[string]string{}
	for env := range credentialFields[name] {
		result[env] = "synthetic-credential-without-external-access"
	}
	return result
}

func TestProviderZoneAuthentication(t *testing.T) {
	const zone = "ingress.test."
	tests := []struct {
		name   string
		host   string
		handle func(*http.Request) (string, bool)
	}{
		{"cloudflare", "api.cloudflare.com", func(req *http.Request) (string, bool) {
			if !strings.HasPrefix(req.Header.Get("Authorization"), "Bearer synthetic-") || req.Method != "GET" {
				return "", false
			}
			switch req.URL.Path {
			case "/client/v4/zones":
				return `{"success":true,"result":[{"id":"zone","name":"ingress.test"}]}`, true
			case "/client/v4/zones/zone/dns_records":
				return `{"success":true,"result":[],"result_info":{"per_page":100,"total_count":0}}`, true
			default:
				return "", false
			}
		}},
		{"tencentcloud", "dnspod.tencentcloudapi.com", func(req *http.Request) (string, bool) {
			return `{"Response":{"RecordList":[],"RecordCountInfo":{"TotalCount":0}}}`,
				req.Method == "POST" && req.Header.Get("X-TC-Action") == "DescribeRecordList" &&
					strings.Contains(req.Header.Get("Authorization"), "Credential=synthetic-")
		}},
		{"alidns", "alidns.aliyuncs.com", func(req *http.Request) (string, bool) {
			return `{"DomainRecords":{"Record":[]},"TotalCount":0,"PageNumber":1,"PageSize":20}`,
				req.Header.Get("x-acs-action") == "DescribeDomainRecords" &&
					strings.Contains(req.Header.Get("Authorization"), "Credential=synthetic-")
		}},
		{"huaweicloud", "dns.cn-south-1.myhuaweicloud.com", func(req *http.Request) (string, bool) {
			if !strings.Contains(req.Header.Get("Authorization"), "Access=synthetic-") || req.Method != "GET" {
				return "", false
			}
			switch req.URL.Path {
			case "/v2/zones":
				return `{"zones":[{"id":"zone","name":"ingress.test."}]}`, true
			case "/v2/zones/zone/recordsets":
				return `{"recordsets":[]}`, true
			default:
				return "", false
			}
		}},
	}
	original := http.DefaultClient.Transport
	t.Cleanup(func() { http.DefaultClient.Transport = original })
	for _, provider := range tests {
		t.Run(provider.name, func(t *testing.T) {
			http.DefaultClient.Transport = roundTripFunc(func(request *http.Request) (*http.Response, error) {
				if request.URL.Scheme != "https" || request.URL.Hostname() != provider.host {
					return nil, errors.New("unexpected provider endpoint")
				}
				body, permitted := provider.handle(request)
				if !permitted {
					return nil, errors.New("unexpected request contract")
				}
				return response(request, http.StatusOK, body), nil
			})
			if err := verifyZones(t.Context(), provider.name, fixtureCredentials(provider.name), []string{zone}); err != nil {
				t.Fatal("mock zone verification failed:", err)
			}
			http.DefaultClient.Transport = roundTripFunc(func(request *http.Request) (*http.Response, error) {
				if provider.name == "tencentcloud" {
					return response(request, http.StatusOK, `{"Response":{"Error":{"Code":"AuthFailure"}}}`), nil
				}
				return response(request, http.StatusForbidden, `{"success":false,"message":"denied"}`), nil
			})
			if err := verifyZones(t.Context(), provider.name, fixtureCredentials(provider.name), []string{zone}); err == nil {
				t.Fatal("provider accepted denied zone access")
			}
		})
	}
}
