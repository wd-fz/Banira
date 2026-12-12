# The release job builds ./caddy from the committed Go module with -mod=readonly.
FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
RUN apk upgrade --no-cache
COPY --chmod=0755 caddy /usr/bin/caddy
LABEL org.opencontainers.image.source="https://github.com/wd-fz/Banira" \
      org.opencontainers.image.description="Banira Caddy with four pinned DNS providers"
