package main

import (
	"fmt"
	"os"

	_ "github.com/caddy-dns/alidns"
	_ "github.com/caddy-dns/cloudflare"
	_ "github.com/caddy-dns/huaweicloud"
	_ "github.com/caddy-dns/tencentcloud"
	caddycmd "github.com/caddyserver/caddy/v2/cmd"
	_ "github.com/caddyserver/caddy/v2/modules/standard"
)

func main() {
	if len(os.Args) > 1 && os.Args[1] == "banira-dns-probe" {
		if len(os.Args) < 5 || len(os.Args) > 6 {
			fmt.Fprintln(os.Stderr, "expected provider, credential file and one or two zones")
			os.Exit(2)
		}
		if err := readZone(os.Args[2], os.Args[3], os.Args[4:]); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(3)
		}
		return
	}
	caddycmd.Main()
}
