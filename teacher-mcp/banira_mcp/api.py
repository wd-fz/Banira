"""Authenticated adapter for the existing, same-origin teacher API."""

import hashlib
import ipaddress
import json
import ssl
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from jsonschema import Draft202012Validator

from . import local
from .catalog import DOWNLOAD
from .local import Problem


def origin(value):
    value = value.strip()
    try:
        url = urlsplit(value)
        if (
            url.username is not None
            or url.password is not None
            or not url.hostname
            or url.path not in ("", "/")
            or url.query
            or url.fragment
            or "\\" in value
            or not value.isascii()
            or any(ord(c) < 33 for c in value)
            or any(c in value for c in "%?#")
        ):
            raise ValueError()
        if url.scheme != "https":
            if url.scheme != "http" or not (
                url.hostname == "localhost" or ipaddress.ip_address(url.hostname).is_loopback
            ):
                raise ValueError()
        if url.port == 0 or url.netloc.endswith(":"):
            raise ValueError()
        return str(httpx.URL(value)).rstrip("/")
    except (httpx.InvalidURL, ValueError):
        raise Problem("请输入学校主站 HTTPS 地址，不含路径。仅本机回环地址可用 HTTP。") from None


def require_teacher(viewer):
    if viewer.get("role") != "teacher" or viewer.get("mustChangePassword"):
        raise Problem("需要有效的教师账号。请先在网页完成初始改密，再用 banira-mcp login 登录。")


def cookie_name(site):
    return "__Host-banira_session" if site.startswith("https:") else "banira_session"


def client(profile):
    site = origin(profile["origin"])
    context = ssl.create_default_context()
    if profile.get("ca"):
        context.load_verify_locations(cadata=profile["ca"])

    def attach_cookie(req):
        # Preserve a newer cookie issued by the CSRF endpoint in this client.
        if "cookie" in profile and "cookie" not in req.headers:
            req.headers["Cookie"] = cookie_name(site) + "=" + profile["cookie"]

    return httpx.Client(
        base_url=site,
        event_hooks={"request": [attach_cookie]},
        verify=context,
        follow_redirects=False,
        timeout=60,
        trust_env=False,
        headers={"Origin": site, "Referer": site + "/", "User-Agent": "Banira-Teacher-MCP/0.1"},
    )


def request(http, method, path, **kwargs):
    headers = {}
    if method != "GET":
        headers["X-CSRF-Token"] = request(http, "GET", "/api/v1/auth/csrf")["csrfToken"]
    with http.stream(method, path, headers=headers, **kwargs) as response:
        data = bytearray()
        for block in response.iter_bytes(chunk_size=65536):
            if len(data) + len(block) > 64 * 1024**2:
                raise Problem("响应超过 64 MiB，请缩小范围。操作可能已生效，请先查状态。")
            data.extend(block)
        if response.is_redirect:
            raise Problem("已拒绝重定向。请检查主站地址。")
        if response.status_code == 401 and path == "/api/v1/auth/login":
            raise Problem("登录失败，请检查教师账号和密码。")
        if response.status_code == 401:
            raise Problem("会话已失效。请在终端重新运行 banira-mcp login 并重启连接。")
        if not response.is_success:
            try:
                error = json.loads(data)["error"]
                detail = {key: error[key] for key in ("code", "message", "requestId") if key in error}
                issues = (error.get("details") or {}).get("issues")
                if issues:
                    detail["issues"] = issues[:12]
            except (KeyError, TypeError, ValueError):
                detail = {}
            raise Problem(f"HTTP {response.status_code} " + json.dumps(detail, ensure_ascii=False)[:2000])
        if "attachment" in response.headers.get("Content-Disposition", "").lower():
            return bytes(data)
        if not response.headers.get("content-type", "").startswith("application/json"):
            raise Problem("主站未返回预期的数据类型。")
        return json.loads(data)


def login(site, username, password, ca=None):
    profile = {"origin": origin(site), "nonce": local.handle()}
    if ca:
        profile["ca"] = Path(ca).read_text(encoding="ascii")
    with client(profile) as http:
        user = request(http, "POST", "/api/v1/auth/login", json={"username": username, "password": password})
        try:
            require_teacher(user)
        except Problem:
            request(http, "POST", "/api/v1/auth/logout")
            raise
        profile["cookie"] = http.cookies[cookie_name(profile["origin"])]
        profile["owner"] = hashlib.sha256((profile["origin"] + "/" + user["id"]).encode()).hexdigest()
        profile["username"] = user["username"]
        local.store(local.session_file(), profile)
    return profile


