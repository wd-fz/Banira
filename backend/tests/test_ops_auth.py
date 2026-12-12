import base64
import hashlib
import hmac
import json
import re
import struct
from datetime import datetime, timedelta, timezone
from secrets import token_hex

import cbor2
import pytest
from argon2 import PasswordHasher
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from banira_ops import auth, create_app
from tests.conftest import ROOT

ORIGIN = "https://ops.school.test:9443"
PASSWORD = "fixture-operations-identity-only"
AUTH = "/api/v1/ops/auth"


@pytest.fixture
def console(tmp_path):
    control = tmp_path / "control.json"
    user = dict(
        id=token_hex(16), username="ops-owner", role="owner", active=True,
        passwordHash=PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1).hash(PASSWORD),
        generation=token_hex(16), mfaGeneration=token_hex(16),
    )
    snapshot = dict(schemaVersion=1, instanceId=token_hex(16), origin=ORIGIN, enabled=True, users={"ops-owner": user})
    control.write_text(json.dumps(snapshot))
    (tmp_path / "requests").mkdir()
    factor_key = tmp_path / "factor.key"
    factor_key.write_text(token_hex(32))
    app = create_app({
        "OPS_FACTOR_KEY": factor_key,
        "TESTING": True, "OPS_ORIGIN": ORIGIN, "OPS_INSTANCE": snapshot["instanceId"],
        "OPS_CONTROL": control, "OPS_DATABASE": tmp_path / "ops.sqlite",
        "OPS_STATUS": tmp_path,
        "OPS_REQUESTS": tmp_path / "requests",
    })
    return app.test_client(), snapshot, control


def get(client, path="/session"):
    return client.get(AUTH + path, base_url=ORIGIN)


def post(client, path, data, csrf=None, origin=ORIGIN):
    if csrf is None:
        csrf = get(client).json["csrfToken"]
    return client.post(AUTH + path, base_url=ORIGIN, json=data, headers={"Origin": origin, "X-CSRF-Token": csrf})


def code(secret, at):
    step = at // 30
    hashed = hmac.digest(base64.b32decode(secret), struct.pack(">Q", step), "sha1")
    start = hashed[-1] & 15
    number = (int.from_bytes(hashed[start:start + 4]) & 0x7fff_ffff) % 1_000_000
    return f"{number:06d}"


def begin(client):
    result = post(client, "/login", {"username": "ops-owner", "password": PASSWORD})
    assert result.status_code == 200
    return result.json


def test_totp_sessions_step_up_and_immediate_host_revocation(console, monkeypatch):
    client, snapshot, control = console
    timestamp = auth.stamp()
    monkeypatch.setattr(auth, "stamp", lambda: timestamp)
    assert begin(client)["stage"] == "enroll"
    assert get(client).json["user"] is None
    secret = post(client, "/totp/enroll", {}).json["secret"]
    verified = post(client, "/totp/verify", {"code": code(secret, timestamp)})
    assert verified.status_code == 200
    assert verified.json["user"]["role"] == "owner"
    cookie = next(header for header in verified.headers.getlist("Set-Cookie") if header.startswith(auth.SESSION + "="))
    assert all(flag in cookie for flag in ("Secure", "HttpOnly", "Path=/", "SameSite=Strict"))
    assert "Domain=" not in cookie
    assert not get(client).json["fresh"]
    assert post(client, "/reauth", {"password": PASSWORD}).json["stage"] == "reauth"
    assert post(client, "/totp/verify", {"code": code(secret, timestamp)}).status_code == 401
    timestamp += 30
    assert post(client, "/totp/verify", {"code": code(secret, timestamp)}).json["fresh"]
    snapshot["users"]["ops-owner"]["generation"] = token_hex(16)
    control.write_text(json.dumps(snapshot))
    assert get(client).json["user"] is None


def test_https_origin_csrf_and_disabled_boundaries(console):
    client, snapshot, control = console
    assert client.get(AUTH + "/session", base_url="http://ops.school.test:9443").status_code == 421
    assert client.get(AUTH + "/session", base_url="https://banira.school.test:9443").status_code == 421
    assert post(client, "/login", {}, origin="https://banira.school.test").status_code == 403
    assert post(client, "/login", {}, csrf="wrong").json["errorCode"] == "OPS_CSRF_REQUIRED"
    assert post(client, "/login", {"username": "ops-owner", "password": "wrong"}).json == post(
        client, "/login", {"username": "missing-user", "password": "wrong"}
    ).json
    snapshot["enabled"] = False
    control.write_text(json.dumps(snapshot))
    assert get(client).json == {"errorCode": "OPS_DISABLED"}


def test_login_failures_are_durably_limited(console):
    client, _, _ = console
    for _ in range(8):
        assert post(client, "/login", {"username": "ops-owner", "password": "wrong"}).status_code == 401
    assert post(client, "/login", {"username": "ops-owner", "password": PASSWORD}).status_code == 429


