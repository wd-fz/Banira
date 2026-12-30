from pathlib import Path
from typing import Annotated, Literal

import pyvips
from flask import Blueprint, current_app, request, send_from_directory
from flask_login import current_user
from flask_wtf.csrf import generate_csrf
from pydantic import Field, StringConstraints, model_validator
from werkzeug.security import check_password_hash

from ..auth import (
    close_session,
    hash_password,
    load_user,
    new_session,
    preferences,
    rate_limit,
    revoke_sessions,
    student_session,
    user_info,
    verify_login,
)
from ..common import ApiError, Input, audit, begin_write, not_found, payload, role_required, write
from ..models import Preference, User, db, identifier

bp = Blueprint("account", __name__)
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Password = Annotated[str, StringConstraints(min_length=1, max_length=256)]


class Login(Input):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    password: Password


class StudentActivity(Input):
    key: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Profile(Input):
    displayName: Name


class PasswordChange(Input):
    currentPassword: Password
    newPassword: Password = Field(description="学生、教师和普通管理员密码至少 4 位，不能全为空白。")


class Appearance(Input):
    uiEngine: Literal["md3e", "miuix", "html"] | None = Field(
        default=None, description="界面引擎。旧客户端省略此字段时保留已保存的引擎，响应总会返回当前引擎。"
    )
    colorMode: Literal["system", "light", "dark"]
    accent: str = Field(pattern=r"^(violet|teal|blue|#[0-9a-fA-F]{6})$", description="预设主题色或六位十六进制种子色。")
    colorStyle: Literal[
        "tonalSpot", "neutral", "vibrant", "expressive", "rainbow", "fruitSalad", "monochrome", "fidelity", "content"
    ] = "tonalSpot"
    colorSpec: Literal["2021", "2025"] = Field(
        default="2025", description="首选规范。柔和、中性、鲜艳、表现力支持 2025，其他风格使用 2021。"
    )
    contrast: int = Field(default=0, ge=0, le=100, description="Material 对比度增强百分比，0 为标准。")
    pureBlack: bool = False
    miuixMonet: bool = False
    fontScale: int = Field(default=100, ge=90, le=125, multiple_of=5, description="界面字号百分比。")
    animations: bool

    @model_validator(mode="before")
    @classmethod
    def discard_retired_preference(cls, value):
        # A tab loaded before the upgrade may still send the retired preference.
        if isinstance(value, dict) and "material" in value:
            return {key: item for key, item in value.items() if key != "material"}
        return value


@bp.get("/auth/csrf")
def csrf():
    return {"csrfToken": generate_csrf()}


@bp.post("/auth/login")
def login():
    body = payload(Login)
    user = verify_login(body.username, body.password, request.remote_addr or "unknown")
    audit("login", "user", user.id, actor=user.id)
    new_session(user)
    return user_info(user)


@bp.post("/auth/logout")
@role_required(initial=True)
def logout():
    begin_write()
    close_session()
    return {"message": "已退出登录。"}


@bp.post("/auth/activity")
@write
@role_required("student", initial=True)
def activity():
    return student_session(activity_key=payload(StudentActivity).key)


@bp.get("/auth/me")
def me():
    return user_info(current_user) if current_user.is_authenticated else {"viewer": None}


@bp.patch("/me")
@write
@role_required()
def update_me():
    body = payload(Profile)
    current_user.display_name = body.displayName
    return user_info(current_user)


@bp.post("/me/password")
@role_required(initial=True)
def password():
    body = payload(PasswordChange)
    uid = current_user.id
    rate_limit(uid, request.remote_addr, reauth=True)
    old_hash = current_user.password_hash
    if not check_password_hash(old_hash, body.currentPassword):
        raise ApiError(422, "WRONG_PASSWORD", "当前密码不正确。")
    new_hash = hash_password(body.newPassword)
    begin_write()
    user = db.session.get(User, uid)
    if not user or not user.active or user.password_hash != old_hash or not load_user(uid):
        raise ApiError(409, "SESSION_CHANGED", "账号凭据已变更，请重新登录。")
    user.password_hash = new_hash
    user.must_change_password = False
    revoke_sessions(user)
    audit("change_password", "user", uid)
    new_session(user)
    return user_info(user)