def validate(op, arguments):
    issue = next(Draft202012Validator(op.schema).iter_errors(arguments), None)
    if issue:
        where = ".".join(str(part) for part in issue.path) or "arguments"
        raise Problem(f"参数不符合工具定义，请检查 {where} 的 {issue.validator} 约束。")
    if len(json.dumps(arguments, ensure_ascii=False).encode()) > 2 * 1024**2:
        raise Problem("请求超过 2 MiB。")


def project(value, pointer):
    if not pointer:
        return value
    if not pointer.startswith("/"):
        raise Problem("select 应为以 / 开头的 JSON Pointer。")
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
        raise Problem("select 指定的字段不存在。") from None
    return value


def deliver(op, data):
    if not isinstance(data, bytes):
        raise Problem("未收到附件。请检查导出任务的状态。")
    suffix = ".xlsx"
    if op.name == "export_grades_csv":
        suffix = ".csv"
    elif op.name in {"export_draft", "export_version"}:
        suffix = ".zip" if data.startswith(b"PK") else ".json"
    name = f"{op.name}-{local.handle()}{suffix}"
    local.create(local.folder("downloads") / name, data)
    return {
        "file": name,
        "directory": "~/.banira-mcp/downloads",
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def execute(profile, op, arguments, *, password=None):
    validate(op, arguments)
    args = dict(arguments)
    pointer = args.pop("select", "")
    window = args.pop("window", None)
    path = op.path.format(**{k: args.pop(k) for k in op.path_keys})
    params = {k: args.pop(k) for k in op.query_keys if k in args}
    kwargs = {}
    if op.uploads:
        kwargs["files"] = {k: local.upload(profile, args.pop(k)) for k in op.uploads if k in args}
        kwargs["data"] = args
    elif op.name == "download_export":
        if not password:
            raise Problem("请在终端验证密码。")
        kwargs["json"] = {"password": password}
    elif args:
        kwargs["json"] = args
    elif op.method != "GET":
        kwargs["json"] = {}
    with client(profile) as http:
        require_teacher(request(http, "GET", "/api/v1/auth/me"))
        data = request(http, op.method, path, params=params, **kwargs)
    if op.name in DOWNLOAD:
        return deliver(op, data)
    if not isinstance(data, (dict, list)):
        raise Problem("主站返回格式错误。")
    if isinstance(data, dict) and "credentials" in data:
        key = local.save_record("credentials", profile, data.pop("credentials"))
        data["localReceipt"] = f"请教师本人在本机终端运行 banira-mcp credentials {key}，不要复制密码到对话。"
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
            raise Problem("window 需配合 select 选择数组。")
        start = window.get("offset", 0)
        return {"total": len(view), "offset": start, "items": view[start : start + window["limit"]]}
    return view


def context(profile, op, args):
    """Resolve opaque IDs from the authenticated server before requesting consent."""
    if op.name in {"publish_assignment", "schedule_assignment", "edit_schedule", "retry_schedule"}:
        with client(profile) as http:
            require_teacher(request(http, "GET", "/api/v1/auth/me"))
            options = request(http, "GET", "/api/v1/teacher/assignments")
        versions = {v["id"]: v["text"] for v in options["versions"]}
        groups = {v["id"]: v["text"] for v in options["classes"]}
        if args["versionId"] not in versions or not set(args["classIds"]) <= groups.keys():
            raise Problem("版本或班级已不可用，请重新加载发布选项。")
        return {
            "作业": versions[args["versionId"]],
            "班级": [groups[k] for k in args["classIds"]],
            "截止时间": args.get("deadlineAt") or args.get("deadlineLocal") or "无截止时间",
        }
    if op.name in {"save_grades", "rejudge_submission"}:
        with client(profile) as http:
            require_teacher(request(http, "GET", "/api/v1/auth/me"))
            work = request(http, "GET", "/api/v1/teacher/submissions/" + args["submission_id"])
        return {"作业": work["assignmentTitle"], "学生": work["studentName"], "当前修订": work["revision"]}
    return {}
