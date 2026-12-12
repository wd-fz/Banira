"""Password, TOTP and WebAuthn admission for the separate control plane."""

import base64
import hashlib
import hmac
import json
import re
import secrets
import struct
import time
from functools import wraps
from urllib.parse import quote

import webauthn
from argon2.exceptions import VerificationError
from flask import current_app, g, jsonify, request
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from . import OpsError, audit
from . import store as db

SESSION = "__Host-banira_ops"
PENDING = "__Host-banira_ops_pending"
CSRF = "__Host-banira_ops_csrf"
SESSION_AGE = 3600
PENDING_AGE = 300
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
USER = re.compile(r"[a-z0-9][a-z0-9_.-]{2,63}")
UV_REQUIRED = UserVerificationRequirement.REQUIRED


def deny(code, status=403):
    raise OpsError(status, code)


def stamp():
    return int(time.time())


def token():
    return secrets.token_urlsafe(32)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def token_hash(name):
    value = request.cookies.get(name, "")
    return digest(value) if TOKEN.fullmatch(value) else None


def cookie(response, name, value, max_age):
    response.set_cookie(name, value, max_age=max_age, secure=True, httponly=True, samesite="Strict", path="/")


def csrf_required():
    value = request.cookies.get(CSRF, "")
    supplied = request.headers.get("X-CSRF-Token", "")
    if not TOKEN.fullmatch(value) or not TOKEN.fullmatch(supplied) or not hmac.compare_digest(value, supplied):
        deny("OPS_CSRF_REQUIRED")


def payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        deny("OPS_INVALID_JSON", 400)
    return data


def host_user(actor, generation=None):
    for user in g.ops_control["users"].values():
        if user["id"] == actor and user["active"] and (generation is None or user["generation"] == generation):
            return user
    return None


def session_state():
    record = db().execute("SELECT * FROM session WHERE token=? AND expires>?", (token_hash(SESSION), stamp())).fetchone()
    user = host_user(record["actor"], record["generation"]) if record else None
    return (record, user) if user else (None, None)


def require_session(*roles, fresh=False):
    def decorator(view):
        @wraps(view)
        def checked(*args, **kwargs):
            record, user = session_state()
            if user is None:
                deny("OPS_LOGIN_REQUIRED", 401)
            if roles and user["role"] not in roles:
                deny("OPS_ROLE_REQUIRED")
            if fresh and record["fresh_until"] <= stamp():
                deny("OPS_REAUTH_REQUIRED")
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                csrf_required()
            g.ops_user, g.ops_session = user, record
            return view(*args, **kwargs)
        return checked
    return decorator


def public_user(user):
    return {key: user[key] for key in ("id", "username", "role")}


def throttle(identity):
    connection = db()
    at = stamp()
    blocked = False
    with connection:
        connection.execute("DELETE FROM rate WHERE expires<=?", (at,))
        for key, limit in ((f"ip:{request.remote_addr}", 30), (f"account:{identity}", 8)):
            key = digest(key)
            attempts = connection.execute("SELECT attempts FROM rate WHERE id=?", (key,)).fetchone()
            if attempts and attempts[0] >= limit:
                blocked = True
            else:
                connection.execute(
                    "INSERT INTO rate VALUES (?,?,1) ON CONFLICT(id) DO UPDATE SET attempts=attempts+1",
                    (key, at + 900),
                )
    if blocked:
        deny("OPS_RATE_LIMIT", 429)


def password_ok(user, password):
    if not isinstance(password, str) or not 1 <= len(password) <= 256:
        return False
    hasher = current_app.extensions["ops_password"]
    hashed = user["passwordHash"] if user and user["active"] else current_app.extensions["ops_dummy_hash"]
    try:
        return hasher.verify(hashed, password)
    except VerificationError:
        return False


def factors(user):
    return db().execute(
        "SELECT * FROM factor WHERE actor=? AND generation=? ORDER BY method,credential LIMIT 10",
        (user["id"], user["mfaGeneration"]),
    ).fetchall()


def pending():
    record = db().execute(
        "SELECT * FROM pending WHERE token=? AND expires>?", (token_hash(PENDING), stamp())
    ).fetchone()
    user = host_user(record["actor"], record["generation"]) if record else None
    if not user:
        deny("OPS_LOGIN_EXPIRED", 401)
    if record["session"] and token_hash(SESSION) != record["session"]:
        deny("OPS_LOGIN_EXPIRED", 401)
    return record, user


