"""First-party teacher controls, protected by browser session, CSRF and account binding."""

import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from flask import Blueprint, request
from flask_login import current_user
from pydantic import Field
from sqlalchemy import delete, func, select

from ..auth import verify_reauthentication
from ..common import ApiError, Input, begin_write, digest, iso, not_found, now, payload, role_required
from ..models import (
    Assignment,
    AuditLog,
    ClassMember,
    ClassRoom,
    Homework,
    McpFlow,
    McpGrant,
    McpPending,
    Question,
    Submission,
    User,
    Version,
    db,
    identifier,
)
from .catalog import catalog
from .oauth import FLOW_COOKIE, SCOPES, audience, cleanup, event, guard, valid
from .tools import execute, validate

account = Blueprint("teacher_connections", __name__)


class Access(Input):
    name: str = Field(default="", max_length=80)
    tools: list[str] = Field(default_factory=list, max_length=160)
    days: int = Field(default=30, ge=1, le=90)
    password: str = Field(default="", max_length=256)
    flow: str | None = None
    deny: bool = False
    fullAccess: bool = False


class Decision(Input):
    approve: bool
    password: str | None = Field(default=None, max_length=256)


@account.before_request
@role_required()
def teacher_session():
    guard()
    if current_user.role != "teacher":
        raise ApiError(403, "ROLE_REQUIRED", "仅教师本人可以管理 MCP。")


def flow_for(key):
    if not key:
        return None
    nonce = request.cookies.get(FLOW_COOKIE)
    flow = db.session.get(McpFlow, key) if nonce and digest(nonce) == key else None
    if not flow or flow.expires_at <= now():
        raise ApiError(400, "MCP_EXPIRED", "授权请求过期或已切换，请从客户端重新连接。")
    return flow


def tools_for(scope):
    return {"authoring_guide"} | {
        op.name for op in catalog().values() if SCOPES[0 if op.read else 1] in scope.split()
    }


def owned(key):
    grant = db.session.get(McpGrant, key)
    if not valid(grant) or grant.owner_id != current_user.id:
        not_found()
    return grant


