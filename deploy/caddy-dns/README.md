# Caddy DNS-01 image

This image extends the pinned standard Caddy image with Caddy modules for Cloudflare, Tencent Cloud DNSPod, Alibaba Cloud DNS and Huawei Cloud DNS. `sources.json` records the reviewed upstream tags, commits and licenses. The Caddy bootstrap uses the standard xcaddy inputs. The build compiles the checked-in Go module directly so that the transitive `go.mod` and `go.sum` stay fixed. Go verifies the module checksums and the build uses `-mod=readonly`.

```sh
go mod verify
CGO_ENABLED=0 GOTOOLCHAIN=local go build -mod=readonly -trimpath -buildvcs=false -ldflags='-s -w' -o caddy .
docker build -t banira-caddy-dns:local .
docker run --rm --network none banira-caddy-dns:local caddy list-modules
```

All provider modules use the libdns 1.1.1 interface selected by the locked module graph. The Huawei module is wrapped to preserve individual values in shared TXT record sets. Other TXT values and existing TTLs remain intact. The image uses each upstream provider's request signing code.

The host CLI validates and mounts a scoped credential file at runtime. The image, source archive and offline bundles omit DNS credentials and TLS private keys. Building the image does not require access to a DNS provider. Use the DNS CI job for the pinned image and simulated certificate tests.
