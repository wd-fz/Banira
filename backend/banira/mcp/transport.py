"""Stateless MCP Streamable HTTP, single JSON response mode (no SSE stream)."""

import json
import re
from datetime import timedelta

from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import func, select

from ..common import ApiError, begin_write, digest, iso, now
from ..models import McpGrant, McpPending, db, identifier
from .catalog import DOWNLOAD, INSTRUCTIONS, PROMPTS, RESOURCES, catalog, guide, resource
from .oauth import cleanup, event, guard, no_store, origin, valid
from .tools import execute, problem, validate

rpc = Blueprint("teacher_mcp", __name__)
rpc.after_request(no_store)
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")


def tool_list(grant):
    result = []
    if "authoring_guide" in grant.tools:
        result.append(
            {
                "name": "authoring_guide",
                "description": "HWF 出题示例与步骤。",
                "inputSchema": {"type": "object", "additionalProperties": False},
                "annotations": {"readOnlyHint": True},
            }
        )
    for op in catalog().values():
        if op.name in grant.tools:
            result.append(
                {
                    "name": op.name,
                    "inputSchema": op.schema,
                    "description": op.description
                    + ("须教师在网站确认后执行。" if op.confirm and not grant.full_access else ""),
                    "annotations": {"readOnlyHint": op.read, "destructiveHint": op.confirm},
                }
            )
    return {"tools": result}


def result(value, *, error=False, file=False):
    data = value if isinstance(value, dict) else {"value": value}
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if not file and len(text) > 60000:
        return result(
            {"error": "结果过大，请使用分页或 select 选择部分数据。写操作可能已生效，请先核实。"},
            error=True,
        )
    return {"isError": error, "content": [{"type": "text", "text": text}], "structuredContent": data}


def queue(grant, op, args):
    cleanup()
    if (
        db.session.scalar(
            select(func.count())
            .select_from(McpPending)
            .where(McpPending.grant_id == grant.id, McpPending.receipt.is_(None))
        )
        >= 10
    ):
        raise problem("请先在网站处理待确认操作。")
    item = McpPending(
        id=identifier(),
        grant_id=grant.id,
        tool=op.name,
        arguments=args,
        expires_at=now() + timedelta(minutes=10),
    )
    db.session.add(item)
    event(grant, "pending", op.name)
    response = result(
        {
            "pending": item.id,
            "executed": False,
            "receipt": "banira://approvals/" + item.id,
            "expiresAt": iso(item.expires_at),
            "message": "请求尚未执行，请教师在个人设置的 MCP 服务中核对并确认。随后读取 receipt 资源，勿重复提交。",
            "url": origin() + "/login?mcp=pending",
        }
    )
    db.session.commit()
    return response


def call(grant, params):
    name, args = params.get("name"), params.get("arguments", {})
    if not isinstance(name, str) or name not in grant.tools:
        return result({"error": "工具不存在或未授权。"}, error=True)
    op = catalog().get(name)
    try:
        if name == "authoring_guide":
            if args != {}:
                raise problem("此工具无需参数。")
            value = guide()
        elif op:
            validate(op, args)
            if op.confirm and not grant.full_access:
                return queue(grant, op, args)
            gid = grant.id
            # Release SQLite before the teacher handler starts its own transaction.
            db.session.commit()
            value = execute(gid, op, args)
        else:
            raise problem("工具不可用。")
    except ApiError as exc:
        event(grant, "failed", name)
        db.session.commit()
        return result({"error": exc.message, "code": exc.code}, error=True)
    event(grant, "success", name)
    db.session.commit()
    return result(value, file=name in DOWNLOAD)


