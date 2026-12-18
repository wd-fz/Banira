# Only keep the upstream default page and configuration. Both Banira proxy
# variants use the binary built by CI with the committed Go module lock.
FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS defaults
FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e AS busybox-packages
COPY busybox.sh /tmp/busybox.sh
RUN sh /tmp/busybox.sh

FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e
RUN apk upgrade --no-cache && apk add --no-cache ca-certificates mailcap \
    && mkdir -p /config/caddy /data/caddy && chmod 1777 /config/caddy /data/caddy
# Accept the local build key only for the three verified packages.
RUN --mount=type=bind,from=busybox-packages,source=/verified,target=/fix \
    set -eu; \
    if [ -f /fix/busybox-1.38.0-r13.apk ]; then \
        apk --keys-dir /fix/keys add --no-network --force-non-repository /fix/*.apk; \
    fi; \
    apk info -e 'busybox>=1.38.0-r13' 'busybox-binsh>=1.38.0-r13' 'ssl_client>=1.38.0-r13'

COPY --from=defaults /etc/caddy /etc/caddy
COPY --from=defaults /usr/share/caddy /usr/share/caddy
COPY --chmod=0755 caddy /usr/bin/caddy
ENV XDG_CONFIG_HOME=/config XDG_DATA_HOME=/data
LABEL org.opencontainers.image.source="https://github.com/wd-fz/Banira" \
      org.opencontainers.image.description="Banira Caddy with four pinned DNS providers" \
      org.opencontainers.image.licenses="Apache-2.0"
EXPOSE 80 443 443/udp 2019
WORKDIR /srv
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
