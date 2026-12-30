import secrets
import unicodedata
from datetime import timedelta

from flask import current_app, g, request, session
from flask_login import LoginManager, current_user, login_user, logout_user
from sqlalchemy import delete, select, update
from werkzeug.security import check_password_hash, generate_password_hash

from .common import ApiError, begin_write, digest, now
from .models import AuthSession, LoginWindow, Preference, User, db
from .ops_permit import actor as ops_actor
from .ops_permit import gate as ops_gate
from .settings import current_settings

UI_ENGINES = ("md3e", "miuix", "html")

# Shared by teacher-created and teacher-reset student accounts.
STUDENT_INITIAL_PASSWORD = "123456"

login_manager = LoginManager()


def normalize_username(username):
    return unicodedata.normalize("NFKC", username).strip().casefold()


def make_password():
    return secrets.token_urlsafe(15)


def hash_password(value):
    if not 4 <= len(value) <= 256 or not value.strip():
        raise ApiError(422, "INVALID_PASSWORD", "密码须包含 4 至 256 个字符，不能全为空白。")
    return generate_password_hash(value)


def revoke_sessions(user):
    user.session_version += 1
    db.session.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now())
    )


def new_session(user):
    previous = session.get("sid")
    if isinstance(previous, str) and (old := db.session.get(AuthSession, digest(previous))):
        old.revoked_at = now()
    token = secrets.token_urlsafe(32)
    start = now()
    persistent = user.role == "teacher" and not user.must_change_password
    lifetime = timedelta(hours=current_app.config["SESSION_HOURS"])
    if persistent:
        lifetime = current_app.permanent_session_lifetime
    elif user.role == "student":
        lifetime = min(lifetime, timedelta(seconds=current_app.config["STUDENT_IDLE_SECONDS"]))
    db.session.add(
        AuthSession(
            id=digest(token),
            user_id=user.id,
            version=user.session_version,
            created_at=start,
            expires_at=start + lifetime,
        )
    )
    db.session.commit()
    session.clear()
    # Persist the same revocable session, never a secondary Flask-Login remember token.
    session.permanent = persistent
    login_user(user, remember=False, fresh=True)
    session["sid"] = token


def close_session():
    token = session.get("sid")
    if isinstance(token, str) and (record := db.session.get(AuthSession, digest(token))):
        record.revoked_at = now()
    db.session.commit()
    logout_user()
    session.clear()


@login_manager.user_loader
def load_user(user_id):
    token = session.get("sid")
    if not isinstance(token, str):
        return None
    record = db.session.get(AuthSession, digest(token))
    if not record or record.user_id != user_id or record.revoked_at or record.expires_at <= now():
        return None
    user = db.session.get(User, user_id)
    if not user or not user.active or user.session_version != record.version:
        return None
    return user


def student_session(*, activity_key=None):
    """Read the actual server deadline. Only the explicit, CSRF-protected activity route moves it."""
    record = db.session.get(AuthSession, digest(session["sid"]))
    current = now()
    if not record or record.revoked_at or record.expires_at <= current:
        raise ApiError(401, "LOGIN_REQUIRED", "登录已过期，请重新登录。")
    # This non-credential identifier stops a stale tab extending a newer login, even for the same pupil.
    key = digest("student-activity:" + record.id)
    if activity_key is not None:
        if activity_key != key:
            raise ApiError(401, "SESSION_CHANGED", "账号会话已切换，请重新登录。")
        record.expires_at = min(
            current + timedelta(seconds=current_app.config["STUDENT_IDLE_SECONDS"]),
            record.created_at + timedelta(hours=current_app.config["SESSION_HOURS"]),
        )
    return {"key": key, "remainingMs": max(0, int((record.expires_at - current).total_seconds() * 1000))}


def require_teaching_writer(owner_id):
    if g.get("mcp_teacher") is not None and g.get("recheck_mcp"):
        g.recheck_mcp()
        if g.mcp_teacher.id != owner_id:
            raise ApiError(403, "MCP_OWNER", "授权与教师账号不匹配。")
        return
    delegated = ops_actor()
    if delegated is None:
        if not load_user(owner_id):
            raise ApiError(401, "LOGIN_REQUIRED", "请先登录。")
        return
    try:
        ops_gate()
    except (OSError, ValueError):
        raise ApiError(403, "OPS_BUSINESS_DENIED", "运维业务授权无效或已过期。") from None
    owner = db.session.get(User, owner_id, populate_existing=True)
    if delegated.role != "teacher" or delegated.teacher != owner_id or owner is None or owner.role != "teacher":
        raise ApiError(403, "OPS_BUSINESS_DENIED", "运维业务授权不涵盖此操作。")