def test_operations_openapi(console):
    client, _, _ = console
    data = json.loads((ROOT / "specifications/operations-openapi.json").read_bytes())
    described = {(path, verb.upper()) for path, routes in data["paths"].items() for verb in routes}
    actual = {
        (re.sub(r"<([^>]+)>", r"{\1}", rule.rule), method) for rule in client.application.url_map.iter_rules()
        if rule.rule.startswith("/api/v1/ops/") or rule.rule == "/api/v1/python-runner"
        for method in rule.methods - {"HEAD", "OPTIONS"}
    }
    assert actual == described


def test_monitor_is_authenticated_and_reports_age(console):
    client, snapshot, control = console
    path = "/api/v1/ops/status"
    monitor = control.with_name("monitor.json")
    assert client.get(path, base_url=ORIGIN).status_code == 401
    begin(client)
    enrollment = post(client, "/totp/enroll", {}).json
    assert post(client, "/totp/verify", {"code": code(enrollment["secret"], auth.stamp())}).status_code == 200
    assert client.get(path, base_url=ORIGIN).json["state"] == "unavailable"
    data = {
        "schemaVersion": 1, "instanceId": snapshot["instanceId"], "source": "banira-host-agent",
        "sampledAt": datetime.now(timezone.utc).isoformat(), "samples": [],
        "credentials": "unlisted-field", "version": "v0.4.1",
    }
    monitor.write_text(json.dumps(data))
    current = client.get(path, base_url=ORIGIN).json
    assert current["state"] == "current" and "credentials" not in current
    data["sampledAt"] = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
    monitor.write_text(json.dumps(data))
    assert client.get(path, base_url=ORIGIN).json["state"] == "stale"


def test_request_deduplication_and_host_only_approval(console, monkeypatch):
    client, _, control = console
    instant = auth.stamp()
    monkeypatch.setattr(auth, "stamp", lambda: instant)
    begin(client)
    secret = post(client, "/totp/enroll", {}).json["secret"]
    assert post(client, "/totp/verify", {"code": code(secret, instant)}).status_code == 200
    url = "/api/v1/ops/requests"
    def send(data, suffix=""):
        return client.post(url + suffix, base_url=ORIGIN, json=data, headers={
            "Origin": ORIGIN, "X-CSRF-Token": get(client).json["csrfToken"],
        })
    identity = token_hex(16)
    item = {"requestId": identity, "action": "service.restart", "params": {"service": "worker"}}
    assert send(item).json["errorCode"] == "OPS_REAUTH_REQUIRED"
    post(client, "/reauth", {"password": PASSWORD})
    instant += 30
    assert post(client, "/totp/verify", {"code": code(secret, instant)}).status_code == 200
    assert send(item | {"approved": True}).status_code == 422
    assert send(item | {"params": {"service": "worker", "command": "other"}}).status_code == 422
    assert send(item).status_code == 202
    assert send(item).status_code == 200
    assert send(item | {"params": {"service": "app"}}).status_code == 409
    receipt = json.loads(control.parent.joinpath("requests", identity + ".json").read_bytes())
    assert receipt["action"] == "service.restart" and "approved" not in receipt
    assert send({}, "/" + identity + "/cancel").status_code == 202
    assert control.parent.joinpath("requests", identity + ".cancel").is_file()


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def test_webauthn_registration_and_signed_assertion(console):
    client, _, _ = console
    assert begin(client)["stage"] == "enroll"
    options = post(client, "/webauthn/options", {}).json
    key = ec.generate_private_key(ec.SECP256R1())
    numbers = key.public_key().public_numbers()
    public = cbor2.dumps({
        1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")
    })
    credential = bytes.fromhex(token_hex(16))
    rp = hashlib.sha256(b"ops.school.test").digest()
    data = rp + b"\x45" + bytes(4) + bytes(16) + len(credential).to_bytes(2, "big") + credential + public
    client_data = json.dumps({"type": "webauthn.create", "origin": ORIGIN, "challenge": options["challenge"]}).encode()
    verified = post(client, "/webauthn/verify", {
        "id": b64(credential), "rawId": b64(credential), "type": "public-key",
        "response": {"clientDataJSON": b64(client_data), "attestationObject": b64(cbor2.dumps({
            "fmt": "none", "attStmt": {}, "authData": data,
        }))},
    })
    assert verified.status_code == 200, verified.json
    assert post(client, "/logout", {}).status_code == 200
    assert begin(client)["methods"] == ["webauthn"]
    options = post(client, "/webauthn/options", {}).json
    data = rp + b"\x05" + (1).to_bytes(4, "big")
    client_data = json.dumps({"type": "webauthn.get", "origin": ORIGIN, "challenge": options["challenge"]}).encode()
    signed = key.sign(data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
    assertion = {
        "id": b64(credential), "rawId": b64(credential), "type": "public-key",
        "response": {"clientDataJSON": b64(client_data), "authenticatorData": b64(data), "signature": b64(signed)},
    }
    accepted = post(client, "/webauthn/verify", assertion)
    assert accepted.status_code == 200, accepted.json
    assert post(client, "/webauthn/verify", assertion).status_code == 401
