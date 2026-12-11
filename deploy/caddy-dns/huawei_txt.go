package main

import (
	"context"
	"errors"
	"slices"
	"strconv"
	"strings"
	"sync"

	huaweicaddy "github.com/caddy-dns/huaweicloud"
	"github.com/caddyserver/caddy/v2"
	"github.com/libdns/huaweicloud"
	"github.com/libdns/libdns"
)

var huaweiRecords sync.Mutex

// Huawei publishes TXT values in a record set. Keep values installed by other challenges.
type huaweiTXT struct {
	*huaweicaddy.Provider
	client *huaweicloud.Client
}

func init() { caddy.RegisterModule(huaweiTXT{}) }

func (huaweiTXT) CaddyModule() caddy.ModuleInfo {
	return caddy.ModuleInfo{
		ID: "dns.providers.banira_huaweicloud",
		New: func() caddy.Module {
			return &huaweiTXT{Provider: &huaweicaddy.Provider{Provider: new(huaweicloud.Provider)}}
		},
	}
}

func (provider *huaweiTXT) Provision(ctx caddy.Context) error {
	if err := provider.Provider.Provision(ctx); err != nil {
		return errors.New("invalid Huawei Cloud credentials")
	}
	provider.client = huaweicloud.NewClient(provider.AccessKeyId, provider.SecretAccessKey, provider.RegionId)
	return nil
}

func (provider *huaweiTXT) AppendRecords(ctx context.Context, zone string, records []libdns.Record) ([]libdns.Record, error) {
	return provider.change(ctx, zone, records, true)
}

func (provider *huaweiTXT) DeleteRecords(ctx context.Context, zone string, records []libdns.Record) ([]libdns.Record, error) {
	return provider.change(ctx, zone, records, false)
}

func (provider *huaweiTXT) change(ctx context.Context, zone string, records []libdns.Record, adding bool) ([]libdns.Record, error) {
	huaweiRecords.Lock()
	defer huaweiRecords.Unlock()
	var finished []libdns.Record
	for _, record := range records {
		value := record.RR()
		if value.Type != "TXT" || value.Data == "" {
			return finished, errors.New("ACME provider accepts only non-empty TXT records")
		}
		absolute := libdns.AbsoluteName(value.Name, zone)
		sets, err := provider.client.GetRecords(ctx, zone)
		if err != nil {
			return finished, errors.New("Huawei Cloud TXT lookup failed")
		}
		var current *huaweicloud.RecordSet
		for _, set := range sets {
			if set.Type == "TXT" && strings.EqualFold(set.Name, absolute) {
				if current != nil {
					return finished, errors.New("ambiguous Huawei Cloud TXT record sets")
				}
				copy := set
				current = &copy
			}
		}
		if err := provider.apply(ctx, zone, absolute, value, current, adding); err != nil {
			return finished, err
		}
		finished = append(finished, record)
	}
	return finished, nil
}

func (provider *huaweiTXT) apply(ctx context.Context, zone, name string, value libdns.RR, current *huaweicloud.RecordSet, adding bool) error {
	quoted := strconv.Quote(value.Data)
	if current == nil {
		if adding {
			_, err := provider.client.AppendRecord(ctx, zone, huaweicloud.RecordSet{
				Name: name, Type: "TXT", Ttl: max(1, int32(value.TTL.Seconds())), Records: []string{quoted},
			})
			if err != nil {
				return errors.New("Huawei Cloud TXT creation failed")
			}
		}
		return nil
	}
	matches := func(text string) bool { return text == value.Data || text == quoted }
	hasValue := slices.ContainsFunc(current.Records, matches)
	if hasValue == adding {
		return nil
	}
	var err error
	if adding {
		current.Records = append(current.Records, quoted)
		_, err = provider.client.UpdateRecord(ctx, zone, *current)
	} else {
		current.Records = slices.DeleteFunc(current.Records, matches)
		if len(current.Records) > 0 {
			_, err = provider.client.UpdateRecord(ctx, zone, *current)
		} else {
			_, err = provider.client.DeleteRecord(ctx, zone, current.Id)
		}
	}
	if err != nil {
		return errors.New("Huawei Cloud TXT update failed")
	}
	return nil
}
