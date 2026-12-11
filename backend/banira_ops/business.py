"""Forward only registered Owner business methods to the private service."""

import json
import re
import time
from functools import cache
from pathlib import Path
from secrets import token_hex
from urllib.error import HTTPError, URLError
from urllib.parse import unquote
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from flask import Response, current_app, g, request
from werkzeug.exceptions import HTTPException
from werkzeug.routing import Map, Rule

from banira.ops_capabilities import business_capabilities
from banira.ops_wire import HEADER, IDENTIFIER, SHARED, body_digest, location, seal

from . import store
from .auth import deny, require_session

MAX_RESPONSE = 128 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


@cache
def routes():
    entries = [
        Rule(row.path, methods=[row.method], endpoint=(row.role, row.reauth))
        for row in business_capabilities()
    ]
    entries.extend(Rule(path, methods=["GET"], endpoint=("teacher", False)) for path in SHARED)
    return Map(entries).bind("localhost")


def private_request(path, headers, body, method):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    target = Request("http://ops-business:5000" + path, data=body or None, headers=headers, method=method)
    try:
        reply = opener.open(target, timeout=75)
    except HTTPError as failure:
        reply = failure
    except (OSError, URLError):
        deny("OPS_BUSINESS_UNAVAILABLE", 503)
    with reply:
        try:
            data = reply.read(MAX_RESPONSE + 1)
        except OSError:
            deny("OPS_BUSINESS_UNAVAILABLE", 503)
        if len(data) > MAX_RESPONSE:
            deny("OPS_BUSINESS_RESPONSE_TOO_LARGE", 502)
        response_headers = {
            name: reply.headers[name] for name in (
                "Content-Type", "Content-Disposition", "X-Request-Id", "Retry-After", "X-Banira-Ops-Change-Count",
            )
            if name in reply.headers
        }
        return Response(data, status=reply.status, headers=response_headers)


def register_business(app):
    @app.route("/api/v1/<path:_path>", methods=["GET", "POST", "PATCH", "PUT", "DELETE"])
    @require_session("owner")
    def business(_path):
        try:
            workspace, fresh = routes().match(request.path, request.method)[0]
        except HTTPException:
            deny("OPS_BUSINESS_ROUTE_UNAVAILABLE", 404)
        if fresh and g.ops_session["fresh_until"] <= int(time.time()):
            deny("OPS_REAUTH_REQUIRED")
        teacher = request.headers.get("X-Banira-Ops-Teacher", "") if workspace == "teacher" else None
        if teacher is not None and not IDENTIFIER.fullmatch(teacher):
            deny("OPS_TEACHER_SCOPE_REQUIRED", 422)
        reason = unquote(request.headers.get("X-Banira-Ops-Reason", "")).strip()
        body = request.get_data(cache=True)
        media = request.headers.get("Content-Type", "")
        if request.is_json and body:
            decoded = request.get_json(silent=True)
            if isinstance(decoded, dict):
                if isinstance(decoded.get("reason"), str) and not reason:
                    reason = decoded["reason"].strip()
                if "password" in decoded:
                    decoded["password"] = None
                    body = json.dumps(decoded, separators=(",", ":"), ensure_ascii=False).encode()
        if request.method != "GET" and (not 4 <= len(reason) <= 160 or not reason.isprintable()):
            deny("OPS_BUSINESS_REASON_REQUIRED", 422)
        try:
            key = Path(current_app.config["OPS_BUSINESS_KEY"]).read_text(encoding="ascii").strip()
            if len(key) != 64:
                raise ValueError("Operations key length")
            key = bytes.fromhex(key)
        except (OSError, ValueError):
            deny("OPS_BUSINESS_UNAVAILABLE", 503)
        path = location(request.path, request.query_string)
        if not re.fullmatch(r"/api/v1/[A-Za-z0-9_./-]+", request.path) or any(c in path for c in "\r\n\\"):
            deny("OPS_BUSINESS_ROUTE_UNAVAILABLE", 404)
        envelope = {
            "schemaVersion": 1, "audience": current_app.config["OPS_INSTANCE"],
            "nonce": token_hex(16), "actor": g.ops_user["id"], "role": "owner",
            "workspace": workspace, "teacher": teacher, "reason": reason,
            "expires": int(time.time()) + 20, "fresh": fresh,
            "method": request.method, "path": path, "bodyDigest": body_digest(body), "contentType": media,
        }
        headers = {HEADER: seal(envelope, key)}
        if host := current_app.extensions.get("ops_business_host"):
            headers["Host"] = host
        if media:
            headers["Content-Type"] = media
        sender = current_app.config.get("OPS_BUSINESS_SENDER", private_request)
        with store() as db:
            db.execute(
                "INSERT INTO business_audit (id, at, actor, teacher, method, path, reason) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (envelope["nonce"], int(time.time()), envelope["actor"], teacher, request.method, request.path[:512], reason[:160]),
            )
        response = sender(path, headers, body, request.method)
        count = response.headers.pop("X-Banira-Ops-Change-Count", "")
        with store() as db:
            db.execute("UPDATE business_audit SET status=?, changes=? WHERE id=?",
                       (response.status_code, int(count) if re.fullmatch(r"[0-9]{1,3}", count) else None, envelope["nonce"]))
        return response
