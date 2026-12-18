#!/bin/sh
# Use the signed stable packages whenever the native mirror has caught up.
set -eu
mkdir -p /verified/keys
apk upgrade --no-cache
if apk info -e 'busybox>=1.38.0-r13'; then exit 0; fi

# Alpine 3.25 stable aports for 1.38.0-r13. abuild verifies the upstream
# tarball and every patch against the recipe's SHA-512 checksums.
commit=4d62dac8d4f41291a4424ce7bc29773a53d72336
apk add --no-cache abuild build-base git curl perl linux-headers openssl-dev utmps-dev utmps-static zip
curl -fsSL --retry 3 "https://codeload.github.com/alpinelinux/aports/tar.gz/$commit" -o /tmp/aports.tgz
echo 'b8ca50e5710ec01a9fa0086fc61bce0c2893ee9b02f3466d515a29b63a5c55d9  /tmp/aports.tgz' | sha256sum -c -
adduser -D -G abuild builder
cd /home/builder
tar xzf /tmp/aports.tgz --strip-components=1 "aports-$commit/main/busybox"
mkdir distfiles
curl -fsSL --retry 3 https://busybox.net/downloads/busybox-1.38.0.tar.bz2 -o distfiles/busybox-1.38.0.tar.bz2
chown -R builder:abuild main distfiles
su builder -c 'abuild-keygen -an'
cp .config/abuild/*.rsa.pub /verified/keys/
cp /verified/keys/* /etc/apk/keys/
su builder -c 'cd main/busybox && abuild -s /home/builder/distfiles -P /home/builder/packages'
rm -rf .config/abuild
for name in busybox busybox-binsh ssl_client; do
    cp "packages/main/$(apk --print-arch)/$name-1.38.0-r13.apk" /verified/
done
apk verify /verified/*.apk
