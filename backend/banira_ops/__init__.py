"""Independent HTTPS control plane for Banira Operations."""

import json
import os
import re
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from cryptography.fernet import Fernet
from flask import Flask, abort, g, jsonify, request, send_from_directory

from banira.config import origin as validated_origin

HEX_ID = re.compile(r"[0-9a-f]{32}")
ROLES = ("viewer", "operator", "owner")
SCHEMA = """
CREATE TABLE IF NOT EXISTS session (
    token TEXT PRIMARY KEY, actor TEXT NOT NULL, generation TEXT NOT NULL,
    expires INTEGER NOT NULL, fresh_until INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS pending (
    token TEXT PRIMARY KEY, actor TEXT NOT NULL, generation TEXT NOT NULL,
    session TEXT, expires INTEGER NOT NULL, mode TEXT NOT NULL, challenge TEXT
);
CREATE TABLE IF NOT EXISTS factor (
    actor TEXT NOT NULL, generation TEXT NOT NULL, method TEXT NOT NULL,
    credential TEXT NOT NULL, secret TEXT NOT NULL, counter INTEGER NOT NULL,
    PRIMARY KEY (actor, generation, method, credential)
);
CREATE TABLE IF NOT EXISTS rate (
    id TEXT PRIMARY KEY, expires INTEGER NOT NULL, attempts INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL,
    actor TEXT, event TEXT NOT NULL, result TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS business_audit (
    id TEXT PRIMARY KEY, at INTEGER NOT NULL, actor TEXT NOT NULL, teacher TEXT,
    method TEXT NOT NULL, path TEXT NOT NULL, reason TEXT NOT NULL,
    status INTEGER, changes INTEGER
);
CREATE INDEX IF NOT EXISTS business_audit_at ON business_audit (at);
CREATE TABLE IF NOT EXISTS keyring (
    name TEXT PRIMARY KEY, secret TEXT NOT NULL
);
"""


class OpsError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def store():
    if "ops_db" not in g:
        from flask import current_app

        db = sqlite3.connect(current_app.config["OPS_DATABASE"], timeout=3)
        db.row_factory = sqlite3.Row
        g.ops_db = db
    return g.ops_db


def strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def read_control():
    from flask import current_app

    try:
        path = Path(current_app.config["OPS_CONTROL"])
        file = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(file, "rb") as stream:
            raw = stream.read(256 * 1024 + 1)
        if len(raw) > 256 * 1024:
            raise ValueError("configuration limit")
        document = json.loads(raw, object_pairs_hook=strict_object)
        if document["schemaVersion"] != 1 or document["instanceId"] != current_app.config["OPS_INSTANCE"]:
            raise ValueError("configuration identity")
        return document
    except (OSError, ValueError, KeyError, TypeError):
        raise OpsError(503, "OPS_CONFIG_UNAVAILABLE") from None


def audit(event, result, actor=None):
    store().execute("INSERT INTO audit(at,actor,event,result) VALUES (?,?,?,?)", (int(time.time()), actor, event, result))


