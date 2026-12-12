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
    python -c 'import sqlite3; assert sqlite3.sqlite_version_info >= (3, 46, 1), sqlite3.sqlite_version'; \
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

WORKDIR /opt/banira/backend
USER 10001:10001
