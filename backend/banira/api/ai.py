"""Optional, expiring teaching AI requests with account and role isolation."""

from datetime import timedelta
from hashlib import sha256
from typing import Annotated, Literal

from flask import Blueprint
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import delete, func, inspect, select

from ..ai import configuration, metering, reports
from ..ai.provider import provider
from ..ai.teaching import checked_learning_text, checked_text, generate, learning_context, materials, study
from ..common import (
    ApiError,
    Input,
    audit,
    begin_write,
    iso,
    not_found,
    now,
    page_of,
    payload,
    role_required,
    write,
)
from ..hwf import canonical
from ..jobs import Handler, JobError, enqueue
from ..models import (
    AiConversation,
    AiRequest,
    AiUsage,
    BackgroundJob,
    Preference,
    SystemSettings,
    User,
    db,
    identifier,
)
from ..ops_permit import actor as ops_actor
from ..ops_permit import owner_id as teaching_owner_id
from ..settings import current_settings
from .editor import create, validate_size

bp = Blueprint("ai", __name__)
TEACHER = "/teacher/ai/generations"
STUDENT = "/student/ai/conversations"
Key = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Type = Literal["single_choice", "multiple_choice", "true_false", "fill_blank", "programming", "programming_full"]


class GenerationInput(Input):
    topic: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    scope: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""
    language: Literal["zh-CN", "en"] = "zh-CN"
    questionType: Type
    count: Annotated[int, Field(ge=1, le=10)] = 3
    difficulty: Annotated[int, Field(ge=1, le=5)] = 3
    scoreUnits: Annotated[int, Field(ge=1, le=100_000)] = 100
    materialIds: Annotated[list[Key], Field(max_length=8)] = []
    consent: bool


class AcceptInput(Input):
    questionIds: Annotated[list[Key], Field(min_length=1, max_length=10)]


class ConversationInput(Input):
    context: Literal["study", "review", "practice"] = "study"
    contextId: Key | None = None


class LearningInput(Input):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
    mode: Literal["hint", "explain", "code", "variation", "guided"] = "hint"
    step: Literal["read", "plan", "trace", "test"] | None = None
    consent: bool
    useHistory: bool = False
    include: list[Literal["question", "answer", "explanation"]] = Field(default_factory=list, max_length=3)
    previewRevision: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None


class LearningSettings(Input):
    allowed: bool


def enabled(feature="generation"):
    return current_settings()["aiEnabled"] and configuration.resolve(feature) is not None


def learning_enabled():
    return enabled("learning")


def learning_allowed(owner_id):
    preference = db.session.get(Preference, owner_id)
    return preference is None or preference.ai_learning_enabled


def require_enabled():
    if not enabled():
        raise ApiError(503, "AI_DISABLED", "学习助手暂未启用。仍可使用普通解析、个人练习和作业编辑。")


def require_learning():
    if not learning_enabled():
        raise ApiError(503, "AI_DISABLED", "学习助手暂未启用。仍可使用普通解析和个人练习。")
    if not learning_allowed(current_user.id):
        raise ApiError(403, "AI_LEARNING_DISABLED", "你已关闭 AI 学习助手，可从学习设置重新开启。")


def require_consent(value):
    if not value:
        raise ApiError(422, "AI_CONSENT_REQUIRED", "请确认发送的内容范围。")


def stop_job(item, *, metered=True):
    if metered:
        metering.close_meter(item.id, "CANCELLED")
    if item.job_id and (job := db.session.get(BackgroundJob, item.job_id)):
        if job.state in {"QUEUED", "RUNNING"}:
            job.state, job.lease_token, job.lease_until = "CANCELLED", None, None
            job.updated_at = now()


def cancel_pending(owner_id=None, *, metered=True):
    waiting = select(AiRequest).where(AiRequest.state == "PENDING")
    if owner_id is not None:
        waiting = waiting.where(AiRequest.owner_id == owner_id, AiRequest.kind == "learning")
    for item in db.session.scalars(waiting):
        stop_job(item, metered=metered)
        item.state, item.request = "CANCELLED", {}