def start(user, session=None):
    challenge = token()
    stage = "reauth" if session else "login" if factors(user) else "enroll"
    with db() as connection:
        connection.execute("DELETE FROM pending WHERE expires<=?", (stamp(),))
        connection.execute("DELETE FROM session WHERE expires<=?", (stamp(),))
        connection.execute(
            "INSERT INTO pending VALUES (?,?,?,?,?,?,NULL)",
            (digest(challenge), user["id"], user["generation"], session, stamp() + PENDING_AGE, stage),
        )
    response = jsonify(stage=stage, methods=sorted({row["method"] for row in factors(user)}))
    cookie(response, PENDING, challenge, PENDING_AGE)
    return response


def cipher():
    return current_app.extensions["ops_factor_cipher"]


def challenge(record, method, data):
    with db() as connection:
        connection.execute(
            "UPDATE pending SET challenge=? WHERE token=?", (json.dumps({"method": method, "value": data}), record["token"])
        )


def proposed(record, method):
    value = json.loads(record["challenge"] or "{}")
    if value.get("method") != method:
        deny("OPS_MFA_CHALLENGE_REQUIRED")
    return value["value"]


def totp(secret, code, previous=-1):
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        return None
    key = base64.b32decode(secret)
    now = stamp() // 30
    for step in (now, now - 1, now + 1):
        if step <= previous:
            continue
        mac = hmac.digest(key, struct.pack(">Q", step), "sha1")
        offset = mac[-1] & 15
        number = (int.from_bytes(mac[offset:offset + 4]) & 0x7fff_ffff) % 1_000_000
        if hmac.compare_digest(f"{number:06d}", code):
            return step
    return None


def finish(record, user, method, credential, secret, counter, prior):
    new_session = token()
    csrf = token()
    connection = db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        changed = connection.execute(
            "DELETE FROM pending WHERE token=? AND expires>? AND challenge IS ?",
            (record["token"], stamp(), record["challenge"]),
        ).rowcount
        if changed != 1 or host_user(user["id"], user["generation"]) is None:
            deny("OPS_LOGIN_EXPIRED", 401)
        key = (user["id"], user["mfaGeneration"], method, credential)
        if prior is None:
            if factors(user):
                deny("OPS_MFA_ENROLLMENT_CLOSED")
            connection.execute("INSERT INTO factor VALUES (?,?,?,?,?,?)", (*key, secret, counter))
        else:
            changed = connection.execute(
                "UPDATE factor SET counter=? WHERE actor=? AND generation=? AND method=? AND credential=? AND counter=?",
                (counter, *key, prior),
            ).rowcount
            if changed != 1:
                deny("OPS_MFA_REPLAY")
        if record["session"]:
            updated = connection.execute(
                "UPDATE session SET fresh_until=? WHERE token=? AND expires>?",
                (stamp() + 300, record["session"], stamp()),
            ).rowcount
            if updated != 1:
                deny("OPS_LOGIN_EXPIRED", 401)
            audit("reauth", "accepted", user["id"])
        else:
            connection.execute("DELETE FROM session WHERE token=?", (token_hash(SESSION),))
            connection.execute(
                "INSERT INTO session VALUES (?,?,?,?,0)",
                (digest(new_session), user["id"], user["generation"], stamp() + SESSION_AGE),
            )
            audit("login", "accepted", user["id"])
    response = jsonify(user=public_user(user), csrfToken=csrf, fresh=bool(record["session"]))
    cookie(response, PENDING, "", 0)
    cookie(response, CSRF, csrf, SESSION_AGE)
    if not record["session"]:
        cookie(response, SESSION, new_session, SESSION_AGE)
    return response