def rate_limit(username_key, ip, *, reauth=False):
    current = now()
    begin_write()
    db.session.execute(delete(LoginWindow).where(LoginWindow.expires_at <= current))
    throttled = False
    if reauth:
        keys = [(digest(f"reauth:account:{username_key}"), current_app.config["REAUTH_ATTEMPTS"]),
                (digest(f"reauth:ip:{ip}"), current_app.config["LOGIN_IP_ATTEMPTS"])]
    else:
        keys = [(digest(f"ip:{ip}"), current_app.config["LOGIN_IP_ATTEMPTS"]),
                (digest(f"account:{username_key}"), current_app.config["LOGIN_ACCOUNT_ATTEMPTS"]),
                (digest(f"user:{ip}:{username_key}"), current_app.config["LOGIN_ATTEMPTS"])]
    reservations = []
    for key, limit in keys:
        window = db.session.get(LoginWindow, key, populate_existing=True)
        if not window:
            window = LoginWindow(key=key, expires_at=current + timedelta(minutes=15), count=1)
            db.session.add(window)
        elif window.count >= limit:
            throttled = True
        else:
            window.count += 1
        reservations.append((key, window.expires_at))
    db.session.commit()
    if throttled:
        if reauth:
            raise ApiError(429, "REAUTH_RATE_LIMIT", "确认密码次数过多，请稍后再试。")
        raise ApiError(429, "LOGIN_RATE_LIMIT", "登录尝试次数过多，请稍后再试。")

    return reservations


def verify_reauthentication(password, role):
    """Check outside the write lock. The caller runs the returned check inside its write."""
    if delegated := ops_actor():
        def recheck_ops():
            try:
                ops_gate()
            except (OSError, ValueError):
                raise ApiError(403, "REAUTH_REQUIRED", "运维会话需要重新认证。") from None
            if not delegated.fresh or delegated.role != role:
                raise ApiError(403, "REAUTH_REQUIRED", "运维会话需要重新认证。")
        recheck_ops()
        return recheck_ops
    if not isinstance(password, str):
        raise ApiError(403, "REAUTH_REQUIRED", "请输入当前账号密码以确认操作。")
    user_id = current_user.id
    rate_limit(user_id, request.remote_addr, reauth=True)
    user = load_user(user_id)

    def require_valid(user):
        if user is None or user.role != role or user.must_change_password:
            raise ApiError(403, "REAUTH_REQUIRED", "请重新登录后确认操作。")

    require_valid(user)
    hashed, version = user.password_hash, user.session_version
    db.session.rollback()
    if not check_password_hash(hashed, password):
        raise ApiError(403, "REAUTH_REQUIRED", "请输入当前账号密码以确认操作。")

    def recheck():
        user = load_user(user_id)
        require_valid(user)
        if user.password_hash != hashed or user.session_version != version:
            raise ApiError(403, "REAUTH_REQUIRED", "账号凭据已更新，请重新登录。")

    return recheck


def verify_login(username, password, ip):
    key = normalize_username(username)
    reservations = rate_limit(key, ip)
    user = db.session.scalar(select(User).where(User.username_key == key))
    hashed = user.password_hash if user else current_app.extensions["banira_dummy_hash"]
    valid = check_password_hash(hashed, password)
    if not user or not user.active or not valid:
        raise ApiError(401, "INVALID_CREDENTIALS", "账号或密码不正确。")
    uid = user.id
    begin_write()
    user = db.session.get(User, uid)
    if not user or not user.active or user.password_hash != hashed:
        raise ApiError(401, "INVALID_CREDENTIALS", "账号或密码不正确。")
    # Reserve before hashing to bound concurrent attempts. Refund only this
    # successful check in its original windows under the session write lock.
    for window_key, expires in reservations:
        db.session.execute(update(LoginWindow).where(
            LoginWindow.key == window_key, LoginWindow.expires_at == expires, LoginWindow.count > 0,
        ).values(count=LoginWindow.count - 1))
    return user


def preferences(user_id):
    setting = db.session.get(Preference, user_id)
    return {
        "uiEngine": setting.ui_engine if setting and setting.ui_engine in UI_ENGINES else "md3e",
        "colorMode": setting.color_mode if setting else "system",
        "accent": setting.accent if setting else "violet",
        "colorStyle": setting.color_style if setting else "tonalSpot",
        "colorSpec": setting.color_spec if setting else "2025",
        "contrast": setting.contrast if setting else 0,
        "pureBlack": setting.pure_black if setting else False,
        "miuixMonet": setting.miuix_monet if setting else False,
        "fontScale": setting.font_scale if setting else 100,
        "animations": setting.animations if setting else True,
    }


def user_info(user):
    return {
        "id": user.id,
        "role": user.role,
        "username": user.username,
        "displayName": user.display_name,
        "mustChangePassword": user.must_change_password,
        "appearance": preferences(user.id),
        "avatarUrl": f"/api/v1/me/avatar/{user.avatar_id}" if user.avatar_id else None,
        "schoolTimeZone": current_app.config["SCHOOL_ZONE"],
        "personalDraftsAllowed": user.role == "student" and current_settings()["personalDrafts"],
        "studentSession": student_session() if user.role == "student" else None,
    }
