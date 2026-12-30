"""System operations with administrator-only authorization."""

from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory
from time import time
from typing import Annotated

from flask import Blueprint, current_app, request
from pydantic import Field, StringConstraints
from sqlalchemy import delete, func, select, text

from ..ai import configuration
from ..auth import (
    hash_password,
    make_password,
    normalize_username,
    revoke_sessions,
    verify_reauthentication,
)
from ..common import ApiError, Input, audit, iso, not_found, now, page_of, payload, role_required, write
from ..config import ROOT
from ..jobs import Handler, enqueue, latest_heartbeat, worker_online
from ..maintenance import backup, hash_file
from ..models import (
    AiUsage,
    AuditLog,
    BackgroundJob,
    ClassRoom,
    StudentSuspension,
    SystemSettings,
    User,
    db,
    identifier,
)
from ..ops_permit import ordinary_actor
from ..settings import DEFAULTS, current_settings

bp = Blueprint("admin", __name__)
PREFIX = "/admin"
BACKUP_RETENTION = timedelta(days=30)


class Authorize(Input):
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)] | None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class NewTeacher(Authorize):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    displayName: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class SettingsInput(Authorize):
    revision: Annotated[int, Field(ge=0)]
    schoolName: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    personalDrafts: bool = False
    classroomLimit: Annotated[int, Field(ge=1, le=200)]
    aiEnabled: bool = False


def confirm(schema):
    def decorate(handler):
        @wraps(handler)
        def view(*args, **kwargs):
            body = payload(schema)
            recheck = verify_reauthentication(body.password, "admin")

            @write
            def authorized():
                recheck()
                return handler(*args, **kwargs, body=body)

            return authorized()

        return view

    return decorate


def account_info(user):
    return {
        "id": user.id, "username": user.username, "displayName": user.display_name,
        "role": user.role, "active": user.active, "mustChangePassword": user.must_change_password,
    }


def get_user(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        not_found()
    return user


def protect_admin(user):
    if user.role == "admin" and user.active:
        amount = db.session.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.active.is_(True)))
        if amount <= 1:
            raise ApiError(409, "LAST_ADMIN", "请保留至少一位启用的管理员。")


def job_dto(job):
    return {
        "id": job.id, "kind": job.kind, "state": job.state, "attempts": job.attempts,
        "maxAttempts": job.max_attempts, "availableAt": iso(job.available_at), "updatedAt": iso(job.updated_at),
        "errorCode": job.last_error_code,
    }


@bp.get(PREFIX + "/overview")
@role_required("admin")
def overview():
    usage = disk_usage(current_app.config["DATA_DIR"])
    revision = db.session.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
    counts = dict(db.session.execute(select(User.role, func.count()).group_by(User.role)).all())
    by_state = dict(db.session.execute(select(BackgroundJob.state, func.count()).group_by(BackgroundJob.state)).all())
    stamp = now()
    worker = latest_heartbeat()
    last_backup = db.session.scalar(select(func.max(BackgroundJob.updated_at)).where(
        BackgroundJob.kind == "backup", BackgroundJob.state == "SUCCEEDED",
    ))
    metadata = ROOT / "release-version"
    return {
        "database": current_app.config["DATABASE_KIND"], "migration": revision,
        "users": counts, "classCount": db.session.scalar(select(func.count()).select_from(ClassRoom).where(ClassRoom.deleted_at.is_(None))),
        "jobs": by_state, "sandboxInstalled": current_app.config["PYTHON_WASM"].is_file(),
        "freeBytes": usage.free,
        "releaseVersion": metadata.read_text(encoding="ascii").strip() if metadata.is_file() else None,
        "serverNow": iso(stamp), "workerLastSeen": iso(worker), "schoolTimeZone": current_app.config["SCHOOL_ZONE"],
        "workerOnline": worker_online(worker, stamp),
        "lastBackupAt": iso(last_backup),
        "ai": {
            "configured": configuration.usable(), "enabled": current_settings()["aiEnabled"] and configuration.usable(),
            "learningEnabled": current_settings()["aiEnabled"] and configuration.resolve("learning") is not None,
            "monthRequests": db.session.scalar(select(func.coalesce(func.sum(AiUsage.requests), 0)).where(
                AiUsage.day >= now().date().isoformat()[:7] + "-01",
            )),
            "monthLimit": configuration.settings()["monthlyRequests"],
        },
    }