def expire(*, metered=True):
    threshold = now()
    waiting = db.session.scalars(
        select(AiRequest).where(AiRequest.expires_at <= threshold, AiRequest.state == "PENDING")
    ).all()
    for item in waiting:
        stop_job(item, metered=metered)
    db.session.execute(delete(AiRequest).where(AiRequest.expires_at <= threshold))
    db.session.execute(delete(AiConversation).where(AiConversation.expires_at <= threshold))
    if metered:
        metering.cleanup(threshold)


def suspend_after_restore():
    if not inspect(db.engine).has_table("ai_requests"):
        return
    metered = inspect(db.engine).has_table("ai_meters")
    begin_write()
    cancel_pending(metered=metered)
    settings = db.session.get(SystemSettings, 1)
    if settings is not None and settings.values.get("aiEnabled"):
        settings.values = {**settings.values, "aiEnabled": False}
        settings.revision += 1
    expire(metered=metered)
    db.session.commit()


def reserve(owner_id):
    today = now().date().isoformat()
    month = today[:7] + "-01"
    config = configuration.settings()
    usage = db.session.get(AiUsage, (owner_id, today))
    if usage and usage.requests >= config["dailyPerUser"]:
        raise ApiError(429, "AI_QUOTA", "今日 AI 请求次数已用完。")
    school_total = db.session.scalar(
        select(func.coalesce(func.sum(AiUsage.requests), 0)).where(AiUsage.day >= month)
    )
    if school_total >= config["monthlyRequests"]:
        raise ApiError(429, "AI_QUOTA", "本月学校 AI 请求次数已用完。")
    count = db.session.scalar(select(func.count()).select_from(AiRequest).where(
        AiRequest.state == "PENDING", AiRequest.expires_at > now(),
    ))
    same_user = db.session.scalar(select(AiRequest.id).where(
        AiRequest.state == "PENDING", AiRequest.expires_at > now(), AiRequest.owner_id == owner_id,
    ).limit(1))
    if same_user or count >= config["pendingLimit"]:
        raise ApiError(429, "AI_PENDING_LIMIT", "已有 AI 请求正在处理，请稍后再试。")
    if usage:
        usage.requests += 1
    else:
        db.session.add(AiUsage(owner_id=owner_id, day=today, requests=1))


def deadline():
    return now() + timedelta(hours=configuration.settings()["retentionHours"])


def schedule_expiry(end):
    cleanup_at = end.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    enqueue("ai_expiry", cleanup_at.strftime("%Y-%m-%dT%H"), {}, available_at=cleanup_at)


def queue(kind, document, conversation=None):
    end = conversation.expires_at if conversation else deadline()
    if end <= now():
        not_found()
    config = configuration.resolve(kind)
    if not config or not current_settings()["aiEnabled"]:
        raise ApiError(503, "AI_DISABLED", "学校未启用该项 AI 服务。")
    reserve(teaching_owner_id())
    item = AiRequest(
        id=identifier(), owner_id=teaching_owner_id(), conversation_id=conversation.id if conversation else None,
        kind=kind, state="PENDING", model=config["AI_MODEL"] or "configured",
        request={**document, "configRevision": config["revision"],
                 "sessionVersion": db.session.get(User, teaching_owner_id()).session_version},
        created_at=now(), expires_at=end,
    )
    metering.open_meter(item.id, config, "guided" if document.get("mode") == "guided" else kind, item.owner_id)
    item.job_id = enqueue("ai_request", item.id, {"requestId": item.id}, max_attempts=1)
    schedule_expiry(end)
    db.session.add(item)
    return item


def request_summary(item):
    return {
        "id": item.id, "state": item.state, "createdAt": iso(item.created_at),
        "expiresAt": iso(item.expires_at), "errorCode": item.error_code,
    }


def generation(item, *, details=False):
    info = {**request_summary(item), "topic": item.request.get("topic", ""), "draftId": item.accepted_draft_id}
    if details:
        info["document"] = item.result
    return info


def owned_generation(task_id):
    item = db.session.get(AiRequest, task_id)
    if item is None or item.owner_id != teaching_owner_id() or item.kind != "generation" or item.expires_at <= now():
        not_found()
    return item


