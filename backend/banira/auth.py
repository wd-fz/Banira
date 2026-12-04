import secrets
import unicodedata
from datetime import timedelta

from flask import current_app, session
from flask_login import LoginManager, login_user, logout_user
from sqlalchemy import delete, select, update
from werkzeug.security import check_password_hash, generate_password_hash

from .common import ApiError, begin_write, digest, now
from .models import AuthSession, LoginWindow, Preference, User, db
from .settings import current_settings

UI_ENGINES = ("md3e", "miuix", "konsta", "html")
UI_MATERIALS = ("frost", "liquid")

login_manager = LoginManager()


def normalize_username(username):
    return unicodedata.normalize("NFKC", username).strip().casefold()


def make_password():
    return secrets.token_urlsafe(15)


def hash_password(value):
    if not 10 <= len(value) <= 256 or not value.strip():
        raise ApiError(422, "INVALID_PASSWORD", "密码须包含 10 至 256 个字符。")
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
    db.session.add(
        AuthSession(
            id=digest(token),
            user_id=user.id,
            version=user.session_version,
            created_at=start,
            expires_at=start + timedelta(hours=current_app.config["SESSION_HOURS"]),
        )
    )
    db.session.commit()
    session.clear()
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


def rate_limit(username_key, ip):
    current = now()
    begin_write()
    db.session.execute(delete(LoginWindow).where(LoginWindow.expires_at <= current))
    throttled = False
    keys = [
        (digest(f"ip:{ip}"), current_app.config["LOGIN_IP_ATTEMPTS"]),
        (digest(f"user:{ip}:{username_key}"), current_app.config["LOGIN_ATTEMPTS"]),
    ]
    for key, limit in keys:
        window = db.session.get(LoginWindow, key)
        if not window:
            db.session.add(LoginWindow(key=key, expires_at=current + timedelta(minutes=15), count=1))
        elif window.count >= limit:
            throttled = True
        else:
            window.count += 1
    db.session.commit()
    if throttled:
        raise ApiError(429, "LOGIN_RATE_LIMIT", "登录尝试次数过多，请稍后再试。")


def verify_login(username, password, ip):
    key = normalize_username(username)
    rate_limit(key, ip)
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
    return user


def preferences(user_id):
    setting = db.session.get(Preference, user_id)
    return {
        "uiEngine": setting.ui_engine if setting and setting.ui_engine in UI_ENGINES else "md3e",
        "material": setting.ui_material if setting and setting.ui_material in UI_MATERIALS else "frost",
        "colorMode": setting.color_mode if setting else "system",
        "accent": setting.accent if setting else "violet",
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
    }
