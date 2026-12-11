package main

import (
	"encoding/json"
	"errors"
	"net/http"
	"slices"
	"testing"
	"time"

	"github.com/libdns/huaweicloud"
	"github.com/libdns/libdns"
)

func TestHuaweiChallengePreservesOtherValues(t *testing.T) {
	recordSet := huaweicloud.RecordSet{
		Id: "owned-record-set", Name: "validation.ingress.test.", Type: "TXT", Ttl: 300,
		Records: []string{`"operator-value"`},
	}
	transport := http.DefaultClient.Transport
	t.Cleanup(func() { http.DefaultClient.Transport = transport })
	http.DefaultClient.Transport = roundTripFunc(func(request *http.Request) (*http.Response, error) {
		switch {
		case request.Method == "GET" && request.URL.Path == "/v2/zones":
			return response(request, http.StatusOK, `{"zones":[{"id":"zone","name":"ingress.test."}]}`), nil
		case request.Method == "GET" && request.URL.Path == "/v2/zones/zone/recordsets":
			body, err := json.Marshal(map[string]any{"recordsets": []huaweicloud.RecordSet{recordSet}})
			return response(request, http.StatusOK, string(body)), err
		case request.Method == "PUT" && request.URL.Path == "/v2/zones/zone/recordsets/owned-record-set":
			var changed huaweicloud.RecordSet
			if err := json.NewDecoder(request.Body).Decode(&changed); err != nil {
				return nil, err
			}
			if changed.Name != recordSet.Name || changed.Type != "TXT" || changed.Ttl != 300 ||
				!slices.Contains(changed.Records, `"operator-value"`) {
				return nil, errors.New("would replace an unrelated record")
			}
			recordSet = changed
			body, err := json.Marshal(changed)
			return response(request, http.StatusOK, string(body)), err
		default:
			return nil, errors.New("unexpected Huawei DNS mutation")
		}
	})
	module, err := dnsProvider(t.Context(), "huaweicloud", fixtureCredentials("huaweicloud"))
	if err != nil {
		t.Fatal(err)
	}
	provider := &huaweiTXT{client: huaweicloud.NewClient("example", "example", "")}
	if module == nil {
		t.Fatal("Huawei module is missing")
	}
	first := libdns.TXT{Name: "validation", Text: "first-challenge", TTL: time.Minute}
	second := libdns.TXT{Name: "validation", Text: "second-challenge", TTL: time.Minute}
	if _, err := provider.AppendRecords(t.Context(), "ingress.test.", []libdns.Record{first, second}); err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(recordSet.Records, []string{`"operator-value"`, `"first-challenge"`, `"second-challenge"`}) {
		t.Fatal("challenge values were not both preserved")
	}
	if _, err := provider.DeleteRecords(t.Context(), "ingress.test.", []libdns.Record{first, second}); err != nil {
		t.Fatal(err)
	}
	if !slices.Equal(recordSet.Records, []string{`"operator-value"`}) {
		t.Fatal("cleanup did not preserve the operator's TXT value")
	}
}
