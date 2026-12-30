"""One school configuration shared by web and worker. Only credentials are sealed."""

import base64
import json
from typing import Annotated, Literal

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from flask import current_app
from pydantic import Field, StringConstraints

from ..common import ApiError, Input
from ..models import AiConfiguration, db
from .provider import configured_endpoint, parse_address

ProfileId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,48}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, max_length=512)]
Daily = Annotated[int, Field(ge=1, le=1_000_000)]
Monthly = Annotated[int, Field(ge=1, le=100_000_000)]
Price = Annotated[float, Field(ge=0, le=1_000_000, allow_inf_nan=False)]
CREDENTIALS = {"apiKey", "proxyPassword"}


class ModelProfile(Input):
    id: ProfileId
    name: Name
    baseUrl: Address
    local: bool = False
    model: Name
    reasoningEffort: Literal["default", "none", "minimal", "low", "medium", "high", "xhigh", "max"] = Field(
        default="default", description="对话推理强度。default 省略 reasoning_effort，none 明确要求关闭推理。"
    )
    moderationModel: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    # Null/omitted keeps the previous value. An explicit empty string clears it.
    apiKey: Annotated[str, StringConstraints(max_length=2048, pattern=r"^[!-~]*$")] | None = None
    proxyUrl: Address = ""
    proxyLocal: bool = False
    proxyUser: Annotated[str, StringConstraints(strip_whitespace=True, max_length=128, pattern=r"^[^:\r\n]*$")] = ""
    proxyPassword: Annotated[str, StringConstraints(max_length=512)] | None = None
    timeoutSeconds: Annotated[int, Field(ge=2, le=30)] = 20
    maxOutputTokens: Annotated[int, Field(ge=256, le=8000)] = 2500
    dailyPerUser: Daily = 12
    monthlyRequests: Monthly = 1000
    inputPrice: Price | None = None
    outputPrice: Price | None = None
    currency: Literal["CNY", "USD"] = "CNY"


class Routes(Input):
    generation: ProfileId | None = None
    analytics: ProfileId | None = None
    comments: ProfileId | None = None
    learning: ProfileId | None = None


class School(Input):
    profiles: Annotated[list[ModelProfile], Field(max_length=16)]
    routes: Routes
    studentApproved: bool = False
    dailyPerUser: Daily
    monthlyRequests: Monthly
    pendingLimit: Annotated[int, Field(ge=1, le=1000)]
    retentionHours: Annotated[int, Field(ge=1, le=168)]


