"""Bind allowlisted operations to existing Flask teacher handlers in process."""

import base64
import hashlib
from io import BytesIO

from flask import Request, current_app, g, request, session
from jsonschema import Draft202012Validator
from werkzeug.exceptions import HTTPException

from ..auth import login_manager
from ..common import ApiError
from ..models import McpGrant, User, db
from .catalog import DOWNLOAD
from .oauth import valid


def problem(message):
    return ApiError(422, "MCP_TOOL", message)


@login_manager.request_loader
def internal_teacher(_request):
    # Only the isolated in-process context below sets this attribute.
    return g.get("mcp_teacher")


def validate(op, arguments):
    issue = next(Draft202012Validator(op.schema).iter_errors(arguments), None)
    if issue:
        where = ".".join(str(part) for part in issue.path) or "arguments"
        raise problem(f"参数不符合工具定义，请检查 {where} 的 {issue.validator} 约束。")
    for key in op.uploads:
        if key in arguments:
            try:
                base64.b64decode(arguments[key]["base64"], validate=True)
            except ValueError:
                raise problem("文件 Base64 编码无效。") from None


def invoke(grant_id, op, path, params, kwargs, approved):
    # No external HTTP, forwarded headers, client cookies or user-supplied URL.
    # Approval alone may carry the real browser session for business reauthentication.
    app = current_app._get_current_object()
    browser = dict(session) if approved else {}
    request_id = g.request_id
    inner = Request.from_values(
        path=path,
        base_url=app.config["APP_ORIGIN"],
        method=op.method,
        query_string=params,
        environ_overrides={"REMOTE_ADDR": request.remote_addr},
        **kwargs,
    )
    with app.app_context(), app.request_context(inner.environ):
        g.request_id = request_id
        rule = request.url_rule
        if not rule or getattr(app.view_functions[rule.endpoint], "banira_role", None) != "teacher":
            raise problem("此工具不可用。")

        def recheck():
            grant = db.session.get(McpGrant, grant_id, populate_existing=True)
            if (
                not valid(grant)
                or op.name not in grant.tools
                or (op.confirm and not grant.full_access) != approved
            ):
                raise problem("授权已失效，请重新连接。")
            if not approved:
                g.mcp_teacher = db.session.get(User, grant.owner_id)
                if op.name == "download_export" and grant.full_access:
                    g.mcp_export_check = recheck
            else:
                from ..auth import load_user

                if not load_user(grant.owner_id):
                    raise problem("请重新登录后确认。")

        session.update(browser)
        recheck()
        g.recheck_mcp = recheck
        try:
            response = app.make_response(app.dispatch_request())
        except HTTPException:
            raise problem("无法处理请求，请检查参数。") from None
        try:
            if response.status_code >= 400:
                raise problem("操作失败，请检查数据和权限。")
            if op.name in DOWNLOAD:
                response.direct_passthrough = False
                content = response.get_data()
                return {
                    "mimeType": response.mimetype,
                    "size": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "base64": base64.b64encode(content).decode(),
                }
            return response.get_json()
        finally:
            response.close()


def execute(grant_id, op, arguments, *, approved=False, password=None):
    args = dict(arguments)
    pointer = args.pop("select", "")
    window = args.pop("window", None)
    path = op.path.format(**{k: args.pop(k) for k in op.path_keys})
    params = {k: args.pop(k) for k in op.query_keys if k in args}
    kwargs = {}
    if op.uploads:
        for key in op.uploads:
            if key in args:
                item = args[key]
                args[key] = (BytesIO(base64.b64decode(item["base64"], validate=True)), item["filename"])
        kwargs["data"] = args
    elif op.name == "download_export":
        kwargs["json"] = {"password": password}
    elif op.method != "GET":
        kwargs["json"] = args
    data = invoke(grant_id, op, path, params, kwargs, approved)
    if not approved and isinstance(data, dict):
        if credentials := data.pop("credentials", None):
            data["accounts"] = [record["username"] for record in credentials]
            data["mustChangePassword"] = False
    if op.name == "list_versions":
        for version in data["versions"]:
            version.pop("html", None)  # Short-lived sandbox URLs are browser-only.
    if not pointer and op.name == "list_assignments":
        data.pop("versionQuestions", None)
    if not pointer and op.name == "analytics":
        overview = data["overview"]
        for group in overview["classes"]:
            group["studentCount"] = len(group.pop("students"))
        data = overview
    if not pointer and op.name in {"assignment_analytics", "student_analytics"}:
        for field in ("classes", "assignments", "students"):
            data.pop(field, None)
    view = project(data, pointer)
    if window:
        if not isinstance(view, list):
            raise problem("window 需配合 select 选择数组。")
        start = window.get("offset", 0)
        return {"total": len(view), "offset": start, "items": view[start : start + window["limit"]]}
    return view


def project(value, pointer):
    if not pointer:
        return value
    if not pointer.startswith("/"):
        raise problem("select 应为以 / 开头的 JSON Pointer。")
    try:
        for item in pointer[1:].split("/"):
            key = item.replace("~1", "/").replace("~0", "~")
            if isinstance(value, list) and key.isdecimal():
                value = value[int(key)]
            elif isinstance(value, dict):
                value = value[key]
            else:
                raise KeyError()
    except (KeyError, IndexError):
        raise problem("select 指定的字段不存在。") from None
    return value
