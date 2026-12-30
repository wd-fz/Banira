"""Run the web API and real model adapter against isolated loopback HTTP/TLS services."""

import json
import socket
from http.server import BaseHTTPRequestHandler

import pytest
from ai_network import Proxy, loopback_certificate, service
from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import select as query
from test_ai import CONVERSATIONS, DOCUMENT, GENERATIONS, REQUIREMENTS, process_one

from banira import create_app
from banira.ai import configuration
from banira.api import ai
from banira.jobs import claim, run_job
from banira.models import AiConfiguration, AiMeter, AiRequest, AuditLog, db

ADMIN = "/admin/ai"
AUTH = {"reason": "验收模型配置", "password": TEST_PASSWORD}
KEY = "synthetic-private-model-value"
SECRET = "synthetic-proxy-value"


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, dict(self.headers), body))
        if self.headers.get("Authorization") != "Bearer " + KEY:
            self.send_error(401, "never return upstream text")
            return
        if body.get("model") == "reject-reasoning" and "reasoning_effort" in body:
            self.send_error(400, "never return upstream text")
            return
        if body.get("model") == "truncated":
            data = {"choices": [{"finish_reason": "length", "message": {"content": "partial"}}]}
        elif self.path.endswith("/moderations"):
            data = {"results": [{"flagged": False}]}
        else:
            text = json.dumps(DOCUMENT) if "response_format" in body else "OK"
            data = {"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 100, "completion_tokens": 50}}
        reply = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)