def cipher(item):
    # Bind the ciphertext to the destinations approved at save time. Copying it to
    # another profile or changing an address in a restored database invalidates it.
    fields = ("id", "baseUrl", "local", "proxyUrl", "proxyLocal", "proxyUser")
    identity = json.dumps([item[key] for key in fields], separators=(",", ":")).encode()
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
               info=b"banira/ai-credentials/v1/" + identity).derive(current_app.secret_key.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def legacy():
    """Only import an address previously approved by the deployment allowlist."""
    c = current_app.config
    endpoint = configured_endpoint(c)
    common = dict(dailyPerUser=c["AI_DAILY_PER_USER"], monthlyRequests=c["AI_MONTHLY_REQUESTS"])
    profiles = []
    if endpoint:
        profiles.append({
            **common, "id": "legacy", "name": "原有模型", "baseUrl": c["AI_BASE_URL"],
            "model": c["AI_MODEL"], "local": c["AI_LOCAL"], "moderationModel": c["AI_MODERATION_MODEL"],
            "timeoutSeconds": c["AI_TIMEOUT_SECONDS"], "maxOutputTokens": c["AI_MAX_OUTPUT_TOKENS"],
            "proxyUrl": "", "proxyLocal": False, "proxyUser": "", "inputPrice": None, "outputPrice": None,
            "currency": "CNY", "hasApiKey": bool(c["AI_API_KEY"]), "hasProxyPassword": False,
        })
    selected = "legacy" if endpoint else None
    return {
        **common, "profiles": profiles, "studentApproved": bool(endpoint and c["AI_STUDENT_APPROVED"]
                                                               and c["AI_MODERATION_MODEL"]),
        "routes": dict.fromkeys(Routes.model_fields, selected),
        "pendingLimit": c["AI_PENDING_LIMIT"], "retentionHours": c["AI_RETENTION_HOURS"],
    }


def settings():
    row = db.session.get(AiConfiguration, 1)
    return row.settings if row else legacy()


def credentials(row, item):
    if not row:
        return {"apiKey": current_app.config["AI_API_KEY"], "proxyPassword": ""}
    try:
        return json.loads(cipher(item).decrypt(row.credentials[item["id"]]))
    except (InvalidToken, KeyError, TypeError, ValueError):
        return None


def public_settings():
    row = db.session.get(AiConfiguration, 1)
    public = settings()
    return {
        **public, "managed": row is not None,
        "profiles": [{"reasoningEffort": "default", **p, "locked": credentials(row, p) is None}
                     for p in public["profiles"]],
    }


def validate(item, secrets):
    endpoint = parse_address(item["baseUrl"], local=item["local"])
    if not endpoint:
        raise ApiError(422, "AI_ADDRESS", "请填写完整的 API 基础地址，不含账号、参数或片段。公网服务须使用 HTTPS。")
    if not item["local"] and not secrets["apiKey"]:
        raise ApiError(422, "AI_KEY_REQUIRED", "公网模型需要 API 密钥。")
    if (item["inputPrice"] is None) != (item["outputPrice"] is None):
        raise ApiError(422, "AI_PRICE", "输入和输出单价请同时填写，或全部留空。")
    if item["proxyUrl"]:
        if endpoint.scheme != "https" or not parse_address(item["proxyUrl"], local=item["proxyLocal"], proxy=True):
            raise ApiError(422, "AI_PROXY_ADDRESS", "代理需要 HTTPS 模型地址。请单独填写代理协议、主机和端口，公网代理须使用 HTTPS。")
        if secrets["proxyPassword"] and not item["proxyUser"]:
            raise ApiError(422, "AI_PROXY_USER", "代理认证需要用户名。")
    elif item["proxyUser"] or secrets["proxyPassword"] or item["proxyLocal"]:
        raise ApiError(422, "AI_PROXY_ADDRESS", "直连时请清除代理设置。")


def prepare(profile, row):
    item = profile.model_dump(exclude=CREDENTIALS)
    previous = next((p for p in settings()["profiles"] if p["id"] == profile.id), None)
    # Older admin tabs omit this field when editing unrelated limits.
    if (previous and "reasoningEffort" not in profile.model_fields_set
            and previous["model"] == item["model"] and previous["baseUrl"] == item["baseUrl"]):
        item["reasoningEffort"] = previous.get("reasoningEffort", "default")
    saved = credentials(row, previous) if previous else {}
    secrets = {}
    for field, flag, binding in (
        ("apiKey", "hasApiKey", ("baseUrl", "local")),
        ("proxyPassword", "hasProxyPassword", ("proxyUrl", "proxyLocal", "proxyUser")),
    ):
        value = getattr(profile, field)
        if value is None and previous and previous[flag]:
            if saved is None or any(previous[k] != item[k] for k in binding):
                raise ApiError(422, "AI_REENTER_SECRET", "凭据已失效或连接地址已变更，请重新输入相应密钥或密码。")
            value = saved[field]
        secrets[field] = value or ""
        item[flag] = bool(value)
    validate(item, secrets)
    return item, secrets


def persist(school, enabled):
    row = db.session.get(AiConfiguration, 1)
    profiles, encrypted = {}, {}
    for profile in school.profiles:
        if profile.id in profiles:
            raise ApiError(422, "AI_DUPLICATE", "模型标识不能重复。")
        item, secrets = prepare(profile, row)
        profiles[profile.id] = item
        encrypted[profile.id] = cipher(item).encrypt(json.dumps(secrets).encode()).decode()
    routes = school.routes.model_dump()
    if any(key is not None and key not in profiles for key in routes.values()):
        raise ApiError(422, "AI_ROUTE", "请为各项用途选择已有模型或关闭该用途。")
    if school.studentApproved and not profiles.get(routes["learning"], {}).get("moderationModel"):
        raise ApiError(422, "AI_APPROVAL", "学生助手需要选择学习模型，并在该模型填写审核模型名称。")
    if enabled and not (school.studentApproved or any(routes[k] for k in ("generation", "analytics", "comments"))):
        raise ApiError(422, "AI_ROUTE", "启用前请至少为一项已开放的用途指定模型。")
    if not row:
        row = AiConfiguration(id=1, revision=0)
        db.session.add(row)
    row.settings = {**school.model_dump(exclude={"profiles"}), "profiles": list(profiles.values())}
    row.credentials = encrypted
    row.revision += 1


def runtime(item, secrets):
    host = parse_address(item["baseUrl"], local=item["local"]).host
    proxy = None
    if item["proxyUrl"]:
        proxy = (parse_address(item["proxyUrl"], local=item["proxyLocal"], proxy=True),
                 item["proxyUser"], secrets["proxyPassword"])
    return {
        "AI_BASE_URL": item["baseUrl"], "AI_ALLOWED_HOSTS": host, "AI_LOCAL": item["local"],
        "AI_API_KEY": secrets["apiKey"], "AI_MODEL": item["model"], "AI_PROXY": proxy,
        "AI_TIMEOUT_SECONDS": item["timeoutSeconds"], "AI_MAX_OUTPUT_TOKENS": item["maxOutputTokens"],
        "AI_REASONING_EFFORT": item.get("reasoningEffort", "default"),
        "AI_MODERATION_MODEL": item["moderationModel"], "profile": item,
    }


def resolve(feature):
    row = db.session.get(AiConfiguration, 1)
    if not row:
        c = current_app.config
        if feature == "learning" and not (c["AI_STUDENT_APPROVED"] and c["AI_MODERATION_MODEL"]):
            return None
        if "banira_ai_provider" not in current_app.extensions and not configured_endpoint(c):
            return None
        return {**{k: v for k, v in c.items() if k.startswith("AI_")}, "revision": 0, "profile": {
            "id": "legacy", "currency": "CNY", "inputPrice": None, "outputPrice": None,
            "dailyPerUser": c["AI_DAILY_PER_USER"], "monthlyRequests": c["AI_MONTHLY_REQUESTS"],
        }}
    if feature == "learning" and not row.settings["studentApproved"]:
        return None
    selected = row.settings["routes"][feature]
    for item in row.settings["profiles"]:
        if item["id"] == selected and (keys := credentials(row, item)) is not None:
            return {**runtime(item, keys), "revision": row.revision}
    return None


def usable():
    return any(resolve(k) is not None for k in Routes.model_fields)