def dispatch(grant, method, params):
    if method == "initialize":
        version = params.get("protocolVersion")
        return {
            "protocolVersion": version if version in VERSIONS else VERSIONS[0],
            "serverInfo": {"name": "banira-teacher", "version": "1.0.0"},
            "instructions": INSTRUCTIONS
            + (
                "当前连接拥有完整教师权限，所有操作直接生效。"
                if grant.full_access
                else "按工具说明处理需要网页确认的操作。"
            ),
            "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return tool_list(grant)
    if method == "tools/call":
        return call(grant, params)
    if method == "resources/templates/list":
        return {
            "resourceTemplates": [
                {
                    "uriTemplate": "banira://approvals/{id}",
                    "name": "本连接的操作回执",
                    "mimeType": "application/json",
                }
            ]
        }
    if method == "resources/list":
        return {
            "resources": [
                {"uri": key, "name": value, "mimeType": "application/json"}
                for key, value in RESOURCES.items()
                if "authoring_guide" in grant.tools
            ]
        }
    if method == "resources/read":
        key = params.get("uri")
        if isinstance(key, str) and re.fullmatch(r"banira://approvals/[a-f0-9]{32}", key):
            item = db.session.get(McpPending, key.rsplit("/", 1)[1])
            if item and item.grant_id == grant.id and item.expires_at > now() and item.tool in grant.tools:
                data = item.receipt or {"status": "pending"}
                return {
                    "contents": [
                        {
                            "uri": key,
                            "mimeType": "application/json",
                            "text": json.dumps(data, ensure_ascii=False),
                        }
                    ]
                }
        if isinstance(key, str) and key in RESOURCES and "authoring_guide" in grant.tools:
            return {
                "contents": [
                    {
                        "uri": key,
                        "mimeType": "application/json",
                        "text": json.dumps(resource(RESOURCES[key]), ensure_ascii=False),
                    }
                ]
            }
        raise problem("资源不存在或未授权。")
    if method == "prompts/list":
        return {"prompts": [{"name": key, "description": value} for key, value in PROMPTS.items()]}
    if method == "prompts/get":
        name = params.get("name")
        if isinstance(name, str) and name in PROMPTS:
            return {"messages": [{"role": "user", "content": {"type": "text", "text": PROMPTS[name]}}]}
        raise problem("提示词不存在。")
    return None


def error(code, message, key=None):
    return jsonify(jsonrpc="2.0", id=key, error={"code": code, "message": message})


@rpc.route("/mcp", methods=["POST", "GET", "DELETE"])
def endpoint():
    guard()
    if request.method != "POST":
        return "", 405, {"Allow": "POST"}
    if request.args:
        return error(-32600, "No query parameters allowed"), 400
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", ""), re.I)
    grant = match and db.session.scalar(select(McpGrant).where(McpGrant.access_hash == digest(match[1])))
    if not valid(grant) or grant.access_until <= now():
        challenge = f'Bearer resource_metadata="{origin()}/.well-known/oauth-protected-resource/mcp"'
        return {"error": "invalid_token"}, 401, {"WWW-Authenticate": challenge}
    if request.mimetype != "application/json":
        return error(-32600, "Expected application/json"), 415
    if not all(request.accept_mimetypes[mime] for mime in ("application/json", "text/event-stream")):
        return error(-32600, "Accept application/json and text/event-stream"), 406
    if request.headers.get("MCP-Protocol-Version", VERSIONS[1]) not in VERSIONS:
        return error(-32600, "Unsupported MCP version"), 400
    request.max_content_length = current_app.config["MAX_JSON_BYTES"]
    body = request.get_json(silent=True)
    if body is None:
        return error(-32700, "Parse error"), 400
    if (
        not isinstance(body, dict)
        or body.get("jsonrpc") != "2.0"
        or not isinstance(body.get("method"), str)
    ):
        return error(-32600, "Invalid request"), 400
    if "id" not in body:
        return "", 202
    key = body["id"]
    if type(key) not in (str, int):
        return error(-32600, "Invalid request id"), 400
    params = body.get("params", {})
    if not isinstance(params, dict):
        return error(-32602, "Invalid params", key)
    if body["method"] == "tools/call" or not grant.last_used:
        begin_write()
        grant = db.session.scalar(select(McpGrant).where(McpGrant.access_hash == digest(match[1])))
        if not valid(grant) or grant.access_until <= now():
            return {"error": "invalid_token"}, 401
        grant.last_used = now()
        if body["method"] != "tools/call":
            db.session.commit()
    try:
        value = dispatch(grant, body["method"], params)
    except ApiError as exc:
        return error(-32602, exc.message, key)
    if value is None:
        return error(-32601, "Method not found", key)
    return jsonify(jsonrpc="2.0", id=key, result=value)