@bp.get("/ai/status")
@role_required()
def status():
    if delegated := ops_actor():
        return {"enabled": delegated.role == "teacher" and enabled()}
    if current_user.role == "student":
        approved = learning_enabled()
        if approved and not learning_allowed(current_user.id):
            return {"enabled": False, "canEnable": True}
        return {"enabled": approved}
    return {"enabled": current_user.role == "teacher" and enabled()}


@bp.get(TEACHER)
@role_required("teacher")
def generations():
    query = select(AiRequest).where(
        AiRequest.owner_id == teaching_owner_id(), AiRequest.kind == "generation", AiRequest.expires_at > now(),
    ).order_by(AiRequest.created_at.desc(), AiRequest.id)
    return {"enabled": enabled(), "items": page_of(query, generation)}


@bp.post(TEACHER)
@write
@role_required("teacher")
def new_generation():
    require_enabled()
    body = payload(GenerationInput)
    require_consent(body.consent)
    checked_text(body.topic)
    checked_text(body.scope)
    materials(teaching_owner_id(), body.materialIds)
    document = body.model_dump(exclude={"consent"})
    item = queue("generation", document)
    audit("request_ai_generation", "ai_request", item.id)
    return generation(item), 202


@bp.get(TEACHER + "/<task_id>")
@role_required("teacher")
def get_generation(task_id):
    return generation(owned_generation(task_id), details=True)


@bp.post(TEACHER + "/<task_id>/cancel")
@write
@role_required("teacher")
def cancel_generation(task_id):
    item = owned_generation(task_id)
    if item.state == "PENDING":
        stop_job(item)
        item.state = "CANCELLED"
        item.request = {"topic": item.request["topic"]}
    return generation(item)


@bp.post(TEACHER + "/<task_id>/accept")
@write
@role_required("teacher")
def accept_generation(task_id):
    item = owned_generation(task_id)
    body = payload(AcceptInput)
    if item.accepted_draft_id:
        return {"draftId": item.accepted_draft_id}
    if item.state != "SUCCEEDED":
        raise ApiError(409, "AI_OUTPUT_PENDING", "请等待生成完成。")
    selected = set(body.questionIds)
    questions = [question for question in item.result["questions"] if question["id"] in selected]
    if len(questions) != len(selected):
        not_found()
    document = {**item.result, "questions": questions}
    validate_size(document)
    draft = create(document)
    db.session.flush()
    item.state = "ACCEPTED"
    item.accepted_draft_id = draft.id
    audit("accept_ai_generation", "homework_draft", draft.id)
    return {"draftId": draft.id}


def conversation_summary(item):
    return {"id": item.id, "context": item.context, "contextId": item.context_id,
            "createdAt": iso(item.created_at), "expiresAt": iso(item.expires_at)}


def owned_conversation(conversation_id):
    item = db.session.get(AiConversation, conversation_id)
    if item is None or item.owner_id != current_user.id or item.expires_at <= now():
        not_found()
    return item


@bp.get(STUDENT)
@role_required("student")
def conversations():
    query = select(AiConversation).where(
        AiConversation.owner_id == current_user.id, AiConversation.expires_at > now(),
    ).order_by(AiConversation.created_at.desc(), AiConversation.id)
    return {"enabled": learning_enabled(), "allowed": learning_allowed(current_user.id),
            "items": page_of(query, conversation_summary)}


@bp.patch("/student/ai/settings")
@write
@role_required("student")
def learning_settings():
    body = payload(LearningSettings)
    preference = db.session.get(Preference, current_user.id)
    if preference is None:
        preference = Preference(user_id=current_user.id)
        db.session.add(preference)
    preference.ai_learning_enabled = body.allowed
    if not body.allowed:
        cancel_pending(current_user.id)
    return {"allowed": body.allowed}


