import os
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]


def origin(value: str, name: str) -> str:
    error = f"{name} must be an HTTP(S) origin"
    try:
        parsed = urlsplit(value)
        port = parsed.port
        host = parsed.hostname
    except ValueError as exc:
        raise RuntimeError(error) from exc
    if (
        parsed.scheme not in ("http", "https")
        or not host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or any(char.isspace() or ord(char) < 32 for char in value)
        or any(char in value for char in "?#\\")
        or parsed.netloc.endswith(":")
        or port == 0
    ):
        raise RuntimeError(error)
    host = host.rstrip(".")
    if not host:
        raise RuntimeError(error)
    authority = f"[{host}]" if ":" in host else host
    if port is not None and port != (443 if parsed.scheme == "https" else 80):
        authority += f":{port}"
    return f"{parsed.scheme}://{authority}"


def postgres_url(value):
    """Accepts the URL forms people copy from PostgreSQL docs and hosts, and selects the psycopg driver."""
    scheme, separator, rest = value.partition("://")
    if not separator or scheme not in ("postgres", "postgresql", "postgresql+psycopg"):
        raise RuntimeError("BANIRA_DATABASE_URL must be a PostgreSQL URL such as postgresql://user@host/banira")
    return "postgresql+psycopg://" + rest


def resource_key(settings):
    value = settings.get("RESOURCE_KEY") or os.getenv("BANIRA_RESOURCE_KEY")
    if not value and not settings["PRODUCTION"]:
        source = settings.get("SECRET_KEY") or os.getenv("BANIRA_SECRET_KEY")
        if source:
            value = sha256(("banira-resource:" + source).encode()).hexdigest()
    if not isinstance(value, str) or len(value) < 32:
        raise RuntimeError("Set BANIRA_RESOURCE_KEY to at least 32 random characters")
    return value


def resource_settings(overrides=None):
    given = overrides or {}
    settings = {
        "PRODUCTION": os.getenv("BANIRA_ENV") == "production",
        "APP_ORIGIN": os.getenv("BANIRA_APP_ORIGIN", "http://localhost:3000"),
        "RESOURCE_ORIGIN": os.getenv("BANIRA_RESOURCE_ORIGIN", "http://127.0.0.1:5001"),
        "PROXY_HOPS": int(os.getenv("BANIRA_PROXY_HOPS", "0")),
        "RESOURCE_TTL": 7200,
        "SDK_FILE": ROOT / "sdk" / "dist" / "banira.js",
        "UI_DIR": ROOT / "frontend" / "dist",
    }
    settings.update({name: given[name] for name in settings if name in given})
    settings["RESOURCE_KEY"] = resource_key({**given, **settings})
    data_dir = Path(given.get("DATA_DIR", os.getenv("BANIRA_DATA_DIR", str(ROOT / "data"))))
    settings["PUBLIC_DIR"] = Path(
        given.get("PUBLIC_DIR", os.getenv("BANIRA_PUBLIC_DIR", str(data_dir / "homeworks" / "public")))
    )
    settings["APP_ORIGIN"] = origin(settings["APP_ORIGIN"], "BANIRA_APP_ORIGIN")
    settings["RESOURCE_ORIGIN"] = origin(settings["RESOURCE_ORIGIN"], "BANIRA_RESOURCE_ORIGIN")
    return settings