@bp.get(PREFIX + "/users")
@role_required("admin")
def users():
    query = select(User)
    if role := request.args.get("role"):
        query = query.where(User.role == role)
    if term := request.args.get("q", "").strip()[:100]:
        query = query.where(User.username.icontains(term, autoescape=True) | User.display_name.icontains(term, autoescape=True))
    return page_of(query.order_by(User.username_key), account_info)


@bp.post(PREFIX + "/users")
@role_required("admin")
@confirm(NewTeacher)
def create_teacher(body):
    key = normalize_username(body.username)
    if not key or len(key) > 100 or any(not char.isprintable() or char.isspace() for char in key):
        raise ApiError(422, "INVALID_USERNAME", "请输入有效的教师账号。")
    if db.session.scalar(select(User.id).where(User.username_key == key)):
        raise ApiError(409, "USERNAME_TAKEN", "该账号已存在。")
    password = make_password()
    user = User(
        id=identifier(), username=body.username, username_key=key, display_name=body.displayName, role="teacher",
        password_hash=hash_password(password), created_by=ordinary_actor(), must_change_password=True,
    )
    db.session.add(user)
    audit("admin_create_teacher", "user", user.id, detail={"reason": body.reason})
    return {"message": "教师账号已创建。", "credentials": [{"username": user.username, "temporaryPassword": password}]}, 201


@bp.post(PREFIX + "/users/<user_id>/<operation>")
@role_required("admin")
@confirm(Authorize)
def manage_user(user_id, operation, body):
    if operation not in {"deactivate", "reactivate", "revoke-sessions", "reset-password"}:
        not_found()
    user = get_user(user_id)
    result = {"message": "账号操作已完成。"}
    if operation == "deactivate":
        protect_admin(user)
        user.active = False
    elif operation == "reactivate":
        if user.role != "student":
            not_found()
        if user.active:
            raise ApiError(409, "ACCOUNT_ACTIVE", "学生账号已启用。")
        user.active = True
        result["message"] = "学生账号已重新启用，请使用原密码重新登录。"
    elif operation == "reset-password":
        if not user.active:
            raise ApiError(409, "ACCOUNT_INACTIVE", "该账号已停用。")
        temporary = make_password()
        user.password_hash = hash_password(temporary)
        user.must_change_password = True
        result["credentials"] = [{"username": user.username, "temporaryPassword": temporary}]
    if operation in {"deactivate", "reactivate"} and user.role == "student":
        db.session.execute(delete(StudentSuspension).where(StudentSuspension.student_id == user.id))
    revoke_sessions(user)
    audit("admin_" + operation.replace("-", "_"), "user", user.id, detail={"reason": body.reason})
    return result


@bp.get(PREFIX + "/settings")
@role_required("admin")
def get_settings():
    return current_settings()


@bp.patch(PREFIX + "/settings")
@role_required("admin")
@confirm(SettingsInput)
def set_settings(body):
    row = db.session.get(SystemSettings, 1)
    if body.revision != (row.revision if row else 0):
        raise ApiError(409, "SETTINGS_CONFLICT", "配置已经更新，请刷新。")
    values = {key: getattr(body, key) for key in DEFAULTS}
    before = current_settings()
    if values["aiEnabled"] and not configuration.usable():
        raise ApiError(422, "AI_UNAVAILABLE", "请先在管理后台的 AI 服务中设置模型和用途。")
    if before["aiEnabled"] and not values["aiEnabled"]:
        from .ai import cancel_pending

        cancel_pending()
    if row is None:
        row = SystemSettings(id=1, values=values, revision=1)
        db.session.add(row)
    else:
        row.values = values
        row.revision += 1
    changed = [key for key in values if values[key] != before[key]]
    audit("admin_update_settings", "system", "1", detail={"reason": body.reason, "fields": changed})
    return {**row.values, "revision": row.revision, "message": "设置已保存。"}


