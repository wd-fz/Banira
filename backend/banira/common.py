from datetime import date, datetime, time, timezone
from functools import wraps
from hashlib import sha256
from uuid import uuid4

from flask import current_app, g, jsonify, request
from flask_login import current_user
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError

from .models import AuditLog, db
from .ops_permit import actor as ops_actor


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details if details is not None else {}


def error_response(error: ApiError):
    return jsonify(
        error={
            "code": error.code,
            "message": error.message,
            "details": error.details,
            "requestId": getattr(g, "request_id", uuid4().hex),
        }
    ), error.status


def not_found():
    raise ApiError(404, "NOT_FOUND", "找不到该记录。")


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(value):
    return (
        value.replace(tzinfo=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        if value
        else None
    )


def digest(value: str):
    return sha256(value.encode("utf-8")).hexdigest()


def from_local(value):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo or "T" not in value:
            raise ValueError
        return (
            parsed.replace(tzinfo=current_app.config["ZONE"]).astimezone(timezone.utc).replace(tzinfo=None)
        )
    except (ValueError, TypeError, OverflowError):
        raise ApiError(422, "INVALID_DATE", "请输入有效的本地截止时间。") from None


def time_range():
    return date_range(request.args.get("from"), request.args.get("to"))


def date_range(from_date, to_date):
    def bound(value, boundary):
        if value:
            try:
                day = date.fromisoformat(value)
            except ValueError:
                raise ApiError(422, "INVALID_DATE", "请选择有效的统计日期。") from None
            return from_local(datetime.combine(day, boundary).isoformat())
        return None

    start, end = bound(from_date, time.min), bound(to_date, time.max)
    if start and end and start > end:
        raise ApiError(422, "INVALID_DATE", "起始日期应早于结束日期。")
    return start, end


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_max_length=100_000)


def payload(schema):
    try:
        data = request.get_json()
        if isinstance(data, dict) and ops_actor() and "password" in schema.model_fields:
            # The independently verified Operations identity does not have a business password.
            data = {**data, "password": None}
        return schema.model_validate(data)
    except ValidationError as exc:
        issues = [
            {"path": ".".join(map(str, item["loc"])), "message": "该字段的格式或取值无效。"}
            for item in exc.errors(include_input=False)
        ]
        raise ApiError(422, "INVALID_INPUT", "请检查填写的内容。", {"issues": issues}) from None


def role_required(role=None, initial=False):
    def decorate(fn):
        @wraps(fn)
        def view(*args, **kwargs):
            if delegated := ops_actor():
                if role not in {None, delegated.role}:
                    raise ApiError(403, "OPS_BUSINESS_DENIED", "运维业务授权不涵盖此操作。")
                return fn(*args, **kwargs)
            if not current_user.is_authenticated:
                raise ApiError(401, "LOGIN_REQUIRED", "请先登录。")
            account = request.headers.get("X-Banira-Account")
            if account is not None and account != current_user.id:
                raise ApiError(401, "SESSION_CHANGED", "账号会话已切换，请重新登录。")
            if role and current_user.role != role:
                raise ApiError(403, "ROLE_REQUIRED", "当前账号无法执行此操作。")
            if not initial and current_user.must_change_password:
                raise ApiError(403, "PASSWORD_CHANGE_REQUIRED", "请先修改初始密码。")
            return fn(*args, **kwargs)

        view.banira_role = role
        return view

    return decorate


# Any fixed number: every writer takes this one PostgreSQL advisory lock.
WRITE_LOCK = 0x42414E49


def begin_write():
    """Starts a transaction that is the only writer, on SQLite and PostgreSQL alike.

    Banira's checks (deadlines, duplicate submissions, revisions) read and then write,
    so writes run one at a time: SQLite takes its write lock with BEGIN IMMEDIATE, and
    PostgreSQL takes a transaction-scoped advisory lock, released at commit or rollback.
    Reads never wait for either.
    """
    db.session.rollback()
    if db.engine.dialect.name == "postgresql":
        timeout = int(current_app.config["BUSY_TIMEOUT_MS"])
        db.session.execute(text(f"SET LOCAL lock_timeout = {timeout}"))
        db.session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": WRITE_LOCK})
    else:
        db.session.execute(text("BEGIN IMMEDIATE"))


def write(fn):
    @wraps(fn)
    def view(*args, **kwargs):
        begin_write()
        try:
            result = fn(*args, **kwargs)
            db.session.commit()
            return result
        except Exception:
            db.session.rollback()
            raise

    return view


def handle_db_error(error: OperationalError):
    db.session.rollback()
    if any(fragment in str(error.orig).lower() for fragment in ("locked", "busy", "lock timeout")):
        return error_response(ApiError(503, "DATABASE_BUSY", "作业服务繁忙，请稍后重试。"))
    current_app.logger.error("Database operation failed request_id=%s", getattr(g, "request_id", "unknown"))
    return error_response(ApiError(500, "INTERNAL_ERROR", "服务暂时无法完成操作。"))


def audit(action, target_type, target_id, actor=None, *, detail=None):
    actor_id = actor if actor is not None else getattr(current_user, "id", None)
    if delegated := ops_actor():
        actor_id = None
        detail = {**(detail or {}), "operations": {
            "actorId": delegated.actor, "teacherId": delegated.teacher, "reason": delegated.reason,
            "requestId": delegated.nonce,
        }}
    db.session.add(
        AuditLog(
            actor_id=actor_id, action=action, target_type=target_type, target_id=target_id, created_at=now(),
            detail=detail,
        )
    )


def pagination():
    page = request.args.get("page", 1, type=int)
    page_size = request.args.get("pageSize", 20, type=int)
    return max(1, min(page, 1_000_000)), max(1, min(page_size, 100))


def page_of(statement, mapper, *, scalars=True):
    page, size = pagination()
    total = db.session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    result = db.session.execute(statement.limit(size).offset((page - 1) * size))
    rows = result.scalars() if scalars else result
    return {"items": [mapper(row) for row in rows], "page": page, "pageSize": size, "total": total}
