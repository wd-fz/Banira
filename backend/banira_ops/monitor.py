"""Read only the host agent's bounded Operations projection."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app, g

from . import strict_object
from .auth import db, require_session

MAX_MONITOR = 192 * 1024
STALE_SECONDS = 100


def observation():
    path = Path(current_app.config["OPS_STATUS"]) / "monitor.json"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            raw = stream.read(MAX_MONITOR + 1)
        if len(raw) > MAX_MONITOR:
            raise ValueError("monitor output limit")
        data = json.loads(raw, object_pairs_hook=strict_object)
        observed = datetime.fromisoformat(data["sampledAt"])
        if data["schemaVersion"] != 1 or data["instanceId"] != current_app.config["OPS_INSTANCE"]:
            raise ValueError("monitor identity")
        age = (datetime.now(timezone.utc) - observed).total_seconds()
        samples = data["samples"][-120:]
        return data, samples, "stale" if age > STALE_SECONDS or age < -10 else "current"
    except (OSError, ValueError, KeyError, TypeError):
        return {}, [], "unavailable"


def register_monitor(app):
    @app.get("/api/v1/ops/status")
    @require_session()
    def status():
        data, _, state = observation()
        fields = ("sampledAt", "source", "version", "desiredVersion", "uptimeSeconds", "candidate", "services",
                  "database", "jobs", "backup", "transaction", "network", "logs")
        try:
            path = Path(current_app.config["OPS_STATUS"]) / "lifecycle.json"
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
                lifecycle = json.loads(source.read(4097), object_pairs_hook=strict_object)
            lifecycle = {field: lifecycle.get(field) for field in ("state", "version", "errorCode")}
        except (OSError, ValueError, TypeError, AttributeError):
            lifecycle = None
        return {"state": state, "lifecycle": lifecycle, **{field: data.get(field) for field in fields}}

    @app.get("/api/v1/ops/metrics")
    @require_session()
    def metrics():
        data, samples, state = observation()
        return {"state": state, "sampledAt": data.get("sampledAt"), "source": data.get("source"), "samples": samples}

    @app.get("/api/v1/ops/audit")
    @require_session()
    def audit_events():
        rows = db().execute("SELECT id, at, actor, event, result FROM audit ORDER BY id DESC LIMIT 100")
        business = []
        if g.ops_user["role"] == "owner":
            business = [dict(row) for row in db().execute(
                "SELECT id, at, actor, teacher, method, path, reason, status, changes FROM business_audit "
                "ORDER BY at DESC, rowid DESC LIMIT 100",
            )]
        return {"items": [dict(row) for row in rows], "business": business}
