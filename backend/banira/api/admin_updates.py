"""System updates submitted by a web administrator and approved on the host."""

import os
from datetime import UTC, datetime, timedelta
from typing import Annotated

from flask import Blueprint, current_app
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import func, select, text

from banira_update_protocol import (
    ACTIVE,
    DIGEST,
    ID,
    PENDING,
    PRE_CUTOVER,
    PROTOCOL,
    VERSION,
    match,
    request_value,
    timestamp,
)

from .. import update_bridge as bridge
from ..common import (
    ApiError,
    Input,
    audit,
    from_local,
    not_found,
    now,
    pagination,
    payload,
    role_required,
    write,
)
from ..config import ROOT
from ..models import UpdateOutbox, db
from ..ops_permit import ops_actor_id
from .admin import Authorize, confirm

bp = Blueprint("admin_updates", __name__)
PREFIX = "/admin/updates"
RequestId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
VersionTag = Annotated[str, StringConstraints(min_length=6, max_length=80)]


class UpdateCheckInput(Input):
    requestId: RequestId


class UpdateRequestInput(Authorize):
    requestId: RequestId
    targetVersion: VersionTag
    expectedCurrentVersion: VersionTag
    expectedCurrentDigest: Annotated[str, StringConstraints(pattern=r"^sha256:[a-f0-9]{64}$")] | None
    maintenanceLocal: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")]
    maintenanceMinutes: Annotated[int, Field(ge=15, le=240)] = 60


class UpdateCancelInput(Authorize):
    expectedRevision: Annotated[int, Field(ge=1, le=1_000_000)]


def runtime():
    path = ROOT / "release-version"
    release = path.read_text(encoding="ascii").strip() if path.is_file() else None
    digest = os.getenv("BANIRA_RESOLVED_DIGEST") or os.getenv("BANIRA_IMAGE_REFERENCE", "").rpartition("@")[-1]
    mode = os.getenv("BANIRA_DEPLOYMENT_MODE")
    return {"currentVersion": release if match(VERSION, release) else None,
            "currentDigest": digest if match(DIGEST, digest) else None,
            "mode": mode if mode in {"legacy", "archive", "image", "compose-build"} else "source",
            "schoolTimeZone": str(current_app.config["SCHOOL_ZONE"])}


def connected(public, actual, *, write_request=False):
    if public["agent"] != "online" or not actual["currentVersion"] or (write_request and not public["canRequest"]):
        raise ApiError(409, "UPDATE_AGENT_UNAVAILABLE", "维护代理目前不接收此操作。请查阅部署文档。")


def enqueue(identity, action, actual, *, start=None, end=None, target=None, reason="", revision=None):
    stamp = datetime.now(UTC)
    configured = bridge.configured()
    if configured is None:
        raise ApiError(409, "UPDATE_AGENT_UNAVAILABLE", "维护代理不可用。")
    envelope = {"schemaVersion": PROTOCOL, "requestId": identity, "instanceId": configured[0], "action": action,
                "actorId": (ops_actor_id() or current_user.id), "expectedCurrentVersion": actual["currentVersion"],
                "expectedCurrentDigest": actual["currentDigest"], "targetVersion": target, "reason": reason,
                "expectedRevision": revision, "notBefore": timestamp(start or stamp),
                "expiresAt": timestamp(end or stamp + timedelta(minutes=5))}
    try:
        request_value(envelope, configured[0], stamp)
    except ValueError:
        raise ApiError(422, "INVALID_MAINTENANCE_WINDOW", "请选择有效的维护时段。") from None
    row = UpdateOutbox(request_id=identity, action=action, envelope=envelope, created_at=now())
    db.session.add(row)
    audit("admin_update_" + action, "update_request", identity, detail={"version": target, "reason": reason})
    return row


def display(row):
    published = bridge.record(row.request_id)
    if published and published["targetVersion"] == row.envelope["targetVersion"]:
        return published
    data = row.envelope
    return {"requestId": row.request_id, "revision": 0, "state": "REJECTED" if row.error_code else "QUEUED",
            "phase": None, "targetVersion": data["targetVersion"], "notBefore": data["notBefore"],
            "expiresAt": data["expiresAt"], "updatedAt": timestamp(row.created_at.replace(tzinfo=UTC)), "errorCode": row.error_code}


def response(row):
    return {"id": row.request_id, "message": "申请已记录，等待维护代理确认。"}, 202


@bp.get(PREFIX + "/status")
@role_required("admin")
def status():
    snapshot = bridge.public_status()
    active = next((entry for entry in snapshot.pop("requests") if entry["state"] in ACTIVE), None)
    return {"schemaVersion": PROTOCOL, **runtime(), **snapshot, "activeRequest": active,
            "schemaRevision": db.session.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))}


@bp.post(PREFIX + "/check")
@role_required("admin")
@write
def check():
    identity = payload(UpdateCheckInput).requestId
    existing = db.session.get(UpdateOutbox, (identity, "check"))
    if existing and existing.envelope["actorId"] == (ops_actor_id() or current_user.id):
        return response(existing)
    if existing or db.session.get(UpdateOutbox, (identity, "update")) or bridge.record(identity):
        raise ApiError(409, "UPDATE_REQUEST_CONFLICT", "该申请编号已使用。")
    public, actual = bridge.public_status(), runtime()
    connected(public, actual)
    if db.session.scalar(select(UpdateOutbox.request_id).where(
            UpdateOutbox.action == "check", UpdateOutbox.created_at > now() - timedelta(minutes=1)).limit(1)):
        raise ApiError(429, "UPDATE_CHECK_LIMIT", "每分钟可检查一次，请稍后重试。")
    return response(enqueue(identity, "check", actual))


