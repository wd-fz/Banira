FROM ghcr.io/astral-sh/uv:0.13.9 AS uv
FROM python:3.12-slim-bookworm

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
    if [ -n "$POSTGRES_CLIENT_MAJOR" ]; then \
      apt-get update; \
      apt-get install -y --no-install-recommends ca-certificates curl; \
      curl -fsSLo /usr/share/keyrings/postgresql.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc; \
      printf '%s\n' 'deb [signed-by=/usr/share/keyrings/postgresql.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main' > /etc/apt/sources.list.d/postgresql.list; \
      apt-get update; \
      apt-get install -y --no-install-recommends "postgresql-client-${POSTGRES_CLIENT_MAJOR}"; \
      rm -rf /var/lib/apt/lists/*; \
    fi; \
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
