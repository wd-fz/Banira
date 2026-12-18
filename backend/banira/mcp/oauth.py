"""Public OAuth clients. Every connection requires explicit browser consent."""

import re
import secrets
from base64 import urlsafe_b64encode
from datetime import timedelta
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

from flask import Blueprint, current_app, redirect, request
from itsdangerous import BadData, URLSafeSerializer
from sqlalchemy import delete, select

from ..common import ApiError, audit, begin_write, digest, now
from ..http_security import ambiguous_fields
from ..models import LoginWindow, McpFlow, McpGrant, McpPending, User, db
from ..ops_permit import actor

public = Blueprint("mcp_oauth", __name__)
SCOPES = ["teacher.read", "teacher.write"]
FLOW_COOKIE = "banira_mcp_consent"
FLOW_PATH = "/api/v1/me/mcp"


def origin():
    return current_app.config["APP_ORIGIN"]


def audience():
    return origin() + "/mcp"


def secure(url):
    parts = urlsplit(url)
    return parts.scheme == "https" or (
        parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"}
    )


def guard():
    if actor() or not secure(origin()) or request.headers.get("Origin", origin()) != origin():
        raise ApiError(403, "MCP_ORIGIN", "请使用学校主站 HTTPS 地址连接。")


def no_store(response):
    response.headers["Cache-Control"] = "no-store"
    return response


public.after_request(no_store)


@public.before_request
def check_request():
    guard()
    request.max_content_length = 16384
    if ambiguous_fields(form=True):
        return {"error": "invalid_request"}, 400


def cleanup():
    db.session.execute(
        delete(McpGrant).where(McpGrant.code_hash.is_not(None), McpGrant.access_until <= now())
    )
    for table in (McpPending, McpFlow, McpGrant):
        db.session.execute(delete(table).where(table.expires_at <= now()))


def throttle():
    # Isolate public OAuth limits from school sign-in and password checks.
    begin_write()
    key = digest(f"mcp:{request.endpoint}:{request.remote_addr}")
    item = db.session.get(LoginWindow, key)
    if not item:
        item = LoginWindow(key=key, expires_at=now(), count=0)
        db.session.add(item)
    if item.expires_at <= now():
        item.expires_at, item.count = now() + timedelta(minutes=1), 0
    if item.count >= 120:
        raise ApiError(429, "MCP_RATE", "请求过多，请稍后再试。")
    item.count += 1
    db.session.commit()


def event(grant, action, tool=None):
    if grant.full_access and action in {"create", "authorize", "permissions"}:
        action += "_full"
    audit(
        "mcp_" + action, "mcp_grant", grant.id, grant.owner_id, detail={"client": grant.name, "tool": tool}
    )


def valid(grant):
    if not grant or grant.expires_at <= now() or grant.audience != audience():
        return False
    owner = db.session.get(User, grant.owner_id)
    return bool(
        owner
        and owner.active
        and owner.role == "teacher"
        and not owner.must_change_password
        and owner.session_version == grant.version
    )


@public.get("/.well-known/oauth-protected-resource")
@public.get("/.well-known/oauth-protected-resource/mcp")
def resource_metadata():
    return {
        "resource": audience(),
        "authorization_servers": [origin()],
        "bearer_methods_supported": ["header"],
        "scopes_supported": SCOPES,
    }