@bp.get("/me/preferences")
@role_required()
def appearance():
    return preferences(current_user.id)


@bp.put("/me/preferences")
@write
@role_required()
def set_appearance():
    body = payload(Appearance)
    setting = db.session.get(Preference, current_user.id)
    if setting is None:
        setting = Preference(user_id=current_user.id)
        db.session.add(setting)
    if body.uiEngine is not None:
        setting.ui_engine = body.uiEngine
    setting.color_mode = body.colorMode
    setting.accent = body.accent.lower()
    # Old tabs and the minimal interface can send just the original fields.
    for field, column in (
        ("colorStyle", "color_style"), ("colorSpec", "color_spec"), ("contrast", "contrast"),
        ("pureBlack", "pure_black"), ("miuixMonet", "miuix_monet"), ("fontScale", "font_scale"),
    ):
        if field in body.model_fields_set:
            setattr(setting, column, getattr(body, field))
    setting.animations = body.animations
    db.session.flush()
    return preferences(current_user.id)


def _avatar_webp(contents: bytes) -> bytes:
    # Only invoke the three approved decoders. A filename or MIME header cannot
    # opt an upload into a different loader (such as SVG or TIFF).
    if contents.startswith(b"\x89PNG\r\n\x1a\n"):
        load = pyvips.Image.pngload_buffer
    elif contents.startswith(b"\xff\xd8"):
        load = pyvips.Image.jpegload_buffer
    elif contents.startswith(b"RIFF") and contents[8:12] == b"WEBP":
        load = pyvips.Image.webpload_buffer
    else:
        raise ValueError
    image = load(contents, access="sequential", fail_on="error")
    if max(image.width, image.height) > 4096:
        raise ValueError
    thumb = image.thumbnail_image(384, height=384, size="down", no_rotate=True)
    return bytes(thumb.webpsave_buffer(Q=86, keep=pyvips.ForeignKeep.NONE))


@bp.post("/me/avatar")
@role_required()
def avatar_upload():
    file = request.files.get("file")
    if not file:
        raise ApiError(422, "MISSING_FILE", "请选择头像文件。")
    limit = current_app.config["MAX_AVATAR_BYTES"]
    contents = file.stream.read(limit + 1)
    if len(contents) > limit:
        raise ApiError(413, "FILE_TOO_LARGE", "头像文件超过大小限制。")
    try:
        clean = _avatar_webp(contents)
    except (pyvips.Error, ValueError):
        raise ApiError(422, "INVALID_AVATAR", "请选择有效的 PNG、JPEG 或 WebP 图片。") from None

    uid = current_user.id
    folder = Path(current_app.config["DATA_DIR"], "avatars")
    folder.mkdir(exist_ok=True)
    asset = identifier()
    temporary = folder / f".{asset}.tmp"
    destination = folder / f"{asset}.webp"
    old = None
    try:
        temporary.write_bytes(clean)
        begin_write()
        if not load_user(uid):
            raise ApiError(401, "LOGIN_REQUIRED", "请先登录。")
        old = current_user.avatar_id
        temporary.replace(destination)
        current_user.avatar_id = asset
        db.session.commit()
    except Exception:
        db.session.rollback()
        temporary.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        raise
    if old:
        (folder / f"{old}.webp").unlink(missing_ok=True)
    return user_info(current_user)


@bp.get("/me/avatar/<asset>")
@role_required()
def avatar_get(asset):
    if current_user.avatar_id != asset:
        not_found()
    return send_from_directory(
        Path(current_app.config["DATA_DIR"], "avatars"), f"{asset}.webp", mimetype="image/webp"
    )
