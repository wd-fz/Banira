FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv
FROM python:3.13-alpine3.25@sha256:b47659d21a60135f52f162f9a9234784dcef99bdbaf6cd57c8486bfd0eddb29d AS python
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

# Resolve only the locked production graph. The two variants have the same
# application tree. PostgreSQL uses the supported psycopg implementation over
# the system libpq already required by the matching backup utilities.
FROM python AS dependencies
ARG POSTGRES_CLIENT_MAJOR
WORKDIR /build
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    set -eu; \
    set -- --no-install-package waitress --no-install-package psycopg-binary; \
    case "${POSTGRES_CLIENT_MAJOR:-}" in \
      '') set -- "$@" --no-install-package psycopg ;; \
      18) apk add --no-cache gcc musl-dev libpq-dev; set -- "$@" --extra postgres-runtime ;; \
      *) exit 2 ;; \
    esac; \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy uv sync --locked --no-dev --no-install-project \
      --system-certs --python /usr/local/bin/python "$@"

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
COPY specifications/hwf-v1.schema.json specifications/hwf-v2.schema.json specifications/ops-request-v1.schema.json specifications/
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

FROM python AS runtime
ARG POSTGRES_CLIENT_MAJOR
ENV PATH="/opt/venv/bin:$PATH"
RUN --mount=type=bind,from=archives,source=/verified,target=/verified \
    set -eu; \
    apk upgrade --no-cache; \
    apk add --no-cache libgcc tzdata; \
    if [ -n "${POSTGRES_CLIENT_MAJOR:-}" ]; then \
      test "$POSTGRES_CLIENT_MAJOR" = 18; \
      apk add --no-cache postgresql18-client; \
      pg_dump --version | grep -E 'PostgreSQL\) 18\.'; pg_restore --version | grep -E 'PostgreSQL\) 18\.'; \
    fi; \
    apk add --no-network --force-non-repository /verified/sqlite.apk; \
    python -m pip uninstall -y pip; \
    rm -rf /usr/local/lib/python3.13/ensurepip; \
    addgroup -S -g 10001 banira; \
    adduser -S -D -H -u 10001 -G banira banira; \
    adduser -S -D -H -u 10002 -G banira banira-res; \
    addgroup -S -g 10003 banira-ops; \
    adduser -S -D -H -u 10003 -G banira-ops banira-ops; \
    install -d -m 0700 -o banira-ops -g banira-ops /var/lib/banira-ops; \
    install -d -m 0750 -o banira -g banira /var/lib/banira /var/lib/banira/homeworks /var/lib/banira/homeworks/public; \
    install -d -m 0700 -o banira -g banira /var/lib/banira/private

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
RUN python -c 'import sqlite3, flask, wasmtime, banira, banira_ops; assert sqlite3.sqlite_version_info >= (3, 55, 0)' && \
    if [ -n "${POSTGRES_CLIENT_MAJOR:-}" ]; then python -c 'from psycopg import pq; assert pq.__impl__ == "c" and pq.version() >= 180000'; fi