@public.get("/.well-known/oauth-authorization-server")
def metadata():
    return {
        "issuer": origin(),
        "authorization_endpoint": origin() + "/oauth/authorize",
        "token_endpoint": origin() + "/oauth/token",
        "registration_endpoint": origin() + "/oauth/register",
        "response_types_supported": ["code"],
        "code_challenge_methods_supported": ["S256"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": SCOPES,
    }


def signer(purpose):
    return URLSafeSerializer(
        current_app.secret_key, salt="banira-mcp-" + purpose, signer_kwargs={"digest_method": sha256}
    )


def callback_ok(uri):
    if (
        not isinstance(uri, str)
        or not uri.isascii()
        or len(uri) > 512
        or re.search(r"[\x00-\x20\x7f\\#]", uri)
    ):
        return False
    try:
        parts = urlsplit(uri)
        return (
            secure(uri)
            and parts.hostname
            and parts.username is None
            and parts.port != 0
            and "%" not in parts.netloc
            and not {"code", "state", "error", "iss"} & parse_qs(parts.query, keep_blank_values=True).keys()
        )
    except ValueError:
        return False


@public.post("/oauth/register")
def register():
    throttle()
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or body.get("token_endpoint_auth_method", "none") != "none":
        return {"error": "invalid_client_metadata"}, 400
    urls = body.get("redirect_uris")
    name = body.get("client_name") or "MCP client"
    if not isinstance(name, str) or not name.strip() or len(name) > 80:
        return {"error": "invalid_client_metadata"}, 400
    if not isinstance(urls, list) or not 1 <= len(urls) <= 4 or not all(map(callback_ok, urls)):
        return {"error": "invalid_redirect_uri"}, 400
    # Signed registration avoids an unbounded anonymous client registry. Never
    # fetch client-supplied metadata, logos or redirect targets from the server.
    client = signer("client").dumps([origin(), name, urls, secrets.token_hex(12)])
    return {
        "client_id": client,
        "client_name": name,
        "redirect_uris": urls,
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
    }, 201


@public.get("/oauth/authorize")
def authorize():
    throttle()
    args = request.args
    client = args.get("client_id", "")
    try:
        issuer, name, urls, _ = signer("client").loads(client)
    except BadData:
        return {"error": "invalid_client"}, 400
    callback = args.get("redirect_uri")
    if issuer != origin() or callback not in urls:
        return {"error": "invalid_redirect_uri"}, 400
    scopes = args.get("scope", " ".join(SCOPES)).split()
    if not scopes or not set(scopes) <= set(SCOPES):
        return {"error": "invalid_scope"}, 400
    challenge = args.get("code_challenge", "")
    if (
        args.get("response_type") != "code"
        or args.get("code_challenge_method") != "S256"
        or not re.fullmatch(r"[A-Za-z0-9_-]{43}", challenge)
        or args.get("resource") != audience()
        or len(args.get("state", "")) > 1024
    ):
        return {"error": "invalid_request"}, 400
    begin_write()
    cleanup()
    nonce = secrets.token_urlsafe(32)
    db.session.add(
        McpFlow(
            id=digest(nonce),
            name=name,
            client_id=client,
            callback=callback,
            challenge=challenge,
            scope=" ".join(scopes),
            state=args.get("state", ""),
            expires_at=now() + timedelta(minutes=10),
        )
    )
    db.session.commit()
    response = redirect(origin() + "/login?mcp=" + digest(nonce), code=303)
    response.set_cookie(
        FLOW_COOKIE,
        nonce,
        max_age=600,
        path=FLOW_PATH,
        httponly=True,
        secure=origin().startswith("https:"),
        samesite="Lax",
    )
    return response


def exchange_code(form):
    verifier = form.get("code_verifier", "")
    if not re.fullmatch(r"[a-zA-Z0-9._~-]{43,128}", verifier):
        return None
    challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    grant = db.session.scalar(select(McpGrant).where(McpGrant.code_hash == digest(form.get("code", ""))))
    if (
        not valid(grant)
        or grant.access_until <= now()
        or form.get("redirect_uri") != grant.callback
        or not secrets.compare_digest(challenge, grant.challenge)
        or form.get("client_id") != grant.client_id
    ):
        return None
    grant.code_hash = grant.challenge = None
    return grant


def exchange_refresh(form):
    token = form.get("refresh_token", "")
    try:
        grant_id, _ = signer("refresh").loads(token)
    except BadData:
        return None
    grant = db.session.get(McpGrant, grant_id)
    if not valid(grant) or form.get("client_id") != grant.client_id:
        return None
    if not secrets.compare_digest(grant.refresh_hash, digest(token)):
        # A previously issued refresh token was replayed. Revoke the family.
        event(grant, "replay")
        db.session.delete(grant)
        db.session.commit()
        return None
    return grant


@public.post("/oauth/token")
def token():
    throttle()
    if request.mimetype != "application/x-www-form-urlencoded":
        return {"error": "invalid_request"}, 400
    form = request.form
    if form.get("resource") != audience():
        return {"error": "invalid_target"}, 400
    begin_write()
    if form.get("grant_type") == "authorization_code":
        grant = exchange_code(form)
    elif form.get("grant_type") == "refresh_token":
        grant = exchange_refresh(form)
    else:
        return {"error": "unsupported_grant_type"}, 400
    if not grant:
        return {"error": "invalid_grant"}, 400
    if form.get("scope") and set(form["scope"].split()) != set(grant.scope.split()):
        return {"error": "invalid_scope"}, 400
    access = secrets.token_urlsafe(32)
    refresh = signer("refresh").dumps([grant.id, secrets.token_urlsafe(32)])
    ttl = min(3600, int((grant.expires_at - now()).total_seconds()))
    grant.access_hash, grant.refresh_hash = digest(access), digest(refresh)
    grant.access_until = now() + timedelta(seconds=ttl)
    scope = grant.scope
    db.session.commit()
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": ttl,
        "refresh_token": refresh,
        "scope": scope,
    }
