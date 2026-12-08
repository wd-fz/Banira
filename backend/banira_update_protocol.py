"""The limited file protocol shared by the website and the maintenance agent."""

import json
import os
import re
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

PROTOCOL = 1
OWNER_UID = 10001
REQUEST_BYTES = 4096
STATUS_BYTES = 48 * 1024
ID = re.compile(r"[a-f0-9]{32}")
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
VERSION = re.compile(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)(?:-[a-zA-Z0-9.-]+)?")
NAME = re.compile(r"([a-f0-9]{32})\.(check|update|cancel)\.json")
PENDING = {"PENDING_APPROVAL", "APPROVED"}
ACTIVE = PENDING | {"EXECUTING"}
STATES = ACTIVE | {"CHECKED", "SUCCEEDED", "FAILED_SAFE", "RECOVERY_REQUIRED", "REJECTED", "CANCELLED", "EXPIRED"}
PHASES = {"IDLE", "CHECKING", "PREFLIGHT", "STAGED", "MAINTENANCE", "BACKING_UP", "BACKUP_VERIFIED",
          "SWITCHING", "MIGRATING", "VERIFYING", "SUCCEEDED", "FAILED_SAFE", "RECOVERY_REQUIRED"}
PRE_CUTOVER = {"CHECKING", "PREFLIGHT", "STAGED"}
FIELDS = {"schemaVersion", "requestId", "instanceId", "action", "actorId", "notBefore", "expiresAt",
          "expectedCurrentVersion", "expectedCurrentDigest", "targetVersion", "reason", "expectedRevision"}


def match(pattern, value):
    return isinstance(value, str) and len(value) <= 80 and pattern.fullmatch(value) is not None


def time_value(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        raise ValueError("Invalid UTC time")
    return datetime.fromisoformat(value)


def timestamp(value=None):
    return (value or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def request_name(identity, action):
    name = f"{identity}.{action}.json"
    if not NAME.fullmatch(name):
        raise ValueError("Invalid request name")
    return name


def request_value(data, instance_id, clock):
    if (not isinstance(data, dict) or data.keys() != FIELDS or type(data["schemaVersion"]) is not int
            or data["schemaVersion"] != PROTOCOL):
        raise ValueError("Invalid protocol")
    action = data["action"]
    if (action not in ("check", "update", "cancel") or data["instanceId"] != instance_id
            or any(not match(ID, data[key]) for key in ("requestId", "actorId", "instanceId"))
            or not match(VERSION, data["expectedCurrentVersion"])
            or (data["expectedCurrentDigest"] is not None and not match(DIGEST, data["expectedCurrentDigest"]))):
        raise ValueError("Invalid request identity")
    reason = data["reason"]
    start, end = (time_value(data[key]) for key in ("notBefore", "expiresAt"))
    if (not isinstance(reason, str) or len(reason) > 400 or any(ord(char) < 32 for char in reason)
            or end <= start or end > clock + timedelta(days=31) or end - start > timedelta(hours=4)):
        raise ValueError("Invalid maintenance window")
    revision = data["expectedRevision"]
    target = data["targetVersion"]
    if action == "check" and (target is not None or revision is not None or end - start > timedelta(minutes=10)):
        raise ValueError("Invalid check")
    if action == "update" and (not match(VERSION, target) or not reason.strip() or revision is not None):
        raise ValueError("Invalid update")
    if action == "cancel" and (target is not None or type(revision) is not int or not 1 <= revision <= 1_000_000):
        raise ValueError("Invalid cancellation")
    return data


def read_file(path, limit, *, owner=None):
    descriptor = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o022
                or not 0 < info.st_size <= limit or (owner is not None and info.st_uid != owner)):
            raise ValueError("Unsafe bridge file")
        raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Bridge file too large")
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError("Invalid bridge file")
        return value


def write_file(directory, name, value, *, replace, limit):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) > limit or "/" in name or name in {"", ".", ".."}:
        raise ValueError("Invalid bridge file")
    path = Path(directory) / name
    with NamedTemporaryFile(dir=directory, prefix=".tmp-", delete=False) as pending:
        staged = Path(pending.name)
        try:
            pending.write(raw)
            pending.flush()
            os.fchmod(pending.fileno(), 0o644)
            os.fsync(pending.fileno())
            if replace:
                staged.replace(path)
            else:
                try:
                    os.link(staged, path)
                except FileExistsError:
                    pass  # A replay cannot replace the first message for this request and action.
                staged.unlink()
            handle = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(handle)
            finally:
                os.close(handle)
        finally:
            staged.unlink(missing_ok=True)