@bp.get(PREFIX + "/jobs")
@role_required("admin")
def jobs():
    query = select(BackgroundJob)
    if state := request.args.get("state"):
        query = query.where(BackgroundJob.state == state)
    return page_of(query.order_by(BackgroundJob.updated_at.desc(), BackgroundJob.id), job_dto)


@bp.get(PREFIX + "/audit")
@role_required("admin")
def audit_logs():
    return page_of(
        select(AuditLog).order_by(AuditLog.created_at.desc(), AuditLog.id),
        lambda item: {
            "id": item.id, "actorId": item.actor_id, "action": item.action, "targetType": item.target_type,
            "targetId": item.target_id, "createdAt": iso(item.created_at), "detail": item.detail,
        },
    )


@bp.get(PREFIX + "/backups")
@role_required("admin")
def backups():
    return page_of(
        select(BackgroundJob).where(BackgroundJob.kind == "backup")
        .order_by(BackgroundJob.created_at.desc(), BackgroundJob.id), backup_dto,
    )


def create_backup():
    backup_id = identifier()
    return enqueue("backup", backup_id, {"backupId": backup_id}, max_attempts=2)


@bp.post(PREFIX + "/backups")
@role_required("admin")
@confirm(Authorize)
def schedule_backup(body):
    pending = db.session.scalar(select(BackgroundJob.id).where(
        BackgroundJob.kind == "backup", BackgroundJob.state.in_(("QUEUED", "RUNNING")),
    ).limit(1))
    if pending:
        return {"id": pending, "message": "备份任务已在队列中。"}, 202
    job_id = create_backup()
    audit("admin_backup", "job", job_id, detail={"reason": body.reason})
    return {"id": job_id, "message": "备份已加入队列。"}, 202


@bp.post(PREFIX + "/jobs/<job_id>/retry")
@role_required("admin")
@confirm(Authorize)
def retry_backup(job_id, body):
    job = db.session.get(BackgroundJob, job_id)
    if job is None:
        not_found()
    if job.kind != "backup" or job.state != "FAILED":
        raise ApiError(409, "JOB_RETRY_UNAVAILABLE", "此任务需要原业务负责人检查后重试。")
    job.state = "QUEUED"
    job.available_at = now()
    job.updated_at = now()
    job.last_error_code = None
    job.attempts = 0
    audit("admin_retry_backup", "job", job.id, detail={"reason": body.reason})
    return {"id": job.id, "message": "备份已重新排队。"}, 202


def backup_file(backup_id):
    folder = Path(current_app.config["MANAGED_BACKUP_DIR"])
    sealed = folder / f"banira-{backup_id}.bkp"
    plain = sealed.with_suffix(".zip")
    if plain.is_file():
        return plain
    return sealed if sealed.is_file() or current_app.config["MANAGED_BACKUP_KEY_FILE"] else plain


def backup_dto(job):
    target = backup_file(job.payload["backupId"])
    checksum = None
    cleanup_after = None
    if job.state == "SUCCEEDED":
        try:
            created = datetime.fromtimestamp(target.stat().st_mtime, timezone.utc)
            cleanup_after = iso(created + BACKUP_RETENTION)
            checksum = target.with_suffix(".sha256").read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            pass
    return {**job_dto(job), "cleanupAfter": cleanup_after, "sha256": checksum}


def backup_job(content):
    target = backup_file(content["backupId"])
    folder = target.parent
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not target.is_file():
        with TemporaryDirectory(dir=folder) as directory:
            staged = Path(directory, target.name)
            backup(staged, key_file=current_app.config["MANAGED_BACKUP_KEY_FILE"])
            staged.replace(target)

    with TemporaryDirectory(dir=folder) as directory:
        checksum = Path(directory, "sha256")
        checksum.write_text(hash_file(target) + "\n", encoding="ascii")
        checksum.chmod(0o600)
        checksum.replace(target.with_suffix(".sha256"))
    cutoff = time() - BACKUP_RETENTION.total_seconds()
    for item in (*folder.glob("banira-*.zip"), *folder.glob("banira-*.bkp")):
        if item != target and item.is_file() and item.stat().st_mtime < cutoff:
            item.unlink(missing_ok=True)
            item.with_suffix(".sha256").unlink(missing_ok=True)
    return None


backup_handler = Handler(backup_job)
