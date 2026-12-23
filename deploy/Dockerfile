FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv
FROM python:3.15-alpine3.25@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b AS python
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# Install only the locked production dependencies.
FROM python AS dependencies
WORKDIR /build
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy uv sync --locked --no-dev --no-install-project \
      --system-certs --python /usr/local/bin/python --no-install-package waitress

# Install only the signed SQLite package at the audited version. Never enable
# the rolling edge repository for dependency resolution in the runtime.
FROM python AS archives
WORKDIR /verified
RUN python - <<'PYTHON'
import hashlib
import pathlib
import subprocess
import urllib.request

arch = subprocess.check_output(["apk", "--print-arch"], text=True).strip()
digest = {
    "x86_64": "fe362008f747976163fef057d47ae5560836abb8c4baa742f7447b3053f496d3",
    "aarch64": "47956ca05a5c48405bfc65f12f7354ccc13e2eebc0410c350cc92ffc10fd1ba1",
}[arch]
for mirror in ("dl-cdn.alpinelinux.org", "dl-2.alpinelinux.org"):
    url = f"https://{mirror}/alpine/edge/main/{arch}/sqlite-libs-3.55.0-r0.apk"
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(2 * 1024 * 1024)
    except OSError:
        continue
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit("SQLite package checksum mismatch")
    pathlib.Path("sqlite.apk").write_bytes(data)
    subprocess.run(["apk", "verify", "sqlite.apk"], check=True)
    break
else:
    raise SystemExit("SQLite package unavailable")
PYTHON

# This allowlist is independent of the release source archive. Normalize
# source permissions here so chmod never duplicates the asset layer at runtime.
FROM python AS assets
WORKDIR /opt/banira
COPY LICENSE ./
COPY backend/wsgi.py backend/resource_wsgi.py backend/ops_wsgi.py backend/banira_update_protocol.py backend/
COPY backend/banira/ backend/banira/
COPY backend/banira_ops/ backend/banira_ops/
COPY backend/migrations/ backend/migrations/
COPY scripts/manage.py scripts/
COPY examples/native-hwf.json examples/
COPY specifications/openapi.json specifications/hwf-v1.schema.json specifications/hwf-v2.schema.json specifications/ops-request-v1.schema.json specifications/
COPY frontend/dist/ frontend/dist/
COPY frontend/dist-ops/ frontend/dist-ops/
COPY sdk/dist/banira.js sdk/dist/
COPY runtime/ runtime/
RUN --mount=type=bind,target=/context \
    set -eu; \
    if [ -f /context/release-version ]; then cp /context/release-version .; fi; \
    test -s backend/banira/operations_capabilities.json; test -s backend/banira_ops/auth.py; \
    test -s frontend/dist/index.html; test -s frontend/dist-ops/index.html; \
    test -s sdk/dist/banira.js; test -s runtime/python-3.12.0.wasm; \
    test -z "$(find . -type l -print -quit)"; \
    chmod -R a+rX,go-w /opt/banira

FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e AS busybox-packages
COPY deploy/caddy-dns/busybox.sh /tmp/busybox.sh
RUN sh /tmp/busybox.sh

FROM python AS runtime
ENV PATH="/opt/venv/bin:$PATH"
RUN --mount=type=bind,from=archives,source=/verified,target=/verified \
    set -eu; \
    apk upgrade --no-cache; \
    apk add --no-cache libgcc libstdc++ tzdata; \
    apk add --no-network --force-non-repository /verified/sqlite.apk; \
    python -m pip uninstall -y pip; \
    python -c 'import pathlib, shutil, sysconfig; shutil.rmtree(pathlib.Path(sysconfig.get_path("stdlib")) / "ensurepip")'; \
    addgroup -S -g 10001 banira; \
    adduser -S -D -H -u 10001 -G banira banira; \
    adduser -S -D -H -u 10002 -G banira banira-res; \
    addgroup -S -g 10003 banira-ops; \
    adduser -S -D -H -u 10003 -G banira-ops banira-ops; \
    install -d -m 0700 -o banira-ops -g banira-ops /var/lib/banira-ops; \
    install -d -m 0750 -o banira -g banira /var/lib/banira /var/lib/banira/homeworks /var/lib/banira/homeworks/public; \
    install -d -m 0700 -o banira -g banira /var/lib/banira/private

# Accept the local build key only for the three verified packages.
RUN --mount=type=bind,from=busybox-packages,source=/verified,target=/fix \
    set -eu; \
    if [ -f /fix/busybox-1.38.0-r13.apk ]; then \
        apk --keys-dir /fix/keys add --no-network --force-non-repository /fix/*.apk; \
    fi; \
    apk info -e 'busybox>=1.38.0-r13' 'busybox-binsh>=1.38.0-r13' 'ssl_client>=1.38.0-r13'

# The official interpreter includes an optional GUI module without Tk.
# Only omit this exact unowned extension if both known GUI libraries are absent.
RUN python - <<'PYTHON'
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sysconfig

for path in Path(sysconfig.get_config_var("DESTSHARED")).glob("_tkinter.*.so"):
    result = subprocess.run(["ldd", str(path)], capture_output=True, text=True,
                            env=dict(os.environ, LD_PRELOAD=sysconfig.get_config_var("INSTSONAME")))
    missing = set(re.findall(r"Error loading shared library ([^:]+):", result.stderr))
    if not result.returncode and not missing:
        continue
    if missing != {"libtk8.6.so", "libtcl8.6.so"} or path.is_symlink():
        raise SystemExit("Unexpected CPython extension linkage")
    owner = subprocess.run(["apk", "info", "--who-owns", str(path)], capture_output=True, text=True)
    if owner.returncode != 1 or "Could not find owner package" not in owner.stderr:
        raise SystemExit("Cannot prove the optional extension is outside apk")
    print("Omitting unlinked GUI extension", path.name, hashlib.sha256(path.read_bytes()).hexdigest(), sorted(missing))
    path.unlink()
PYTHON

COPY --from=dependencies /opt/venv /opt/venv
COPY --from=assets /opt/banira /opt/banira
ARG BANIRA_VERSION=development
ARG BANIRA_SOURCE_COMMIT
LABEL org.opencontainers.image.source="https://github.com/wd-fz/Banira" \
      org.opencontainers.image.revision="$BANIRA_SOURCE_COMMIT" \
      org.opencontainers.image.version="$BANIRA_VERSION" \
      org.opencontainers.image.licenses="AGPL-3.0"
WORKDIR /opt/banira/backend
USER 10001:10001
RUN python -c 'import sqlite3, flask, wasmtime, banira, banira_ops; assert sqlite3.sqlite_version_info >= (3, 55, 0)'
RUN python -c 'from importlib.util import find_spec; assert all(find_spec(name) is None for name in ("pip", "ensurepip"))'