@bp.post(PREFIX + "/requests")
@role_required("admin")
@confirm(UpdateRequestInput)
def create(body):
    existing = db.session.get(UpdateOutbox, (body.requestId, "update"))
    try:
        local = from_local(body.maintenanceLocal).replace(tzinfo=UTC)
        end = local + timedelta(minutes=body.maintenanceMinutes)
    except (ApiError, OverflowError):
        raise ApiError(422, "INVALID_MAINTENANCE_WINDOW", "请输入学校时区下的有效维护时间。") from None
    if existing:
        original = existing.envelope
        if all(original[field] == value for field, value in {
            "actorId": (ops_actor_id() or current_user.id), "targetVersion": body.targetVersion, "notBefore": timestamp(local),
            "expiresAt": timestamp(end), "reason": body.reason, "expectedCurrentVersion": body.expectedCurrentVersion,
            "expectedCurrentDigest": body.expectedCurrentDigest,
        }.items()):
            return response(existing)
        raise ApiError(409, "UPDATE_REQUEST_CONFLICT", "该申请编号已使用。")
    if db.session.get(UpdateOutbox, (body.requestId, "check")) or bridge.record(body.requestId):
        raise ApiError(409, "UPDATE_REQUEST_CONFLICT", "该申请编号已使用。")
    public, actual = bridge.public_status(), runtime()
    connected(public, actual, write_request=True)
    if (actual["currentVersion"], actual["currentDigest"]) != (body.expectedCurrentVersion, body.expectedCurrentDigest):
        raise ApiError(409, "CURRENT_VERSION_CONFLICT", "运行版本已变化，请刷新。")
    if not public["candidate"] or public["candidate"]["version"] != body.targetVersion or public["checkErrorCode"]:
        raise ApiError(422, "UPDATE_CANDIDATE_UNAVAILABLE", "请先检查并选择可用版本。")
    if any(entry["state"] in ACTIVE for entry in public["requests"]):
        raise ApiError(409, "UPDATE_ALREADY_QUEUED", "已有更新申请，请等待其完成。")
    queued = db.session.scalar(select(UpdateOutbox.request_id).where(
        UpdateOutbox.action == "update", UpdateOutbox.acknowledged_at.is_(None),
        UpdateOutbox.created_at > now() - timedelta(days=31)).limit(1))
    if queued:
        raise ApiError(409, "UPDATE_ALREADY_QUEUED", "已有更新申请，请等待其送达。")
    if not datetime.now(UTC) - timedelta(minutes=2) <= local <= datetime.now(UTC) + timedelta(days=30):
        raise ApiError(422, "INVALID_MAINTENANCE_WINDOW", "请选择未来 30 天内的维护时段。")
    return response(enqueue(body.requestId, "update", actual, start=local, end=end,
                            target=body.targetVersion, reason=body.reason))


@bp.get(PREFIX + "/requests")
@role_required("admin")
def history():
    page, size = pagination()
    stmt = select(UpdateOutbox).where(UpdateOutbox.action == "update")
    published = [entry for entry in bridge.public_status()["requests"] if entry["targetVersion"]]
    known = set(db.session.scalars(select(UpdateOutbox.request_id).where(
        UpdateOutbox.action == "update", UpdateOutbox.request_id.in_([entry["requestId"] for entry in published]))))
    extra = [entry for entry in published if entry["requestId"] not in known]
    offset = (page - 1) * size
    items = extra[offset:offset + size]
    rows = db.session.scalars(stmt.order_by(UpdateOutbox.created_at.desc(), UpdateOutbox.request_id)
                              .offset(max(0, offset - len(extra))).limit(size - len(items)))
    total = db.session.scalar(select(func.count()).select_from(stmt.subquery())) + len(extra)
    return {"items": items + [display(entry) for entry in rows], "total": total, "page": page, "pageSize": size}


@bp.get(PREFIX + "/requests/<identity>")
@role_required("admin")
def detail(identity):
    if not match(ID, identity):
        not_found()
    entry = db.session.get(UpdateOutbox, (identity, "update"))
    summary = display(entry) if entry else bridge.record(identity)
    if not summary or not summary["targetVersion"]:
        not_found()
    cancel = db.session.get(UpdateOutbox, (identity, "cancel"))
    return {**summary, "cancelErrorCode": cancel.error_code if cancel else None,
            "cancelPending": bool(cancel and cancel.acknowledged_at is None)}


@bp.post(PREFIX + "/requests/<identity>/cancel")
@role_required("admin")
@confirm(UpdateCancelInput)
def cancel(identity, body):
    public, actual = bridge.public_status(), runtime()
    connected(public, actual)
    entry = bridge.record(identity)
    if not entry or not entry["targetVersion"]:
        not_found()
    existing = db.session.get(UpdateOutbox, (identity, "cancel"))
    if existing and existing.envelope["expectedRevision"] == body.expectedRevision:
        return response(existing)
    before_stop = entry["state"] == "EXECUTING" and entry["phase"] in PRE_CUTOVER
    if (entry["state"] not in PENDING and not before_stop) or entry["revision"] != body.expectedRevision:
        raise ApiError(409, "UPDATE_REQUEST_CONFLICT", "该申请状态已变化，当前无法撤销。")
    if existing:
        raise ApiError(409, "UPDATE_REQUEST_CONFLICT", "已有撤销操作，请刷新后查看实际状态。")
    return response(enqueue(identity, "cancel", actual, revision=body.expectedRevision, reason=body.reason))
