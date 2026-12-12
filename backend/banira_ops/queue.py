"""Operations request API. The host owns approval, execution and final status."""

import json
import os
import re
from datetime import datetime, timedelta, timezone
from functools import cache
from pathlib import Path
from tempfile import NamedTemporaryFile

from flask import current_app, g, request
from jsonschema import Draft202012Validator, FormatChecker

from . import strict_object
from .auth import audit, db, deny, payload, require_session

ID = re.compile(r"[0-9a-f]{32}")
LIMIT = 8192
ACTIVE = {
    "status.refresh", "network.diagnose", "tls.diagnose", "service.restart",
    "backup.create", "backup.verify",
}


@cache
def contract():
    path = Path(__file__).resolve().parents[2] / "specifications" / "ops-request-v1.schema.json"
    model = json.loads(path.read_bytes(), object_pairs_hook=strict_object)
    catalog = {
        row["if"]["properties"]["action"]["const"]: {
            "name": row["if"]["properties"]["action"]["const"],
            "risk": row["x-banira-risk"], "fields": row["then"]["properties"]["params"]["properties"],
        }
        for row in model["allOf"]
        if row["if"]["properties"]["action"]["const"] in ACTIVE
    }
    return Draft202012Validator(model, format_checker=FormatChecker()), catalog


def inbox():
    return Path(current_app.config["OPS_REQUESTS"])


def output():
    return Path(current_app.config["OPS_STATUS"])


def read_record(path):
    try:
        file = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(file, "rb") as source:
            value = source.read(LIMIT + 1)
        if len(value) <= LIMIT:
            item = json.loads(value, object_pairs_hook=strict_object)
            if isinstance(item, dict) and ID.fullmatch(item.get("requestId", "")):
                return item
    except (ValueError, OSError, TypeError):
        pass
    return None


def atomic_write(path, value):
    raw = json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
    if len(raw) > LIMIT:
        deny("OPS_INVALID_REQUEST", 422)
    with NamedTemporaryFile(prefix=".waiting-", dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
            os.replace(temp, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temp.unlink(missing_ok=True)


def request_list():
    results = {}
    try:
        records = sorted(output().glob("request-*.json"), key=lambda path: path.stat(follow_symlinks=False).st_mtime, reverse=True)
        for path in records[:100]:
            if item := read_record(path):
                results[item["requestId"]] = item
        for path in list(inbox().glob("*.json"))[:64]:
            if item := read_record(path):
                identity = item["requestId"]
                if identity not in results and item.get("actorId") == g.ops_user["id"]:
                    results[identity] = {**item, "state": "SUBMITTED", "updatedAt": item.get("createdAt"), "revision": 0}
    except OSError:
        return list(results.values())
    return sorted(results.values(), key=lambda item: item.get("updatedAt") or "", reverse=True)


def register_queue(app):
    prefix = "/api/v1/ops/requests"

    @app.get(prefix)
    @require_session()
    def history():
        return {"items": request_list(), "actions": list(contract()[1].values())}

    @app.post(prefix)
    @require_session("owner", "operator")
    def submit():
        request.max_content_length = LIMIT
        body = payload()
        validator, catalog = contract()
        if set(body) != {"requestId", "action", "params"} or not isinstance(body["action"], str):
            deny("OPS_INVALID_REQUEST", 422)
        action, identifier = body["action"], body["requestId"]
        if action not in catalog or not isinstance(identifier, str) or not ID.fullmatch(identifier):
            deny("OPS_INVALID_REQUEST", 422)
        if catalog[action]["risk"] in {"R2", "R3"} and g.ops_session["fresh_until"] <= int(datetime.now(timezone.utc).timestamp()):
            deny("OPS_REAUTH_REQUIRED")
        now = datetime.now(timezone.utc)
        envelope = {
            "schemaVersion": 1, "instanceId": current_app.config["OPS_INSTANCE"],
            "actorId": g.ops_user["id"], "auditId": identifier,
            "createdAt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expiresAt": (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            **body,
        }
        if not validator.is_valid(envelope):
            deny("OPS_INVALID_REQUEST", 422)
        path = inbox() / f"{identifier}.json"
        with db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = read_record(output() / f"request-{identifier}.json") or read_record(path)
            if existing:
                if not all(existing.get(key) == envelope[key] for key in ("actorId", "action", "params")):
                    deny("OPS_REQUEST_CONFLICT", 409)
                return {"requestId": identifier, "state": existing.get("state", "SUBMITTED")}, 200
            if sum(1 for _ in inbox().glob("*.json")) >= 64:
                deny("OPS_QUEUE_FULL", 503)
            atomic_write(path, envelope)
            audit("request", "submitted", g.ops_user["id"])
        return {"requestId": identifier, "state": "SUBMITTED"}, 202

    @app.post(prefix + "/<request_id>/cancel")
    @require_session("owner", "operator")
    def cancel(request_id):
        request.max_content_length = LIMIT
        if not ID.fullmatch(request_id):
            deny("OPS_REQUEST_NOT_FOUND", 404)
        item = read_record(output() / f"request-{request_id}.json") or read_record(inbox() / f"{request_id}.json")
        if item is None or item.get("actorId") != g.ops_user["id"]:
            deny("OPS_REQUEST_NOT_FOUND", 404)
        if item.get("state", "SUBMITTED") not in {"SUBMITTED", "PENDING_APPROVAL", "APPROVED", "SCHEDULED"}:
            deny("OPS_REQUEST_CONFLICT", 409)
        with db():
            atomic_write(inbox() / f"{request_id}.cancel", {
                "schemaVersion": 1, "requestId": request_id, "actorId": g.ops_user["id"],
            })
            audit("request", "cancellation-submitted", g.ops_user["id"])
        return {"requestId": request_id, "state": "CANCELLATION_SUBMITTED"}, 202