@bp.post(STUDENT)
@write
@role_required("student")
def new_conversation():
    require_learning()
    body = payload(ConversationInput)
    learning_context(current_user.id, body.context, body.contextId)
    expire()
    if db.session.scalar(select(func.count()).select_from(AiConversation).where(
        AiConversation.owner_id == current_user.id,
    )) >= 20:
        raise ApiError(429, "AI_CONVERSATION_LIMIT", "请先删除不再需要的学习记录。")
    item = AiConversation(
        id=identifier(), owner_id=current_user.id, context=body.context, context_id=body.contextId,
        created_at=now(), expires_at=deadline(),
    )
    db.session.add(item)
    schedule_expiry(item.expires_at)
    return conversation_summary(item), 201


def message(item):
    return {
        **request_summary(item), "text": item.request.get("text"),
        "mode": item.request.get("mode"), "step": item.request.get("step"), "reply": item.result,
    }


@bp.get(STUDENT + "/<conversation_id>")
@role_required("student")
def get_conversation(conversation_id):
    item = owned_conversation(conversation_id)
    preview = learning_preview(item)
    available = learning_enabled() and learning_allowed(item.owner_id)
    query = select(AiRequest).where(
        AiRequest.conversation_id == item.id, AiRequest.expires_at > now(),
    ).order_by(AiRequest.created_at.desc(), AiRequest.id)
    return {**conversation_summary(item), "enabled": available,
            "preview": preview if available else None, "messages": page_of(query, message)}


@bp.delete(STUDENT + "/<conversation_id>")
@write
@role_required("student")
def delete_conversation(conversation_id):
    item = owned_conversation(conversation_id)
    for task in db.session.scalars(select(AiRequest).where(
        AiRequest.conversation_id == item.id, AiRequest.state == "PENDING",
    )):
        stop_job(task)
    db.session.execute(delete(AiRequest).where(AiRequest.conversation_id == item.id))
    db.session.delete(item)
    return {"message": "学习记录已清除。"}


def learning_preview(item, before=None):
    context, available = learning_context(item.owner_id, item.context, item.context_id)
    history = recent_turns(item, before or now())
    data = {"context": context, "attachments": available, "history": history}
    return {**data, "revision": sha256(canonical(data)).hexdigest()}


def check_selection(preview, include, revision):
    if (include and not revision) or (revision and revision != preview["revision"]):
        raise ApiError(409, "AI_PREVIEW_CHANGED", "学习内容已变化，请刷新页面并重新检查。")
    if not set(include).issubset(preview["attachments"]):
        raise ApiError(422, "AI_CONTEXT_DENIED", "无法附上未公开或含个人信息的内容。")


def add_learning(item, mode, body):
    require_learning()
    if (mode == "guided") != bool(body.step):
        raise ApiError(422, "AI_GUIDED_STEP", "分步编程辅导需要选择当前步骤。")
    checked_learning_text(body.text, db.session.get(User, item.owner_id))
    preview = learning_preview(item)
    check_selection(preview, body.include, body.previewRevision)
    # Pin the actual preview, not an attachment supplied by the client. Keep
    # only field names and a revision while waiting for the worker.
    return queue("learning", {
        "text": body.text, "mode": mode, "step": body.step, "useHistory": body.useHistory,
        "include": body.include, "previewRevision": preview["revision"],
    }, item)


@bp.post(STUDENT + "/<conversation_id>/messages")
@role_required("student")
@write
def ask(conversation_id):
    body = payload(LearningInput)
    require_consent(body.consent)
    task = add_learning(owned_conversation(conversation_id), body.mode, body)
    return message(task), 202


@bp.post(STUDENT + "/<conversation_id>/practice-drafts")
@role_required("student")
@write
def practice_draft(conversation_id):
    body = payload(LearningInput)
    require_consent(body.consent)
    task = add_learning(owned_conversation(conversation_id), "variation", body)
    return message(task), 202


@bp.post(STUDENT + "/<conversation_id>/messages/<task_id>/cancel")
@write
@role_required("student")
def cancel_message(conversation_id, task_id):
    item = owned_conversation(conversation_id)
    task = db.session.get(AiRequest, task_id)
    if task is None or task.conversation_id != item.id:
        not_found()
    if task.state == "PENDING":
        stop_job(task)
        task.state = "CANCELLED"
        task.request = {}
    return message(task)


