"""Independent business admission for a verified Operations actor."""

import os
import re
import time
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from flask import current_app, g, has_request_context, request
from flask_login import current_user
from sqlalchemy import event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import OperationsBusinessAudit, User, db
from .ops_capabilities import business_capabilities
from .ops_wire import HEADER, IDENTIFIER, SHARED, body_digest, location, open_permit


@dataclass(frozen=True)
class OperationsActor:
    actor: str
    teacher: str | None
    role: str
    reason: str
    nonce: str
    fresh: bool


@cache
def capabilities():
    return {(item.method, item.path): item for item in business_capabilities()}


def actor():
    return g.get("ops_business")


def owner_id():
    current = actor()
    return current.teacher if current else current_user.id


def ordinary_actor():
    return None if actor() else current_user.id


def ops_actor_id():
    current = actor()
    return current.actor if current else None


def management_key():
    path = current_app.config.get("OPS_BUSINESS_KEY") or os.environ.get("BANIRA_OPS_BUSINESS_KEY_FILE")
    if not path:
        raise ValueError("Disabled Operations business admission")
    path = Path(path)
    key = path.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Invalid Operations authorization key")
    return bytes.fromhex(key)


def gate():
    path = current_app.config.get("OPS_BUSINESS_GATE") or os.environ.get("BANIRA_OPS_BUSINESS_GATE_FILE")
    if not path:
        raise ValueError("Disabled Operations business policy")
    instance, enabled = Path(path).read_text(encoding="ascii").splitlines()
    if enabled != "enabled" or not IDENTIFIER.fullmatch(instance):
        raise ValueError("Disabled Operations business policy")
    return instance


def admit():
    permit = request.headers.get(HEADER)
    if permit is None:
        return
    from .common import ApiError, begin_write, now

    def invalid():
        return ApiError(403, "OPS_BUSINESS_DENIED", "运维业务授权无效或已过期。")

    try:
        audience = gate()
        value = open_permit(permit, management_key())
        method = request.method
        path = request.url_rule.rule if request.url_rule else ""
        route = capabilities().get((method, path))
        authorized = route.role if route else value["workspace"] if method == "GET" and path in SHARED else None
        if (value["schemaVersion"] != 1 or value["audience"] != audience or authorized not in {"teacher", "admin"}
                or value["workspace"] != authorized or request.cookies or value["method"] != method
                or value["path"] != location(request.path, request.query_string)
                or not isinstance(value["expires"], int) or not 0 < value["expires"] - int(time.time()) <= 30
                or not IDENTIFIER.fullmatch(value["actor"]) or not IDENTIFIER.fullmatch(value["nonce"])
                or value["bodyDigest"] != body_digest(request.get_data(cache=True))
                or value["contentType"] != request.headers.get("Content-Type", "")
                or value["role"] != "owner" or not isinstance(value["fresh"], bool)):
            raise invalid()
        reason = value["reason"]
        if method != "GET" and (not isinstance(reason, str) or not 4 <= len(reason) <= 160 or not reason.isprintable()):
            raise invalid()
        if route and route.reauth and not value["fresh"]:
            raise invalid()
        teacher = value["teacher"]
        if authorized == "teacher":
            if not isinstance(teacher, str) or not IDENTIFIER.fullmatch(teacher):
                raise invalid()
            account = db.session.get(User, teacher)
            if not account or account.role != "teacher":
                raise invalid()
        elif teacher is not None:
            raise invalid()
        access = OperationsActor(value["actor"], teacher, authorized, reason, value["nonce"], value["fresh"])
    except (OSError, ValueError, KeyError, TypeError):
        raise invalid() from None

    begin_write()
    db.session.add(OperationsBusinessAudit(
        id=access.nonce, actor_id=access.actor, teacher_id=access.teacher,
        method=method, capability=request.endpoint, reason=access.reason,
        created_at=now(), status=None,
    ))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise invalid() from None
    g.ops_business = access


def finish(response):
    access = actor()
    if access:
        row = db.session.get(OperationsBusinessAudit, access.nonce)
        if row:
            row.status = response.status_code
            row.changes = g.get("ops_committed_changes", [])
            db.session.commit()
            response.headers["X-Banira-Ops-Change-Count"] = str(len(row.changes))
    return response


STATE_COLUMNS = frozenset({"status", "state", "role", "active", "revision", "version"})


def audit_value(column, value):
    if value is None or isinstance(value, bool):
        return value
    if column in STATE_COLUMNS:
        if isinstance(value, int):
            return value
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,39}", value):
            return value
    return "present"


@event.listens_for(Session, "before_flush")
def capture_operations_changes(session, _context, _instances):
    if not has_request_context() or not actor() or request.method == "GET":
        return
    pending = g.setdefault("ops_pending_changes", [])
    for operation, entries in (("create", session.new), ("update", session.dirty), ("delete", session.deleted)):
        for entry in entries:
            if isinstance(entry, OperationsBusinessAudit) or len(g.get("ops_committed_changes", [])) + len(pending) >= 100:
                continue
            state = inspect(entry)
            fields = {}
            for column in state.mapper.column_attrs:
                name = column.key
                if name in {"password_hash", "secret", "token", "credentials"}:
                    continue
                attribute = state.attrs[name]
                before, after = attribute.history.deleted, attribute.history.added
                if operation == "update" and not attribute.history.has_changes():
                    continue
                fields[name] = {
                    "before": None if operation == "create" else audit_value(name, before[0] if before else (
                        attribute.value if operation == "delete" else "unknown"
                    )),
                    "after": None if operation == "delete" else audit_value(name, after[0] if after else attribute.value),
                }
            if fields:
                pending.append((entry, operation, fields))


@event.listens_for(Session, "after_commit")
def retain_operations_changes(_session):
    if not has_request_context() or "ops_pending_changes" not in g:
        return
    retained = g.setdefault("ops_committed_changes", [])
    for entry, operation, fields in g.pop("ops_pending_changes", []):
        state = inspect(entry)
        retained.append({
            "entity": state.mapper.local_table.name, "operation": operation,
            "id": [str(key) for key in (state.identity or ())], "fields": fields,
        })


@event.listens_for(Session, "after_rollback")
def discard_operations_changes(_session):
    if has_request_context():
        g.pop("ops_pending_changes", None)