@pytest.fixture
def tls(tmp_path, monkeypatch):
    context, certificate = loopback_certificate(tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", certificate)
    return context


def admin(app):
    account(app, "console-admin", "admin")
    return sign_in(app, "console-admin")


def profile(base, **other):
    return {"id": "first", "name": "校内模型", "baseUrl": base + "/v1", "model": "classroom",
            "local": True, "apiKey": KEY, "inputPrice": 2, "outputPrice": 8, **other}


def save(client, profiles, revision=0, **overrides):
    return change(client, "PUT", ADMIN, json={
        **AUTH, "revision": revision, "enabled": True,
        "school": {"profiles": profiles, "routes": {"generation": "first"}, "dailyPerUser": 50,
                   "monthlyRequests": 500, "pendingLimit": 5, "retentionHours": 3, **overrides},
    })


def get(client):
    return client.get("/api/v1" + ADMIN).json


def probe(client, item, revision=0):
    return change(client, "POST", ADMIN + "/test", json={**AUTH, "revision": revision, "profile": item})


def test_online_configuration_is_shared_sealed_and_metered(app):
    client = admin(app)
    account(app, "author-user", "teacher")
    teacher = sign_in(app, "author-user")
    account(app, "learner-user", "student")
    student = sign_in(app, "learner-user")
    assert get(client)["school"]["profiles"] == []
    for other in teacher, student:
        assert other.get("/api/v1/admin/ai").status_code == 403
        assert save(other, []).status_code == probe(other, {}).status_code == 403
    assert change(client, "PUT", ADMIN, json={**AUTH, "password": "no", "revision": 0, "enabled": False,
                  "school": {"profiles": [], "routes": {}, "dailyPerUser": 4, "monthlyRequests": 10,
                             "pendingLimit": 1, "retentionHours": 2}}).status_code == 403
    with service(Model) as server:
        first = profile(server.url, dailyPerUser=1, reasoningEffort="low")
        second = profile(server.url, id="second", name="学习", model="tutor", moderationModel="review",
                         reasoningEffort="high")
        assert probe(client, {**first, "apiKey": "invalid"}).json["error"]["code"] == "AI_AUTH_ERROR"
        assert probe(client, second).status_code == 200
        assert server.seen[-2][2]["reasoning_effort"] == "high"
        assert server.seen[-2][2]["max_completion_tokens"] == 1024
        assert "reasoning_effort" not in server.seen[-1][2]
        assert not get(client)["school"]["managed"]
        routes = {"generation": "first", "learning": "second"}
        assert save(client, [first], studentApproved=True).status_code == 422
        assert save(client, [first, second], routes=routes, studentApproved=True).status_code == 200
        data = get(client)
        assert data["revision"] == 1 and data["school"]["managed"] and data["enabled"]
        assert data["school"]["profiles"][0]["hasApiKey"] and KEY not in json.dumps(data)
        assert [p["reasoningEffort"] for p in data["school"]["profiles"]] == ["low", "high"]
        assert save(client, [first]).status_code == 409
        queued = change(teacher, "POST", GENERATIONS, json=REQUIREMENTS)
        assert queued.status_code == 202
        # A worker on the same database has neither an environment model nor the web process's memory.
        worker = create_app({k: app.config[k] for k in (
            "SECRET_KEY", "TESTING", "DATABASE", "DATA_DIR", "APP_ORIGIN", "RESOURCE_ORIGIN"
        )})
        process_one(worker)
        assert teacher.get(f"/api/v1{GENERATIONS}/{queued.json['id']}").json["state"] == "SUCCEEDED"
        assert change(teacher, "POST", GENERATIONS, json=REQUIREMENTS).json["error"]["code"] == "AI_MODEL_QUOTA"
        convo = change(student, "POST", CONVERSATIONS, json={}).json["id"]
        question = {"mode": "hint", "text": "如何检查循环？", "consent": True}
        assert change(student, "POST", f"{CONVERSATIONS}/{convo}/messages", json=question).status_code == 202
        process_one(worker)
        assert [p[2]["model"] for p in server.seen[-4:]] == ["classroom", "review", "tutor", "review"]
        assert [p[2].get("reasoning_effort") for p in server.seen[-4:]] == ["low", None, "high", None]
        assert server.seen[-4][2]["response_format"] == {"type": "json_object"}
        assert server.seen[-2][2]["max_completion_tokens"] == 2500
        assert change(student, "DELETE", f"{CONVERSATIONS}/{convo}").status_code == 200
        usage = get(client)["usage"]
        assert usage["schoolRequests"] == 2
        assert usage["days"][0]["moderation"] == 3
        rows = [row for row in usage["rows"] if row["feature"] != "test"]
        assert len(rows) == 2 and all(row["cost"] == pytest.approx(0.0006) for row in rows)
        assert client.get("/api/v1/admin/ai?month=previous").json["usage"]["rows"] == []
        assert client.get("/api/v1/admin/overview").json["ai"]["monthLimit"] == 500
        with app.app_context():
            row = db.session.get(AiConfiguration, 1)
            assert KEY not in repr((row.credentials, row.settings))
            assert KEY not in repr(db.session.scalars(query(AuditLog.detail)).all())
            assert KEY not in repr(db.session.scalars(query(AiRequest.request)).all())
        assert probe(client, {**first, "apiKey": None, "baseUrl": server.url + "/other"}, 1).status_code == 422
        assert probe(client, {**first, "apiKey": None}, 1).status_code == 200
        assert save(client, [{**first, "apiKey": None, "inputPrice": 100}], revision=1).status_code == 200
        assert student.get("/api/v1/ai/status").json == {"enabled": False}
        assert all(row["cost"] == pytest.approx(0.0006)
                   for row in get(client)["usage"]["rows"] if row["feature"] != "test")


@pytest.mark.parametrize("secure_proxy", [True, False])
def test_proxy_tunnels_credentials_and_moderation(app, tls, secure_proxy):
    client = admin(app)
    with service(Model, tls) as model, service(Proxy, tls if secure_proxy else None) as proxy:
        proxy.expected = f"127.0.0.1:{model.server_port}"
        item = profile(model.url, proxyUrl=proxy.url, proxyLocal=True,
                       proxyUser="test", proxyPassword=SECRET, moderationModel="check")
        assert save(client, [item]).status_code == 200
        assert SECRET not in json.dumps(get(client))
        saved = {**item, "proxyPassword": None, "apiKey": None}
        tested = probe(client, saved, 1)
        assert tested.status_code == 200, tested.json
        assert len(model.seen) == len(proxy.seen) == 2
        for path, headers in proxy.seen:
            assert path == proxy.expected and "Proxy-Authorization" in headers
            assert "Authorization" not in headers and KEY not in repr(headers)
        for path, headers, _ in model.seen:
            assert "Proxy-Authorization" not in headers and headers["Authorization"] == "Bearer " + KEY
        assert probe(client, {**saved, "proxyUrl": "http://127.0.0.1:1"}, 1).status_code == 422
        assert probe(client, {**saved, "local": False, "apiKey": KEY}, 1).status_code == 422
        assert len(proxy.seen) == 2


def test_legacy_settings_migrate_once_without_exposing_credentials(app):
    client = admin(app)
    app.config.update(AI_ALLOWED_HOSTS="example.invalid", AI_BASE_URL="https://example.invalid/v1",
                      AI_MODEL="old", AI_API_KEY=KEY, AI_DAILY_PER_USER=15)
    body = get(client)["school"]
    assert not body["managed"] and body["dailyPerUser"] == 15 and KEY not in repr(body)
    item = body["profiles"][0]
    assert item["id"] == "legacy"
    for name in ("locked", "hasProxyPassword", "hasApiKey"):
        item.pop(name)
    assert save(client, [item], routes=body["routes"]).status_code == 200
    app.config.update(AI_MODEL="different", AI_API_KEY="unused")
    with app.app_context():
        assert configuration.resolve("generation")["AI_API_KEY"] == KEY
        app.config["SECRET_KEY"] = "another-different-secret-key-123456789"
        assert configuration.resolve("generation") is None
        assert configuration.public_settings()["profiles"][0]["locked"]


def test_model_change_cancels_pending_and_old_lease_cannot_send(app):
    client = admin(app)
    account(app, "queue-author", "teacher")
    teacher = sign_in(app, "queue-author")
    with service(Model) as server:
        first = profile(server.url)
        assert save(client, [first]).status_code == 200
        task = change(teacher, "POST", GENERATIONS, json=REQUIREMENTS).json["id"]
        with app.app_context():
            lease = claim(("ai_request",))
        assert save(client, [{**first, "model": "another"}], revision=1).status_code == 200
        with app.app_context():
            run_job(lease, ai.handler)
            assert db.session.get(AiRequest, task).state == "CANCELLED"
            assert db.session.get(AiMeter, task).state == "CANCELLED"
        assert server.seen == []


def test_proxy_is_used_by_worker_and_fails_closed_when_refused(app, tls):
    client = admin(app)
    account(app, "proxied-author", "teacher")
    teacher = sign_in(app, "proxied-author")
    with service(Model, tls) as model, service(Proxy) as proxy:
        proxy.expected = f"127.0.0.1:{model.server_port}"
        item = profile(model.url, proxyUrl=proxy.url, proxyLocal=True, proxyUser="test", proxyPassword=SECRET)
        assert save(client, [item]).status_code == 200
        queued = change(teacher, "POST", GENERATIONS, json=REQUIREMENTS)
        process_one(app)
        assert teacher.get(f"/api/v1{GENERATIONS}/{queued.json['id']}").json["state"] == "SUCCEEDED"
        assert len(model.seen) == len(proxy.seen) == 1
        # A 403 from CONNECT must never cause a direct retry.
        proxy.expected = "reject"
        saved = {**item, "apiKey": None, "proxyPassword": None}
        response = probe(client, saved, 1)
        assert response.json["error"]["code"] == "AI_PROXY_ERROR"
        assert len(model.seen) == 1 and len(proxy.seen) == 2
        assert SECRET not in repr(response.json) and KEY not in repr(response.json)
        for changes in ({"proxyUser": "new"}, {"proxyUrl": model.url}):
            assert probe(client, {**saved, **changes}, 1).json["error"]["code"] == "AI_REENTER_SECRET"
        assert save(client, [{**profile(model.url), "apiKey": None, "proxyPassword": ""}], 1).status_code == 200
        data = get(client)["school"]["profiles"][0]
        assert not data["hasProxyPassword"] and not data["proxyUrl"] and not data["proxyUser"]
        assert probe(client, {**profile(model.url), "apiKey": None}, 2).status_code == 200
        assert len(model.seen) == len(proxy.seen) == 2
        with app.app_context():
            row = db.session.get(AiConfiguration, 1)
            assert SECRET not in repr(db.session.scalars(query(AuditLog.detail)).all())
            assert not configuration.resolve("generation")["AI_PROXY"]
            row.settings["profiles"][0]["baseUrl"] = "https://127.0.0.1:8443/v1"
            assert configuration.resolve("generation") is None


def test_proxy_validation_does_not_contact_unapproved_peers(app, monkeypatch):
    client = admin(app)
    item = profile("https://127.0.0.1", proxyUrl="https://127.0.0.1", proxyUser="test", proxyPassword=SECRET)

    def forbidden(*args, **kwargs):
        pytest.fail("connecting to an unapproved TCP peer")

    monkeypatch.setattr(socket, "create_connection", forbidden)
    assert probe(client, item).json["error"]["code"] == "AI_PROXY_BLOCKED"
    assert probe(client, {**item, "local": False, "proxyLocal": True}).json["error"]["code"] == "AI_DESTINATION_BLOCKED"
    assert probe(client, profile("https://127.0.0.1", local=False)).json["error"]["code"] == "AI_DESTINATION_BLOCKED"
    for url in ("https://name:password@example.test", "https://example.test/?secret", "https://example.test/path",
                "https://example.test:0", "http://example.test", "file:///tmp", "https://example.test#x"):
        assert probe(client, {**item, "proxyUrl": url}).json["error"]["code"] == "AI_PROXY_ADDRESS"
    assert probe(client, {**item, "baseUrl": "http://127.0.0.1/v1"}).json["error"]["code"] == "AI_PROXY_ADDRESS"
    assert probe(client, {**item, "proxyUser": ""}).json["error"]["code"] == "AI_PROXY_USER"


def test_model_quotas_are_independent_and_retries_only_meter_once_per_call(app):
    from test_ai import TeachingProvider
    from test_ai_reports import papers, request_report

    teacher, _, group, _, _ = papers(app)
    client = admin(app)
    app.extensions["banira_ai_provider"] = TeachingProvider("{}", json.dumps(DOCUMENT), "先比较两种情况。")
    first = profile("https://example.invalid", local=False, monthlyRequests=1)
    second = {**first, "id": "second", "name": "讲评", "model": "report", "inputPrice": None, "outputPrice": None}
    routes = {"generation": "first", "analytics": "second"}
    assert save(client, [first, second], routes=routes, dailyPerUser=3).status_code == 200
    assert change(teacher, "POST", GENERATIONS, json=REQUIREMENTS).status_code == 202
    process_one(app)
    assert change(teacher, "POST", GENERATIONS, json=REQUIREMENTS).json["error"]["code"] == "AI_MODEL_QUOTA"
    route, _ = request_report(teacher, "analytics", {"classId": group})
    process_one(app)
    assert teacher.get("/api/v1" + route).json["state"] == "SUCCEEDED"
    usage = get(client)["usage"]
    assert usage["schoolRequests"] == 2
    by_model = {row["profileId"]: row for row in usage["rows"]}
    priced = by_model["first"]
    assert priced["requests"] == priced["succeeded"] == 1 and priced["calls"] == 2
    assert (priced["inputTokens"], priced["outputTokens"]) == (24, 16)
    assert priced["cost"] == pytest.approx((24 * 2 + 16 * 8) / 1_000_000)
    assert by_model["second"]["unmetered"] == 1 and by_model["second"]["cost"] == 0


def test_config_survives_upgrade_and_protects_populated_downgrade(app):
    from test_ai_reports import papers

    teacher, _, _, ids, _ = papers(app)
    runner = app.test_cli_runner()
    previous = ["db", "downgrade", "21bfa3819e02"]
    reverted = runner.invoke(args=previous)
    assert reverted.exit_code == 0, reverted.output
    upgraded = runner.invoke(args=["db", "upgrade"])
    assert upgraded.exit_code == 0, upgraded.output
    submission = teacher.get("/api/v1/teacher/submissions/" + ids[1]).json
    assert submission["teacherComment"] == "" and submission["score"]["totalScoreUnits"] == 100
    client = admin(app)
    item = profile("https://model.example.test", local=False)
    assert save(client, [item]).status_code == 200
    assert runner.invoke(args=previous).exit_code != 0
    with app.app_context():
        assert configuration.resolve("generation")["AI_API_KEY"] == KEY
    assert get(client)["school"]["managed"]


def test_meter_cleanup_after_inactivity_even_if_the_school_stops_using_ai(app, monkeypatch):
    from datetime import timedelta

    from banira.common import now

    client = admin(app)
    with service(Model) as server:
        assert probe(client, profile(server.url)).status_code == 200
    later = now() + timedelta(days=64)
    monkeypatch.setattr(ai, "now", lambda: later)
    with app.app_context():
        assert db.session.scalar(query(AiMeter.id))
        lease = claim(("ai_expiry",), clock=lambda: later)
        assert lease
        run_job(lease, ai.expiry_handler, clock=lambda: later)
        assert db.session.scalar(query(AiMeter.id)) is None


def test_operations_owner_must_reauthenticate_and_audit_hides_credentials(tmp_path):
    from secrets import token_hex

    from test_ops_business import configured, delegated, incoming

    from banira.models import OperationsBusinessAudit

    app, key, _, audience = configured(tmp_path)
    operator = token_hex(16)
    client = app.test_client(use_cookies=False)
    path = "/api/v1/admin/ai"
    item = profile("https://model.example.test", local=False, proxyUrl="https://proxy.example.test",
                   proxyUser="school", proxyPassword=SECRET)
    data = json.dumps({
        "revision": 0, "enabled": True, "reason": "Test model routing",
        "school": {"profiles": [item], "routes": {"generation": "first"}, "dailyPerUser": 4,
                   "monthlyRequests": 25, "pendingLimit": 3, "retentionHours": 24},
    }).encode()
    stale = incoming("PUT", path, audience, operator, None, "admin", data, fresh=False)
    assert delegated(client, key, stale, data).status_code == 403
    command = incoming("PUT", path, audience, operator, None, "admin", data)
    assert delegated(client, key, command, data).status_code == 200
    response = delegated(client, key, incoming("GET", path, audience, operator, None, "admin"))
    assert response.status_code == 200 and response.json["school"]["profiles"][0]["hasProxyPassword"]
    with app.app_context():
        operations = db.session.get(OperationsBusinessAudit, command["nonce"])
        changes = next(row for row in operations.changes if row["entity"] == "ai_configuration")
        assert "credentials" not in changes["fields"] and changes["fields"]["settings"]["after"] == "present"
        audit = db.session.scalars(query(AuditLog.detail)).all()
        for secret in KEY, SECRET:
            assert secret not in repr((operations.changes, response.json, audit))


def test_tunnel_verifies_original_host_and_keeps_dns_pinned(app, tls, monkeypatch):
    client = admin(app)
    original = socket.getaddrinfo
    looked_up = []

    def resolve(host, *args, **kwargs):
        if host in {"localhost", "other.example.test"}:
            looked_up.append(host)
            host = "127.0.0.1"
        return original(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    with service(Model, tls) as model, service(Proxy) as proxy:
        proxy.expected = f"127.0.0.1:{model.server_port}"
        item = profile(f"https://localhost:{model.server_port}", proxyUrl=proxy.url, proxyLocal=True)
        assert probe(client, item).status_code == 200
        assert model.seen[0][1]["Host"] == f"localhost:{model.server_port}"
        invalid = {**item, "baseUrl": item["baseUrl"].replace("localhost", "other.example.test")}
        response = probe(client, invalid)
        assert response.json["error"]["code"] == "AI_PROXY_ERROR"
        assert len(proxy.seen) == 2 and len(model.seen) == 1
        assert looked_up == ["localhost", "other.example.test"]


def test_effort_modes_legacy_profiles_and_rejected_requests(app):
    client = admin(app)
    with service(Model) as server:
        original = profile(server.url, maxOutputTokens=512)
        assert probe(client, original).status_code == 200
        default = server.seen[-1][2]
        assert default["max_tokens"] == 128
        assert "reasoning_effort" not in default and "max_completion_tokens" not in default
        for effort in ("none", "minimal", "low", "medium", "high", "xhigh", "max"):
            assert probe(client, {**original, "reasoningEffort": effort}).status_code == 200
            request = server.seen[-1][2]
            assert request["reasoning_effort"] == effort and "max_tokens" not in request
            assert request["max_completion_tokens"] == (128 if effort == "none" else 512)

        invalid = {**original, "reasoningEffort": "unlimited"}
        count = len(server.seen)
        assert probe(client, invalid).status_code == 422
        assert save(client, [invalid]).status_code == 422
        assert len(server.seen) == count
        for name, code in (("reject-reasoning", "AI_REASONING_REJECTED"), ("truncated", "AI_OUTPUT_LIMIT")):
            response = probe(client, {**original, "model": name, "reasoningEffort": "medium"})
            assert response.status_code == 422 and response.json["error"]["code"] == code
            assert b"upstream text" not in response.data
        assert len(server.seen) == count + 2

        assert save(client, [original]).status_code == 200
        with app.app_context():
            row = db.session.get(AiConfiguration, 1)
            previous = dict(row.settings["profiles"][0])
            previous.pop("reasoningEffort")
            row.settings = {**row.settings, "profiles": [previous]}
            db.session.commit()
            assert configuration.resolve("generation")["AI_REASONING_EFFORT"] == "default"
        assert get(client)["school"]["profiles"][0]["reasoningEffort"] == "default"
        old_tab = {**original, "apiKey": None}
        assert save(client, [{**old_tab, "reasoningEffort": "medium"}], revision=1).status_code == 200
        assert save(client, [old_tab], revision=2).status_code == 200
        assert probe(client, old_tab, revision=3).status_code == 200
        assert server.seen[-1][2]["reasoning_effort"] == "medium"
        assert probe(client, {**old_tab, "reasoningEffort": "default"}, revision=3).status_code == 200
        assert "reasoning_effort" not in server.seen[-1][2]
