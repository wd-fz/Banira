FROM ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d AS uv
FROM python:3.12-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ARG POSTGRES_CLIENT_MAJOR
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"
WORKDIR /opt/banira
COPY . .

ARG BANIRA_VERSION=development
ARG BANIRA_SOURCE_COMMIT
LABEL org.opencontainers.image.source="https://github.com/wd-fz/Banira" \
      org.opencontainers.image.revision="$BANIRA_SOURCE_COMMIT" \
      org.opencontainers.image.version="$BANIRA_VERSION" \
      org.opencontainers.image.licenses="AGPL-3.0"

RUN --mount=type=bind,from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    set -e; \
    export DEBIAN_FRONTEND=noninteractive; \
    apt-get update; \
    apt-get -y --no-install-recommends upgrade; \
    if [ -n "$POSTGRES_CLIENT_MAJOR" ]; then \
      test "$POSTGRES_CLIENT_MAJOR" = 18; \
      apt-get install -y --no-install-recommends ca-certificates curl; \
      curl -fsSLo /usr/share/keyrings/postgresql.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc; \
      echo '0144068502a1eddd2a0280ede10ef607d1ec592ce819940991203941564e8e76  /usr/share/keyrings/postgresql.asc' | sha256sum -c -; \
      printf '%s\n' 'deb [signed-by=/usr/share/keyrings/postgresql.asc] https://apt.postgresql.org/pub/repos/apt trixie-pgdg main' > /etc/apt/sources.list.d/postgresql.list; \
      apt-get update; \
      apt-get install -y --no-install-recommends "postgresql-client-${POSTGRES_CLIENT_MAJOR}"; \
      apt-get purge -y --auto-remove curl; \
    fi; \
    rm -rf /var/lib/apt/lists/*; \
    python -m pip uninstall -y pip; \
    rm -rf /usr/local/lib/python3.12/ensurepip; \
    chmod -R a+rX /opt/banira && \
    test -s backend/ops_wsgi.py && test -s backend/banira_ops/auth.py && \
    test -s frontend/dist/index.html && test -s frontend/dist-ops/index.html && \
    test -s sdk/dist/banira.js && test -s runtime/python-3.12.0.wasm && \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy uv sync --project backend --locked --no-dev --no-install-project --system-certs --python /usr/local/bin/python && \
    groupadd --gid 10001 banira && \
    useradd --uid 10001 --gid 10001 --no-create-home banira && \
    useradd --uid 10002 --gid 10001 --no-create-home banira-res && \
    groupadd --gid 10003 banira-ops && \
    useradd --uid 10003 --gid 10003 --no-create-home banira-ops && \
    install -d -m 0700 -o banira-ops -g banira-ops /var/lib/banira-ops && \
    install -d -m 0750 -o banira -g banira /var/lib/banira /var/lib/banira/homeworks /var/lib/banira/homeworks/public && \
    install -d -m 0700 -o banira -g banira /var/lib/banira/private

# Pinned Debian archive packages. Verify before dpkg, never enable a rolling APT source.
# The snapshot file identifier is only a fallback locator, never a trust anchor.
RUN python - <<'PYTHON'
import hashlib
import pathlib
import subprocess
import tempfile
import urllib.error
import urllib.request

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
    with tempfile.TemporaryDirectory() as directory:
        deb = pathlib.Path(directory) / package
        deb.write_bytes(data)
        subprocess.run(["dpkg", "-i", str(deb)], check=True)
    break
else:
    raise SystemExit("SQLite package unavailable")
PYTHON
RUN python -c 'import sqlite3; assert sqlite3.sqlite_version_info >= (3, 55, 0), sqlite3.sqlite_version'

WORKDIR /opt/banira/backend
USER 10001:10001
