FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS python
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
      18) ;; \
      *) exit 2 ;; \
    esac; \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy uv sync --locked --no-dev --no-install-project \
      --system-certs --python /usr/local/bin/python "$@"

# Verify downloads before the runtime stage. No rolling APT repository.
FROM python AS archives
ARG POSTGRES_CLIENT_MAJOR
WORKDIR /verified
RUN python - <<'PYTHON'
import hashlib
import os
import pathlib
import subprocess
import urllib.error
import urllib.request

if os.getenv("POSTGRES_CLIENT_MAJOR"):
    with urllib.request.urlopen("https://www.postgresql.org/media/keys/ACCC4CF8.asc", timeout=60) as reply:
        key = reply.read(65536)
    if hashlib.sha256(key).hexdigest() != "0144068502a1eddd2a0280ede10ef607d1ec592ce819940991203941564e8e76":
        raise SystemExit("PostgreSQL signing key mismatch")
    pathlib.Path("postgresql.asc").write_bytes(key)
arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
digest, snapshot = {
    "amd64": ("ffc824ffcf0031d997987da0fcca9991bf0e58b650e96f7f1625bef18d1ebfb0", "3497aa47974951a3d9385beb9bd7f4559a13a4f5"),
    "arm64": ("3c075144b1c8826fc73139fa69d2ed1f85d592d6fafc508d89a85bd157866d11", "3b7ea08c121a1dd079ebb5e8ee6729fbdbf6a2ad"),
}[arch]
package = f"libsqlite3-0_3.55.0-1_{arch}.deb"
for url in (f"https://deb.debian.org/debian/pool/main/s/sqlite3/{package}",
            f"https://snapshot.debian.org/file/{snapshot}"):
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(2 * 1024 * 1024)
    except (OSError, urllib.error.URLError):
        continue
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit("SQLite package checksum mismatch")
    pathlib.Path("sqlite.deb").write_bytes(data)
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
    export DEBIAN_FRONTEND=noninteractive; \
    apt-get update; \
    apt-get -y --no-install-recommends upgrade; \
    if [ -n "${POSTGRES_CLIENT_MAJOR:-}" ]; then \
      test "$POSTGRES_CLIENT_MAJOR" = 18; \
      printf '%s\n' 'deb [signed-by=/verified/postgresql.asc] https://apt.postgresql.org/pub/repos/apt trixie-pgdg main' > /etc/apt/sources.list.d/postgresql.list; \
      printf '%s\n' 'Package: postgresql-client-18 postgresql-client-common libpq5' 'Pin: origin apt.postgresql.org' 'Pin-Priority: 500' '' \
        'Package: *' 'Pin: origin apt.postgresql.org' 'Pin-Priority: -1' > /etc/apt/preferences.d/pgdg; \
      apt-get update; \
      apt-get install -y --no-install-recommends postgresql-client-18; \
      rm /etc/apt/sources.list.d/postgresql.list /etc/apt/preferences.d/pgdg; \
      pg_dump --version | grep -E 'PostgreSQL\) 18\.'; pg_restore --version | grep -E 'PostgreSQL\) 18\.'; \
    fi; \
    dpkg -i /verified/sqlite.deb; \
    apt-get check; \
    rm -rf /var/lib/apt/lists/*; \
    python -m pip uninstall -y pip; \
    rm -rf /usr/local/lib/python3.12/ensurepip; \
    groupadd --gid 10001 banira; \
    useradd --uid 10001 --gid 10001 --no-create-home banira; \
    useradd --uid 10002 --gid 10001 --no-create-home banira-res; \
    groupadd --gid 10003 banira-ops; \
    useradd --uid 10003 --gid 10003 --no-create-home banira-ops; \
    install -d -m 0700 -o banira-ops -g banira-ops /var/lib/banira-ops; \
    install -d -m 0750 -o banira -g banira /var/lib/banira /var/lib/banira/homeworks /var/lib/banira/homeworks/public; \
    install -d -m 0700 -o banira -g banira /var/lib/banira/private

# The pinned slim image ships an unusable optional CPython GUI extension.
# Keep working builds intact. Never remove a dpkg file or tolerate another
# missing dependency. Runtime checks still require every shipped ELF to link.
RUN python - <<'PYTHON'
import hashlib
from pathlib import Path
import subprocess

for path in Path("/usr/local/lib/python3.12/lib-dynload").glob("_tkinter.*.so"):
    output = subprocess.check_output(["ldd", str(path)], text=True)
    missing = {line.split()[0] for line in output.splitlines() if "not found" in line}
    if not missing:
        continue
    if missing != {"libtk8.6.so", "libtcl8.6.so"} or path.is_symlink():
        raise SystemExit("Unexpected CPython extension linkage")
    if subprocess.run(["dpkg-query", "--search", str(path)], capture_output=True).returncode != 1:
        raise SystemExit("Cannot prove the optional extension is outside dpkg")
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
    if [ -n "${POSTGRES_CLIENT_MAJOR:-}" ]; then python -c 'from psycopg import pq; assert pq.version() >= 180000'; fi