def config(overrides=None):
    data = Path(os.getenv("BANIRA_DATA_DIR", str(ROOT / "data"))).resolve()
    settings = {
        "SECRET_KEY": os.getenv("BANIRA_SECRET_KEY"),
        "APP_ORIGIN": os.getenv("BANIRA_APP_ORIGIN", "http://localhost:3000"),
        "RESOURCE_ORIGIN": os.getenv("BANIRA_RESOURCE_ORIGIN", "http://127.0.0.1:5001"),
        "DATA_DIR": data,
        "DATABASE": Path(os.getenv("BANIRA_DATABASE", str(data / "db.sqlite3"))),
        # Set to use PostgreSQL instead of the SQLite file, e.g. postgresql://banira@localhost/banira
        "DATABASE_URL": os.getenv("BANIRA_DATABASE_URL") or None,
        # Where pg_dump and pg_restore of the server's version are, when not the first on PATH.
        "MANAGED_BACKUP_KEY_FILE": os.getenv("BANIRA_MANAGED_BACKUP_KEY_FILE"),
        "PG_BIN": os.getenv("BANIRA_PG_BIN") or None,
        "UI_DIR": ROOT / "frontend" / "dist",
        "SDK_FILE": ROOT / "sdk" / "dist" / "banira.js",
        "PRODUCTION": os.getenv("BANIRA_ENV") == "production",
        "PROXY_HOPS": int(os.getenv("BANIRA_PROXY_HOPS", "0")),
        "SCHOOL_ZONE": os.getenv("BANIRA_TIME_ZONE", "Asia/Shanghai"),
        "SESSION_HOURS": 12,
        "RESOURCE_TTL": 7200,
        "MAX_JSON_BYTES": 2 * 1024 * 1024,
        "MAX_ZIP_BYTES": 20 * 1024 * 1024,
        "MAX_EXPANDED_BYTES": 50 * 1024 * 1024,
        "MAX_ZIP_FILES": 500,
        "MAX_QUESTIONS": 200,
        "MAX_CSV_BYTES": 512 * 1024,
        "MAX_CSV_ROWS": 500,
        "MAX_AVATAR_BYTES": 3 * 1024 * 1024,
        "MAX_ANSWER_CHARS": 20_000,
        # Programming questions' test cases run in this sandboxed CPython (see sandbox.py).
        "PYTHON_WASM": Path(os.getenv("BANIRA_PYTHON_WASM", str(ROOT / "runtime" / "python-3.12.0.wasm"))),
        "PYTHON_TIMEOUT": float(os.getenv("BANIRA_PYTHON_TIMEOUT", "2")),
        "PYTHON_MEMORY_MB": int(os.getenv("BANIRA_PYTHON_MEMORY_MB", "64")),
        "PYTHON_OUTPUT_LIMIT": 64 * 1024,
        "JUDGE_SECONDS": min(110, max(2, float(os.getenv("BANIRA_JUDGE_SECONDS", "60")))),
        "JUDGE_PENDING_PER_STUDENT": max(1, int(os.getenv("BANIRA_JUDGE_PENDING_PER_STUDENT", "6"))),
        "BUSY_TIMEOUT_MS": 15_000,
        "LOGIN_ATTEMPTS": max(1, min(10000, int(os.getenv("BANIRA_LOGIN_ATTEMPTS", "8")))),
        "LOGIN_IP_ATTEMPTS": max(1, min(10000, int(os.getenv("BANIRA_LOGIN_IP_ATTEMPTS", "300")))),
        "LOGIN_ACCOUNT_ATTEMPTS": max(1, min(10000, int(os.getenv("BANIRA_LOGIN_ACCOUNT_ATTEMPTS", "40")))),
        "REAUTH_ATTEMPTS": max(1, min(10000, int(os.getenv("BANIRA_REAUTH_ATTEMPTS", "20")))),
        "LOG_LEVEL": os.getenv("BANIRA_LOG_LEVEL", "INFO"),
        "AUDIT_RETENTION_DAYS": int(os.getenv("BANIRA_AUDIT_RETENTION_DAYS", "180")),
        "AI_BASE_URL": os.getenv("BANIRA_AI_BASE_URL", ""),
        "AI_ALLOWED_HOSTS": os.getenv("BANIRA_AI_ALLOWED_HOSTS", ""),
        "AI_LOCAL": os.getenv("BANIRA_AI_LOCAL") == "1",
        "AI_MODEL": os.getenv("BANIRA_AI_MODEL", ""),
        "AI_API_KEY": os.getenv("BANIRA_AI_API_KEY", ""),
        "AI_STUDENT_APPROVED": os.getenv("BANIRA_AI_STUDENT_APPROVED") == "1",
        "AI_MODERATION_MODEL": os.getenv("BANIRA_AI_MODERATION_MODEL", "").strip(),
        "AI_DAILY_PER_USER": max(1, int(os.getenv("BANIRA_AI_DAILY_PER_USER", "12"))),
        "AI_MONTHLY_REQUESTS": max(1, int(os.getenv("BANIRA_AI_MONTHLY_REQUESTS", "1000"))),
        "AI_PENDING_LIMIT": max(1, int(os.getenv("BANIRA_AI_PENDING_LIMIT", "3"))),
        "AI_RETENTION_HOURS": max(1, min(168, int(os.getenv("BANIRA_AI_RETENTION_HOURS", "24")))),
        "AI_MAX_OUTPUT_TOKENS": max(256, min(8000, int(os.getenv("BANIRA_AI_MAX_OUTPUT_TOKENS", "2500")))),
        "AI_TIMEOUT_SECONDS": max(2, min(30, int(os.getenv("BANIRA_AI_TIMEOUT_SECONDS", "20")))),
        "WEBDAV_URL": os.getenv("BANIRA_WEBDAV_URL"),
        "WEBDAV_HOSTS": os.getenv("BANIRA_WEBDAV_HOSTS", ""),
        "WEBDAV_IPS": os.getenv("BANIRA_WEBDAV_IPS", ""),
        "WEBDAV_ROOT": os.getenv("BANIRA_WEBDAV_ROOT", ""),
        "WEBDAV_USERNAME": os.getenv("BANIRA_WEBDAV_USERNAME"),
        "WEBDAV_PASSWORD": os.getenv("BANIRA_WEBDAV_PASSWORD"),
        "WEBDAV_CA": os.getenv("BANIRA_WEBDAV_CA"),
    }
    settings.update(overrides or {})
    if not isinstance(settings["SECRET_KEY"], str) or len(settings["SECRET_KEY"]) < 32:
        raise RuntimeError("Set BANIRA_SECRET_KEY to at least 32 random characters")
    settings["APP_ORIGIN"] = origin(settings["APP_ORIGIN"], "BANIRA_APP_ORIGIN")
    settings["RESOURCE_ORIGIN"] = origin(settings["RESOURCE_ORIGIN"], "BANIRA_RESOURCE_ORIGIN")
    main = urlsplit(settings["APP_ORIGIN"])
    resource = urlsplit(settings["RESOURCE_ORIGIN"])
    if main.hostname == resource.hostname:
        raise RuntimeError("Banira and untrusted homework resources require different hostnames")
    if settings["PRODUCTION"] and (main.scheme != "https" or resource.scheme != "https"):
        raise RuntimeError("Production origins require HTTPS")
    settings["RESOURCE_KEY"] = resource_key(settings)
    settings["ZONE"] = ZoneInfo(settings["SCHOOL_ZONE"])
    settings["DATA_DIR"] = Path(settings["DATA_DIR"]).resolve()
    settings["MANAGED_BACKUP_DIR"] = Path(
        os.getenv("BANIRA_MANAGED_BACKUP_DIR") or settings["DATA_DIR"] / "private" / "backups"
    ).resolve()
    settings["DATABASE"] = Path(settings["DATABASE"]).resolve()
    settings["DATA_DIR"].mkdir(parents=True, exist_ok=True)
    if url := settings["DATABASE_URL"]:
        settings["SQLALCHEMY_DATABASE_URI"] = postgres_url(url)
        settings["DATABASE_KIND"] = "postgresql"
        settings["SQLALCHEMY_ENGINE_OPTIONS"] = {"hide_parameters": True, "pool_pre_ping": True}
    else:
        settings["DATABASE"].parent.mkdir(parents=True, exist_ok=True)
        settings.setdefault("SQLALCHEMY_DATABASE_URI", "sqlite:///" + settings["DATABASE"].as_posix())
        settings["DATABASE_KIND"] = "sqlite"
        settings["SQLALCHEMY_ENGINE_OPTIONS"] = {"hide_parameters": True}
    settings["MAX_CONTENT_LENGTH"] = settings["MAX_ZIP_BYTES"] + settings["MAX_JSON_BYTES"] + 64 * 1024
    settings["MAX_FORM_MEMORY_SIZE"] = 256 * 1024
    settings["MAX_FORM_PARTS"] = 10
    settings["SESSION_COOKIE_NAME"] = "__Host-banira_session" if main.scheme == "https" else "banira_session"
    settings["SESSION_COOKIE_PATH"] = "/"
    settings["SESSION_COOKIE_SECURE"] = main.scheme == "https"
    settings["SESSION_COOKIE_HTTPONLY"] = True
    settings["SESSION_COOKIE_SAMESITE"] = "Lax"
    settings["SESSION_COOKIE_DOMAIN"] = None
    settings["WTF_CSRF_HEADERS"] = ["X-CSRF-Token"]
    # Mutations verify Origin and a CSRF token. Banira intentionally omits Referer.
    settings["WTF_CSRF_SSL_STRICT"] = False
    settings["TRUSTED_HOSTS"] = [main.hostname]
    return settings
