"""Read the agent's public status and deliver committed outbox messages."""

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Thread

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from banira_update_protocol import (
    DIGEST,
    ID,
    PHASES,
    PROTOCOL,
    REQUEST_BYTES,
    STATES,
    STATUS_BYTES,
    VERSION,
    match,
    read_file,
    request_name,
    time_value,
    write_file,
)

from .common import now, write
from .models import UpdateOutbox, db

ERROR = re.compile(r"[A-Z][A-Z0-9_]{0,39}")
REVISION = re.compile(r"[a-f0-9]{12,32}")


def configured():
    identity = os.getenv("BANIRA_UPDATE_INSTANCE")
    status = os.getenv("BANIRA_UPDATE_STATUS")
    requests = os.getenv("BANIRA_UPDATE_REQUESTS")
    return (identity, Path(status), Path(requests)) if match(ID, identity) and status and requests else None


def optional_time(value):
    try:
        time_value(value)
        return value
    except ValueError:
        return None


def code(value):
    return value if match(ERROR, value) else None


def progress(bridge):
    try:
        value = read_file(bridge[1] / "progress.json", STATUS_BYTES)
        if value["schemaVersion"] == PROTOCOL and value["instanceId"] == bridge[0] and value["phase"] in PHASES:
            return value
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {}


def record(identity, bridge=None):
    bridge = bridge or configured()
    if not bridge or not match(ID, identity):
        return None
    try:
        value = read_file(bridge[1] / (identity + ".json"), STATUS_BYTES)
        if (value["requestId"] != identity or value["state"] not in STATES
                or type(value["revision"]) is not int or value["revision"] <= 0):
            return None
        live = progress(bridge) if value["state"] == "EXECUTING" else {}
        phase = live["phase"] if live.get("requestId") == identity else value.get("phase")
        return {"requestId": identity, "revision": value["revision"], "state": value["state"],
                "phase": phase if phase in PHASES else None,
                "targetVersion": value.get("targetVersion") if match(VERSION, value.get("targetVersion")) else None,
                "notBefore": optional_time(value.get("notBefore")), "expiresAt": optional_time(value.get("expiresAt")),
                "updatedAt": optional_time(value.get("updatedAt")), "errorCode": code(value.get("errorCode"))}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def component_versions(directory, identity, clock):
    """Only expose fresh, instance-bound version fields from the read-only status mount."""
    try:
        value = read_file(directory / "components.json", STATUS_BYTES)
        stamp = time_value(value["sampledAt"])
        if (value["instanceId"] != identity or value["schemaVersion"] != PROTOCOL
                or not -5 <= (clock - stamp).total_seconds() <= 90
                or not all(match(VERSION, value[name]) for name in ("cli", "agent"))
                or type(value["protocol"]) is not int or type(value["compatible"]) is not bool):
            return None
        return {"cli": value["cli"], "agent": value["agent"], "sampledAt": value["sampledAt"],
                "compatible": value["protocol"] == PROTOCOL and value["compatible"] and value["cli"] == value["agent"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def public_status():
    bridge = configured()
    if bridge is None:
        return {"components": None, "agent": "disabled", "agentLastSeenAt": None, "candidate": None, "checkedAt": None,
                "checkErrorCode": None, "phase": "IDLE", "backupAt": None, "requests": [], "canRequest": False}
    identity, directory, _ = bridge
    clock = datetime.now(UTC)
    try:
        heartbeat = read_file(directory / "heartbeat.json", STATUS_BYTES)
        seen = optional_time(heartbeat.get("at")) if (
            heartbeat["schemaVersion"] == PROTOCOL and heartbeat["instanceId"] == identity) else None
    except (OSError, ValueError, KeyError):
        seen = None
    online = bool(seen and -5 <= (clock - time_value(seen)).total_seconds() <= 50)
    try:
        value = read_file(directory / "status.json", STATUS_BYTES)
        if value["schemaVersion"] != PROTOCOL or value["instanceId"] != identity:
            raise ValueError
        check = value.get("lastCheck") or {}
        candidate = check.get("candidate")
        if (not isinstance(candidate, dict) or not match(VERSION, candidate.get("version"))
                or not match(REVISION, candidate.get("schemaRevision"))
                or (candidate.get("digest") is not None and not match(DIGEST, candidate["digest"]))):
            candidate = None
        else:
            candidate = {name: candidate.get(name) for name in ("version", "digest", "schemaRevision")} | {
                "notes": candidate["notes"][:4000] if isinstance(candidate.get("notes"), str) else ""}
        active = []
        for item in value.get("requests", [])[:32]:
            if isinstance(item, dict) and (published := record(item.get("requestId"), bridge)):
                active.append(published)
        live = progress(bridge)
        return {"agent": "online" if online else "offline", "agentLastSeenAt": seen,
                "components": component_versions(directory, identity, clock) if online else None,
                "candidate": candidate, "checkedAt": optional_time(check.get("checkedAt")),
                "checkErrorCode": code(check.get("errorCode")),
                "phase": live.get("phase") or (value["phase"] if value["phase"] in PHASES else "IDLE"),
                "backupAt": optional_time(live.get("backupAt")) or optional_time(value.get("backupAt")), "requests": active,
                "canRequest": bool(online and value.get("canRequest") is True)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"components": None, "agent": "offline", "agentLastSeenAt": seen, "candidate": None, "checkedAt": None,
                "checkErrorCode": None, "phase": "IDLE", "backupAt": None, "requests": [], "canRequest": False}


@write
def acknowledge(acknowledged):
    for key, error in acknowledged:
        row = db.session.get(UpdateOutbox, key)
        if row is not None and row.acknowledged_at is None:
            row.acknowledged_at = now()
            row.error_code = error


def relay():
    bridge = configured()
    if bridge is None:
        return
    stamp = datetime.now(UTC)
    rows = db.session.scalars(select(UpdateOutbox).where(UpdateOutbox.acknowledged_at.is_(None))
                              .order_by(UpdateOutbox.created_at, UpdateOutbox.action).limit(32)).all()
    acknowledged = []
    for entry in rows:
        payload = entry.envelope
        key = (entry.request_id, entry.action)
        state = record(entry.request_id, bridge)
        if state and entry.action != "cancel":
            acknowledged.append((key, None if state["targetVersion"] == payload["targetVersion"] else "UPDATE_REQUEST_CONFLICT"))
        elif state and entry.action == "cancel" and state["revision"] > payload["expectedRevision"]:
            acknowledged.append((key, None if state["state"] == "CANCELLED" else "CANCEL_CONFLICT"))
        elif time_value(payload["expiresAt"]) <= stamp:
            acknowledged.append((key, "WINDOW_EXPIRED"))
        elif payload["instanceId"] == bridge[0]:
            try:
                write_file(bridge[2], request_name(*key), payload, replace=False, limit=REQUEST_BYTES)
            except (OSError, ValueError):
                continue
        else:
            acknowledged.append((key, "INSTANCE_CHANGED"))
    if acknowledged:
        acknowledge(acknowledged)


def start_outbox(app):
    if configured() is None:
        return
    stopped = Event()

    def publish():
        while not stopped.wait(5):
            maintenance = os.getenv("BANIRA_MAINTENANCE_FILE")
            if maintenance and Path(maintenance).is_file():
                continue
            try:
                with app.app_context():
                    relay()
            except (SQLAlchemyError, OSError, ValueError):
                app.logger.warning("The update outbox will retry delivery")

    Thread(target=publish, name="banira-update-outbox", daemon=True).start()