def confirm_owner(item):
    owner = db.session.get(User, item.owner_id)
    expected = "student" if item.kind == "learning" else "teacher"
    return (owner is not None and owner.active and owner.role == expected
            and owner.session_version == item.request["sessionVersion"]
            and (expected != "student" or learning_allowed(owner.id)))


def can_process(item):
    selected = configuration.resolve(item.kind)
    return (current_settings()["aiEnabled"] and selected is not None
            and selected["revision"] == item.request.get("configRevision") and confirm_owner(item))


def recent_turns(item, before):
    student = db.session.get(User, item.owner_id)
    previous = db.session.scalars(select(AiRequest).where(
        AiRequest.owner_id == item.owner_id,
        AiRequest.conversation_id == item.id,
        AiRequest.kind == "learning",
        AiRequest.state == "SUCCEEDED",
        AiRequest.created_at < before,
        AiRequest.expires_at > now(),
    ).order_by(AiRequest.created_at.desc(), AiRequest.id).limit(2)).all()
    history = []
    for row in reversed(previous):
        try:
            question = checked_learning_text(row.request["text"], student)
            reply = checked_learning_text(row.result["text"], student)
        except ApiError:
            continue
        history.append({"question": question[:600], "reply": reply[:600]})
    return history


def process(content):
    task_id = content["requestId"]
    item = db.session.get(AiRequest, task_id)
    if item is None or item.state != "PENDING" or item.expires_at <= now():
        return None
    if not can_process(item):
        raise JobError("AI_DISABLED", retryable=False)
    kind = item.kind
    config = configuration.resolve(kind)
    params = dict(item.request)
    params.pop("sessionVersion")
    params.pop("configRevision")
    history = []
    try:
        if kind == "generation":
            context = materials(item.owner_id, params.pop("materialIds"))
        elif kind in {"analytics", "comments"}:
            context = reports.checked_project(item.owner_id, kind, params)
        else:
            convo = db.session.get(AiConversation, item.conversation_id)
            if convo is None:
                not_found()
            checked_learning_text(params["text"], db.session.get(User, convo.owner_id))
            preview = learning_preview(convo, item.created_at)
            include = params.get("include", [])
            check_selection(preview, include, params.get("previewRevision"))
            context = {**preview["context"], **{key: preview["attachments"][key] for key in include}}
            if params.get("useHistory"):
                history = preview["history"]
    except ApiError:
        raise JobError("AI_CONTEXT_DENIED", retryable=False) from None
    db.session.remove()
    model = metering.Metered(provider(config), task_id, config)
    if kind == "generation":
        result, usage = generate(model, params, context)
    elif kind in {"analytics", "comments"}:
        result, usage = reports.render(model, kind, context)
    else:
        result, usage = study(model, params["text"], params["mode"], context, history, params.get("step"))
    return lambda: save_result(task_id, result, usage)


def save_result(task_id, result, usage):
    item = db.session.get(AiRequest, task_id)
    if item is None or item.state != "PENDING" or item.expires_at <= now():
        return
    if not can_process(item):
        fail_task({"requestId": task_id}, "AI_DISABLED")
        return
    if item.kind == "learning":
        conversation = db.session.get(AiConversation, item.conversation_id)
        try:
            learning_context(item.owner_id, conversation.context, conversation.context_id)
        except ApiError:
            fail_task({"requestId": task_id}, "AI_CONTEXT_DENIED")
            return
    if item.kind in {"analytics", "comments"}:
        try:
            reports.checked_project(item.owner_id, item.kind, item.request)
        except ApiError:
            fail_task({"requestId": task_id}, "AI_CONTEXT_DENIED")
            return
    item.result = result
    item.state = "SUCCEEDED"
    metering.close_meter(task_id, item.state)
    item.input_tokens, item.output_tokens = usage.input_tokens, usage.output_tokens


def fail_task(content, code):
    item = db.session.get(AiRequest, content["requestId"])
    if item and item.state == "PENDING":
        item.state, item.error_code = "FAILED", code
        metering.close_meter(item.id, item.state)


handler = Handler(process, fail_task)
expiry_handler = Handler(lambda _: expire)
