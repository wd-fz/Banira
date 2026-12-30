"""Credential-safe model administration and live connection diagnostics."""

from time import monotonic
from typing import Annotated

from flask import Blueprint
from pydantic import Field

from ..ai import configuration, metering
from ..ai.provider import OpenAICompatible, configured_endpoint
from ..common import ApiError, audit, role_required, write
from ..jobs import JobError
from ..models import AiConfiguration, SystemSettings, db, identifier
from ..settings import current_settings
from .admin import Authorize, confirm
from .ai import cancel_pending

bp = Blueprint("ai_admin", __name__)
PATH = "/admin/ai"


class AIUpdate(Authorize):
    revision: Annotated[int, Field(ge=0)]
    enabled: bool
    school: configuration.School


class AIProbe(Authorize):
    revision: Annotated[int, Field(ge=0)]
    profile: configuration.ModelProfile


def check_revision(revision):
    if current_settings()["revision"] != revision:
        raise ApiError(409, "SETTINGS_CONFLICT", "设置已被其他管理员更新，请刷新后重新检查。")


@bp.get(PATH)
@role_required("admin")
def dashboard():
    shared = current_settings()
    return {"revision": shared["revision"], "enabled": shared["aiEnabled"],
            "school": configuration.public_settings(), "usage": metering.statistics()}


@bp.put(PATH)
@role_required("admin")
@confirm(AIUpdate)
def save(body):
    check_revision(body.revision)
    configuration.persist(body.school, body.enabled)
    # A queued prompt must never leave for a different model after a configuration change.
    cancel_pending()
    settings = db.session.get(SystemSettings, 1)
    if settings is None:
        settings = SystemSettings(id=1, revision=0, values={})
        db.session.add(settings)
    settings.values = {**settings.values, "aiEnabled": body.enabled}
    settings.revision += 1
    audit("admin_ai_settings", "system", "1", detail={
        "reason": body.reason, "profiles": len(body.school.profiles), "enabled": body.enabled,
        "studentApproved": body.school.studentApproved,
    })
    return {"message": "AI 设置已保存，主站和后台任务已使用新配置。"}


@confirm(AIProbe)
def prepare_probe(body):
    check_revision(body.revision)
    item, keys = configuration.prepare(body.profile, db.session.get(AiConfiguration, 1))
    config = configuration.runtime(item, keys)
    identity = identifier()
    metering.open_meter(identity, config, "test")
    audit("admin_ai_test", "ai_meter", identity, detail={"reason": body.reason})
    return identity, config


@bp.post(PATH + "/test")
@role_required("admin")
def probe():
    identity, config = prepare_probe()
    db.session.remove()
    adapter = OpenAICompatible(configured_endpoint(config), config)
    # Even a one-word reply can require more than 128 reasoning tokens.
    budget = 128 if adapter.reasoning_effort in {"default", "none"} else 1024
    adapter.max_tokens = min(adapter.max_tokens, budget)
    model = metering.Metered(adapter, identity, config)
    start = monotonic()
    review = bool(adapter.moderation_model)
    try:
        model.complete("仅回复 OK。", {"message": "Banira 连接测试"}, structured=False)
        if review and model.flagged("这是一次教学服务连接测试。"):
            raise JobError("AI_MODERATION_UNAVAILABLE", retryable=False)
    except JobError as error:
        write(metering.close_meter)(identity, "FAILED")
        raise ApiError(422, error.code, {
            "AI_AUTH_ERROR": "模型服务拒绝认证，请检查 API 密钥和访问权限。",
            "AI_REASONING_REJECTED": "服务商拒绝了请求。请检查模型、推理强度和输出参数，或选择「跟随模型」重试。",
            "AI_OUTPUT_LIMIT": "回复超出测试上限。请降低推理强度或检查最大输出设置。",
            "AI_MODEL_NOT_FOUND": "请检查模型名称和 API 基础路径是否正确。",
            "AI_PROXY_BLOCKED": "代理主机的网络范围与设置不符，请检查内网选项。",
            "AI_PROXY_ERROR": "代理连接或 TLS 验证失败，请检查代理地址、认证和 CONNECT 权限。",
            "AI_DESTINATION_BLOCKED": "模型主机的网络范围与设置不符，禁止访问该地址。",
            "AI_TIMEOUT": "模型响应超时，请检查网络和超时设置。",
            "AI_RATE_LIMIT": "模型服务暂时限流，请稍后重试。",
            "AI_MODERATION_UNAVAILABLE": "对话连接正常，内容审核测试未通过，请检查审核模型和接口。",
        }.get(error.code, "未收到有效回复，请检查服务地址、证书和接口兼容性。")) from None
    write(metering.close_meter)(identity, "SUCCEEDED")
    elapsed = round((monotonic() - start) * 1000)
    target = "对话和内容审核" if review else "对话"
    channel = "代理" if config["AI_PROXY"] else "直连"
    return {"message": f"{target}测试通过，使用{channel}，耗时 {elapsed} 毫秒。"}