def review(item):
    # Resolve human-readable targets on the trusted website, scoped to the
    # signed-in teacher. Never trust display names supplied by the client.
    args = item.arguments.copy()
    targets = []
    owner = current_user.id
    if key := args.get("versionId"):
        version = db.session.scalar(
            select(Version).join(Homework).where(Version.id == key, Homework.owner_id == owner)
        )
        if version:
            count, total = db.session.execute(
                select(func.count(), func.sum(Question.max_units)).where(Question.version_id == version.id)
            ).one()
            targets.append(f"作业《{version.title}》第 {version.number} 版，{count} 题，共 {(total or 0) / 100:g} 分")
    if key := args.get("assignment_id"):
        assignment = db.session.scalar(select(Assignment).where(Assignment.id == key, Assignment.owner_id == owner))
        if assignment:
            targets.append(f"已发布作业《{assignment.title}》")
    classes = args.get("classIds") or [args.get("class_id") or args.get("classId")]
    if item.tool == "transfer_students":
        classes = [args["class_id"], args["targetClassId"]]
        pupils = db.session.scalars(
            select(User).join(ClassMember, ClassMember.student_id == User.id)
            .join(ClassRoom, ClassRoom.id == ClassMember.class_id)
            .where(ClassRoom.owner_id == owner, ClassRoom.id == args["class_id"],
                   User.id.in_(args["studentIds"]), User.role == "student")
            .order_by(User.username_key)
        )
        targets.extend(f"学生 {pupil.display_name}（{pupil.username}）" for pupil in pupils)
    if classes[0]:
        groups = db.session.scalars(
            select(ClassRoom).where(ClassRoom.id.in_(classes), ClassRoom.owner_id == owner)
        )
        for group in groups:
            label = "班级"
            if item.tool == "transfer_students":
                label = "原班" if group.id == args["class_id"] else "目标班级"
            targets.append(f"{label} {group.grade or ''} {group.name}")
    if key := args.get("submission_id"):
        work = db.session.execute(
            select(Assignment.title, User.display_name, User.username, Submission.revision)
            .select_from(Submission)
            .join(Assignment, Assignment.id == Submission.assignment_id)
            .join(User, User.id == Submission.student_id)
            .where(Submission.id == key, Assignment.owner_id == owner)
        ).first()
        if work:
            targets.append(
                f"《{work.title}》 {work.display_name}（{work.username}），当前修订 {work.revision}"
            )
    if key := args.get("student_id"):
        pupil = db.session.scalar(
            select(User).where(User.created_by == owner, User.role == "student", User.id == key)
        )
        if pupil:
            targets.append(f"学生 {pupil.display_name}（{pupil.username}）")
    if item.tool in {"publish_assignment", "schedule_assignment", "edit_schedule", "retry_schedule"}:
        if args.get("title"):
            targets.append(f"显示名称《{args['title']}》")
        labels = {"question": "逐题提交后", "submission": "整份交卷后", "deadline": "截止后"}
        timing = labels.get(args.get("solutionPolicy", "question"), "按发布规则")
        retry = "答错可再试一次，按最终得分计分" if args.get("allowRetry") else "不允许重试"
        targets.append(f"{timing}公开答案，{retry}")
    if item.tool == "publish_assignment":
        targets.append(
            f"预计 {args['expectedAudienceCount']} 人，截止时间 " + (args.get("deadlineLocal") or "不限")
        )
    if op := catalog().get(item.tool):
        for field in op.uploads:
            if field in args:
                file = args[field]
                data = base64.b64decode(file["base64"])
                args[field] = {
                    "filename": file["filename"],
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
    return {"targets": targets, "arguments": args}


@account.get("")
def dashboard():
    flow = flow_for(request.args.get("flow"))
    grants = {
        item.id: item
        for item in db.session.scalars(
            select(McpGrant).where(McpGrant.owner_id == current_user.id, McpGrant.expires_at > now())
        )
        if valid(item) and (item.access_hash or item.access_until > now())
    }
    pending = db.session.scalars(
        select(McpPending)
        .where(McpPending.grant_id.in_(grants), McpPending.expires_at > now(), McpPending.receipt.is_(None))
        .order_by(McpPending.expires_at)
    )
    events = db.session.scalars(
        select(AuditLog)
        .where(AuditLog.actor_id == current_user.id, AuditLog.target_type == "mcp_grant")
        .order_by(AuditLog.created_at.desc())
        .limit(50)
    )
    return {
        "url": audience(),
        "consent": {"id": flow.id, "name": flow.name, "callback": flow.callback, "scope": flow.scope}
        if flow
        else None,
        "tools": [{"name": "authoring_guide", "label": "出题示例与规则", "mode": "read"}]
        + [
            {
                "name": op.name,
                "label": op.description.split("。")[0],
                "mode": "read" if op.read else "confirm" if op.confirm else "write",
            }
            for op in catalog().values()
        ],
        "connections": [
            {
                "id": item.id,
                "name": item.name,
                "tools": item.tools,
                "fullAccess": item.full_access,
                "oauth": bool(item.client_id),
                "scope": item.scope,
                "expiresAt": iso(item.expires_at),
                "lastUsed": iso(item.last_used),
            }
            for item in grants.values()
        ],
        "pending": [
            {
                "id": item.id,
                "name": grants[item.grant_id].name,
                "tool": item.tool,
                **review(item),
                "expiresAt": iso(item.expires_at),
            }
            for item in pending
        ],
        "events": [{"at": iso(item.created_at), "action": item.action, **item.detail} for item in events],
    }


def redirect_result(flow, **fields):
    if flow.state:
        fields["state"] = flow.state
    separator = "&" if "?" in flow.callback else "?"
    db.session.delete(flow)
    db.session.commit()
    return {"redirect": flow.callback + separator + urlencode(fields)}


def checked(body, scope):
    allowed = tools_for(scope)
    if body.fullAccess:
        if not set(SCOPES) <= set(scope.split()) or (body.tools and set(body.tools) != allowed):
            raise ApiError(422, "MCP_SCOPE", "完整教师权限需要同时授权全部读写工具。")
        return sorted(allowed)
    if not body.tools or not set(body.tools) <= allowed:
        raise ApiError(422, "MCP_SCOPE", "请在可用权限内选择至少一项工具。")
    return sorted(set(body.tools))


@account.post("")
def issue():
    body = payload(Access)
    if body.deny:
        begin_write()
        flow = flow_for(body.flow)
        if not flow:
            not_found()
        return redirect_result(flow, error="access_denied")
    recheck = verify_reauthentication(body.password, "teacher")
    begin_write()
    recheck()
    cleanup()
    flow = flow_for(body.flow)
    scope = flow.scope if flow else " ".join(SCOPES)
    name = flow.name if flow else body.name.strip()
    if not name:
        raise ApiError(422, "MCP_NAME", "请填写设备名称。")
    secret = secrets.token_urlsafe(32)
    end = now() + timedelta(days=body.days)
    grant = McpGrant(
        id=identifier(),
        owner_id=current_user.id,
        version=current_user.session_version,
        audience=audience(),
        name=name,
        scope=scope,
        tools=checked(body, scope),
        full_access=body.fullAccess,
        expires_at=end,
        access_until=now() + timedelta(seconds=90) if flow else end,
    )
    if flow:
        grant.client_id, grant.callback, grant.challenge = flow.client_id, flow.callback, flow.challenge
        grant.code_hash = digest(secret)
    else:
        grant.access_hash = digest(secret)
    db.session.add(grant)
    event(grant, "authorize" if flow else "create")
    if flow:
        return redirect_result(flow, code=secret)
    db.session.commit()
    return {"token": secret, "id": grant.id}


@account.put("/connections/<key>")
def permissions(key):
    body = payload(Access)
    recheck = verify_reauthentication(body.password, "teacher")
    begin_write()
    recheck()
    grant = owned(key)
    grant.tools = checked(body, grant.scope)
    grant.full_access = body.fullAccess
    db.session.execute(delete(McpPending).where(McpPending.grant_id == key))
    event(grant, "permissions")
    db.session.commit()
    return {"message": "权限已更新，原待确认操作已取消。"}


@account.delete("/connections/<key>")
def revoke(key):
    begin_write()
    grant = owned(key)
    event(grant, "revoke")
    db.session.delete(grant)
    db.session.commit()
    return {"message": "连接已撤销。"}


@account.post("/pending/<key>")
def decide(key):
    body = payload(Decision)
    begin_write()
    item = db.session.get(McpPending, key)
    if not item or item.receipt is not None or item.expires_at <= now():
        not_found()
    grant = owned(item.grant_id)
    op = catalog().get(item.tool)
    if not op or not op.confirm or grant.full_access or op.name not in grant.tools:
        not_found()
    validate(op, item.arguments)
    gid, args = grant.id, item.arguments
    event(grant, "approve" if body.approve else "deny", item.tool)
    item.arguments = {}
    item.receipt = {"status": "executing" if body.approve else "denied"}
    # Consume before execution. A timeout or duplicate click must not run it twice.
    db.session.commit()

    def finish(status, data=None):
        begin_write()
        pending = db.session.get(McpPending, key)
        if pending:
            # Only stable identifiers and counters can be read by the client.
            keys = (
                "id",
                "templateId",
                "versionId",
                "draftId",
                "revision",
                "audienceCount",
                "validCount",
                "errorCount",
            )
            safe = {
                k: data[k] for k in keys if isinstance(data, dict) and isinstance(data.get(k), (str, int))
            }
            pending.receipt = {"status": status, "result": safe}
            pending.expires_at = now() + timedelta(minutes=10)
            event(grant, status, op.name)
        db.session.commit()

    if not body.approve:
        return {"message": "已拒绝。"}
    try:
        result = execute(gid, op, args, approved=True, password=body.password)
    except ApiError:
        finish("failed")
        raise
    finish("success", result)
    return {"message": "已执行。", "result": result}