def register_auth(app):
    prefix = "/api/v1/ops/auth"
    rp = app.extensions["ops_rp_id"]
    origin = app.config["OPS_ORIGIN"]

    @app.get(prefix + "/session")
    def session():
        record, user = session_state()
        csrf = request.cookies.get(CSRF, "")
        if not TOKEN.fullmatch(csrf):
            csrf = token()
        response = jsonify(
            user=public_user(user) if user else None, csrfToken=csrf,
            fresh=bool(record and record["fresh_until"] > stamp()),
        )
        cookie(response, CSRF, csrf, SESSION_AGE)
        return response

    @app.post(prefix + "/login")
    def login():
        csrf_required()
        data = payload()
        username = str(data.get("username", "")).strip().lower()
        valid = bool(USER.fullmatch(username))
        throttle(username if valid else "_")
        user = g.ops_control["users"].get(username) if valid else None
        if not password_ok(user, data.get("password")) or not user or not user["active"]:
            with db():
                audit("login", "rejected", user["id"] if user else None)
            deny("OPS_INVALID_CREDENTIALS", 401)
        return start(user)

    @app.post(prefix + "/reauth")
    @require_session()
    def reauth():
        throttle(g.ops_user["username"])
        if not password_ok(g.ops_user, payload().get("password")):
            with db():
                audit("reauth", "rejected", g.ops_user["id"])
            deny("OPS_INVALID_CREDENTIALS", 401)
        return start(g.ops_user, g.ops_session["token"])

    @app.post(prefix + "/totp/enroll")
    def enroll_totp():
        csrf_required()
        record, user = pending()
        if record["mode"] != "enroll":
            deny("OPS_MFA_ENROLLMENT_CLOSED")
        secret = base64.b32encode(secrets.token_bytes(20)).decode()
        challenge(record, "totp", cipher().encrypt(secret.encode()).decode())
        label = quote(f"Banira Operations:{user['username']}", safe="")
        return {"secret": secret, "uri": f"otpauth://totp/{label}?secret={secret}&issuer=Banira%20Operations"}

    @app.post(prefix + "/totp/verify")
    def verify_totp():
        csrf_required()
        record, user = pending()
        throttle(user["username"])
        factor = next((row for row in factors(user) if row["method"] == "totp"), None)
        secret = proposed(record, "totp") if record["mode"] == "enroll" else factor["secret"] if factor else None
        if secret:
            count = totp(cipher().decrypt(secret.encode()).decode(), payload().get("code"), factor["counter"] if factor else -1)
            if count is not None:
                return finish(record, user, "totp", "", secret, count, factor["counter"] if factor else None)
        with db():
            audit("mfa", "rejected", user["id"])
        deny("OPS_INVALID_MFA", 401)

    @app.post(prefix + "/webauthn/options")
    def webauthn_options():
        csrf_required()
        record, user = pending()
        if record["mode"] == "enroll":
            options = webauthn.generate_registration_options(
                rp_id=rp, rp_name="Banira Operations", user_id=bytes.fromhex(user["id"]),
                user_name=user["username"], authenticator_selection=AuthenticatorSelectionCriteria(user_verification=UV_REQUIRED),
            )
        else:
            supported = [PublicKeyCredentialDescriptor(id=base64.urlsafe_b64decode(row["credential"] + "=="))
                         for row in factors(user) if row["method"] == "webauthn"]
            if not supported:
                deny("OPS_MFA_METHOD_UNAVAILABLE")
            options = webauthn.generate_authentication_options(
                rp_id=rp, allow_credentials=supported, user_verification=UV_REQUIRED,
            )
        challenge(record, "webauthn", bytes_to_base64url(options.challenge))
        return json.loads(webauthn.options_to_json(options))

    @app.post(prefix + "/webauthn/verify")
    def verify_webauthn():
        csrf_required()
        record, user = pending()
        throttle(user["username"])
        expected = base64.urlsafe_b64decode(proposed(record, "webauthn") + "==")
        data = payload()
        try:
            if record["mode"] == "enroll":
                verified = webauthn.verify_registration_response(
                    credential=data, expected_challenge=expected, expected_rp_id=rp,
                    expected_origin=origin, require_user_verification=True,
                )
                return finish(record, user, "webauthn", bytes_to_base64url(verified.credential_id),
                              bytes_to_base64url(verified.credential_public_key), verified.sign_count, None)
            factor = next((row for row in factors(user) if row["method"] == "webauthn" and row["credential"] == data.get("id")), None)
            if factor:
                verified = webauthn.verify_authentication_response(
                    credential=data, expected_challenge=expected, expected_rp_id=rp, expected_origin=origin,
                    credential_public_key=base64.urlsafe_b64decode(factor["secret"] + "=="),
                    credential_current_sign_count=factor["counter"], require_user_verification=True,
                )
                return finish(record, user, "webauthn", factor["credential"], factor["secret"], verified.new_sign_count, factor["counter"])
        except (WebAuthnException, ValueError, TypeError):
            pass
        with db():
            audit("mfa", "rejected", user["id"])
        deny("OPS_INVALID_MFA", 401)

    @app.post(prefix + "/logout")
    @require_session()
    def logout():
        with db() as connection:
            connection.execute("DELETE FROM session WHERE token=?", (g.ops_session["token"],))
            connection.execute("DELETE FROM pending WHERE token=?", (token_hash(PENDING),))
            audit("logout", "accepted", g.ops_user["id"])
        response = jsonify(ok=True)
        for name in (CSRF, SESSION, PENDING):
            cookie(response, name, "", 0)
        return response