def create_app(settings=None):
    app = Flask(__name__, static_folder=None)
    app.config.update(
        OPS_ORIGIN=os.environ.get("BANIRA_OPS_ORIGIN"),
        OPS_INSTANCE=os.environ.get("BANIRA_OPS_INSTANCE"),
        OPS_CONTROL="/run/banira-ops/control/control.json",
        OPS_DATABASE="/var/lib/banira-ops/identity.sqlite3",
        OPS_STATUS="/run/banira-ops/status",
        OPS_REQUESTS="/run/banira-ops/requests",
        OPS_BUSINESS_KEY="/run/banira-ops/business/key",
        OPS_APP_ORIGIN=os.environ.get("BANIRA_OPS_APP_ORIGIN"),
        OPS_RESOURCE_ORIGIN=os.environ.get("BANIRA_OPS_RESOURCE_ORIGIN"),
        OPS_UI=str(Path(__file__).resolve().parents[2] / "frontend" / "dist-ops"),
        MAX_CONTENT_LENGTH=128 * 1024 * 1024,
    )
    app.config.update(settings or {})
    origin = app.config["OPS_ORIGIN"]
    parsed = urlsplit(origin or "")
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.path or parsed.query or parsed.fragment or not HEX_ID.fullmatch(app.config["OPS_INSTANCE"] or "")):
        raise RuntimeError("A valid, independent management HTTPS origin and instance are required")
    app.extensions["ops_rp_id"] = parsed.hostname
    business = app.config.get("OPS_APP_ORIGIN")
    if business:
        business = validated_origin(business, "BANIRA_OPS_APP_ORIGIN")
        if urlsplit(business).hostname == parsed.hostname:
            raise RuntimeError("Operations and teaching require distinct hostnames")
        app.extensions["ops_business_host"] = urlsplit(business).netloc
    resource = app.config.get("OPS_RESOURCE_ORIGIN")
    if resource:
        resource = validated_origin(resource, "BANIRA_OPS_RESOURCE_ORIGIN")
        if urlsplit(resource).scheme != "https" or urlsplit(resource).hostname == parsed.hostname:
            raise RuntimeError("Operations and resources require distinct HTTPS hostnames")
    app.extensions["ops_password"] = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)
    app.extensions["ops_dummy_hash"] = app.extensions["ops_password"].hash(os.urandom(32))
    with app.app_context():
        db = store()
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        with db:
            db.execute("INSERT OR IGNORE INTO keyring VALUES ('factor', ?)", (Fernet.generate_key().decode(),))
        app.extensions["ops_factor_cipher"] = Fernet(db.execute("SELECT secret FROM keyring WHERE name='factor'").fetchone()[0])
        db.close()
        g.pop("ops_db", None)

    @app.before_request
    def isolate():
        if request.path.startswith("/api/v1/ops/auth/"):
            request.max_content_length = 64 * 1024
        if not request.is_secure or request.host.lower() != parsed.netloc:
            raise OpsError(421, "OPS_HTTPS_OR_HOST_REQUIRED")
        g.ops_control = read_control()
        if not g.ops_control.get("enabled") or g.ops_control.get("origin") != origin:
            raise OpsError(503, "OPS_DISABLED")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("Origin") != origin:
            raise OpsError(403, "OPS_ORIGIN_REQUIRED")

    @app.after_request
    def headers(response):
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY", "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
            "Content-Security-Policy": (
                "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; "
                + (f"frame-src {resource}" if resource else "frame-src 'none'")
            ),
        })
        return response

    @app.teardown_appcontext
    def close(_error):
        if db := g.pop("ops_db", None):
            db.close()

    @app.errorhandler(OpsError)
    def handled(error):
        return jsonify(errorCode=error.code), error.status

    @app.errorhandler(sqlite3.OperationalError)
    def store_error(_error):
        return jsonify(errorCode="OPS_STORAGE_UNAVAILABLE"), 503

    @app.get("/api/v1/ops/health")
    def health():
        store().execute("SELECT 1")
        return {"status": "ok"}

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def ui(path):
        if path.startswith("api/"):
            abort(404)
        directory = app.config["OPS_UI"]
        if path.startswith("assets/") or "." in path.rsplit("/", 1)[-1]:
            return send_from_directory(directory, path)
        return send_from_directory(directory, "index.html")

    from .auth import register_auth, require_session
    from .business import register_business
    from .monitor import register_monitor
    from .queue import register_queue

    register_auth(app)
    register_monitor(app)
    register_queue(app)
    register_business(app)

    @app.get("/api/v1/python-runner")
    @require_session("owner")
    def python_runner():
        if not resource:
            raise OpsError(503, "OPS_RESOURCE_UNAVAILABLE")
        return {"url": f"{resource}/python-runner.html"}

    return app
