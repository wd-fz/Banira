import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import TEST_PASSWORD, account, change, sign_in
from jsonschema import Draft202012Validator

from banira.mcp.catalog import catalog, resource
from banira.models import McpGrant, User, db

PATH = "/me/mcp"
SITE = "http://localhost:3000"
URL = SITE + "/mcp"
CALLBACK = "http://127.0.0.1:8001/callback"
VERIFIER = "a" * 50
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")


@pytest.fixture()
def teacher(app):
    account(app, "teacher", "teacher")
    return sign_in(app, "teacher")


def issue(teacher, tools):
    response = change(
        teacher, "POST", PATH, json={"name": "Home", "password": TEST_PASSWORD, "tools": tools}
    )
    assert response.status_code == 200, response.json
    return response.json


def rpc(client, token, method="tools/list", **params):
    return client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"},
    )


def tool(teacher, token, tool_name, **args):
    response = rpc(teacher, token, "tools/call", name=tool_name, arguments=args)
    assert response.status_code == 200, response.json
    result = response.json["result"]
    assert not result["isError"], result
    return result["structuredContent"]


def test_surface(app):
    ops = catalog()
    assert len(ops) == 89
    assert {
        (path, verb.upper())
        for path, methods in resource("openapi.json")["paths"].items()
        for verb, item in methods.items()
        if item.get("x-role") == "teacher"
    } == {(op.path, op.method) for op in ops.values()}
    for op in ops.values():
        Draft202012Validator.check_schema(op.schema)
        assert "password" not in op.schema["properties"]
        assert op.path.startswith("/api/v1/teacher/")
        endpoint, _ = app.url_map.bind("localhost").match(
            op.path.format(**dict.fromkeys(op.path_keys, "a")), op.method
        )
        assert app.view_functions[endpoint].banira_role == "teacher"


def test_lesson(app, teacher):
    token = issue(teacher, [*catalog(), "authoring_guide"])["token"]
    client = app.test_client()
    assert len(rpc(client, token).json["result"]["tools"]) == 90
    group = tool(client, token, "create_class", name="信息技术")
    student = tool(
        client, token, "create_student", class_id=group["id"], username="lin", displayName="示例学生"
    )
    assert "credentials" not in student and not student["executed"]
    assert tool(client, token, "list_students", class_id=group["id"])["total"] == 0

    def approve(pending):
        path = PATH + "/pending/" + pending["pending"]
        response = change(teacher, "POST", path, json={"approve": True})
        assert response.status_code == 200, response.json
        assert change(teacher, "POST", path, json={"approve": True}).status_code == 404
        return response.json["result"]

    password = approve(student)["credentials"][0]["temporaryPassword"]
    example = tool(client, token, "authoring_guide")["document"]
    draft = tool(client, token, "create_draft", document=example)
    base = {"draft_id": draft["id"], "baseRevision": draft["revision"]}
    tool(client, token, "validate_draft", document=example, **base)
    file = tool(client, token, "export_draft", draft_id=draft["id"])
    assert json.loads(base64.b64decode(file["base64"])) == example
    imported = tool(client, token, "import_draft", file={"filename": "demo.json", "base64": file["base64"]})
    assert imported["document"] == example
    version = approve(tool(client, token, "commit_draft", requestId="lesson-version", **base))
    publish = {"versionId": version["versionId"], "classIds": [group["id"]]}
    assert tool(client, token, "preview_publication", **publish)["audienceCount"] == 1
    publication = tool(client, token, "publish_assignment", expectedAudienceCount=1, **publish)
    targets = teacher.get("/api/v1/me/mcp").json["pending"][0]["targets"]
    assert "信息技术" in str(targets) and "预计 1 人" in str(targets)
    published = approve(publication)
    receipt = rpc(client, token, "resources/read", uri=publication["receipt"]).json
    assert published["id"] in receipt["result"]["contents"][0]["text"]
    assert tool(client, token, "get_assignment", assignment_id=published["id"])["deadlineAt"] is None
    status = teacher.get("/api/v1/me/mcp")
    assert not status.json["pending"] and password not in status.text and token not in status.text
    assert "mcp_success" in status.text
    assert tool(client, token, "export_roster", class_id=group["id"])["base64"].startswith("UEs")


def test_isolation_and_revoke(app, teacher):
    account(app, "other", "teacher")
    other = sign_in(app, "other")
    account(app, "learner", "student")
    assert sign_in(app, "learner").get("/api/v1/me/mcp").status_code == 403
    assert teacher.post("/api/v1/me/mcp", json={}).status_code == 403
    assert teacher.post("/mcp", json={}).status_code == 401
    assert teacher.post("/mcp", headers={"Origin": "https://untrusted.test"}).status_code == 403
    assert teacher.get("/mcp").status_code == 405
    grant = issue(teacher, ["list_classes"])
    token = grant["token"]
    path = PATH + "/connections/" + grant["id"]
    assert change(other, "DELETE", path).status_code == 404
    assert rpc(other, token, "tools/call", name="create_class", arguments={"name": "no"}).json["result"][
        "isError"
    ]
    assert (
        change(
            teacher, "PUT", path, json={"password": TEST_PASSWORD, "tools": ["create_class", "get_class"]}
        ).status_code
        == 200
    )
    group = tool(other, token, "create_class", name="仅教师本人可见")
    assert other.get("/api/v1/teacher/classes/" + group["id"]).status_code == 404
    assert rpc(other, token, "tools/call", name="get_class", arguments={"class_id": "../admin"}).json[
        "result"
    ]["isError"]
    assert change(teacher, "DELETE", path).status_code == 200
    assert rpc(other, token).status_code == 401
    grant = issue(teacher, ["dashboard"])
    with app.app_context():
        record = db.session.get(McpGrant, grant["id"])
        assert record.access_hash != grant["token"]
        db.session.get(User, record.owner_id).session_version += 1
        db.session.commit()
    assert rpc(other, grant["token"]).status_code == 401


def test_approval_bound_to_teacher_and_connection(app, teacher):
    account(app, "colleague", "teacher")
    other = sign_in(app, "colleague")
    first = issue(teacher, ["create_class", "create_student"])
    second = issue(teacher, ["create_student"])
    group = tool(other, first["token"], "create_class", name="共享电脑")
    pending = tool(
        other, first["token"], "create_student", class_id=group["id"], username="one", displayName="一"
    )
    path = PATH + "/pending/" + pending["pending"]
    assert change(other, "POST", path, json={"approve": True}).status_code == 404
    assert change(teacher, "POST", path, json={"approve": True, "arguments": {}}).status_code == 422
    assert "error" in rpc(other, second["token"], "resources/read", uri=pending["receipt"]).json
    assert change(teacher, "POST", path, json={"approve": False}).status_code == 200
    assert "denied" in rpc(other, first["token"], "resources/read", uri=pending["receipt"]).text
    assert change(teacher, "POST", path, json={"approve": True}).status_code == 404
    pending = tool(
        other, first["token"], "create_student", class_id=group["id"], username="two", displayName="二"
    )
    assert change(teacher, "DELETE", PATH + "/connections/" + first["id"]).status_code == 200
    assert (
        change(teacher, "POST", PATH + "/pending/" + pending["pending"], json={"approve": True}).status_code
        == 404
    )


def test_grading_requires_teacher(app, teacher):
    client = app.test_client()
    token = issue(teacher, [*catalog()])["token"]

    def approved(request):
        response = change(teacher, "POST", PATH + "/pending/" + request["pending"], json={"approve": True})
        assert response.status_code == 200, response.json
        return response.json["result"]

    group = tool(client, token, "create_class", name="高一")
    add = tool(
        client, token, "create_student", class_id=group["id"], username="pupil", displayName="示例学生"
    )
    password = approved(add)["credentials"][0]["temporaryPassword"]
    assert password not in rpc(client, token, "resources/read", uri=add["receipt"]).text
    doc = {
        "schemaVersion": 2,
        "renderer": "native",
        "title": "循环测试",
        "questions": [
            {
                "id": "q1",
                "type": "programming",
                "content": "补全循环。",
                "maxScoreUnits": 300,
                "code": "for i in {{loop}}: print(i)",
                "blanks": [{"id": "loop", "label": "迭代范围"}],
                "grading": {"blanks": {"loop": {"accepted": ["range(10)"], "scoreUnits": 300}}},
            }
        ],
    }
    draft = tool(client, token, "create_draft", document=doc)
    version = approved(
        tool(
            client,
            token,
            "commit_draft",
            requestId="grade-test-version",
            draft_id=draft["id"],
            baseRevision=draft["revision"],
        )
    )
    work = approved(
        tool(
            client,
            token,
            "publish_assignment",
            versionId=version["versionId"],
            classIds=[group["id"]],
            expectedAudienceCount=1,
        )
    )
    student = sign_in(app, "pupil", password)
    change(
        student,
        "POST",
        "/me/password",
        json={"currentPassword": password, "newPassword": "updated-synthetic"},
    )
    receipt = change(
        student,
        "POST",
        f"/student/assignments/{work['id']}/questions/q1/submit",
        json={"baseRevision": 0, "requestId": "grading-demo", "answers": {"q1": {"loop": "range(9)"}}},
    ).json
    submission = tool(client, token, "get_submission", submission_id=receipt["id"])
    mark = tool(
        client,
        token,
        "save_grades",
        submission_id=receipt["id"],
        revision=submission["revision"],
        grades=[{"questionId": "q1", "scoreUnits": 200, "feedback": "请检查终止条件。"}],
    )
    assert not mark["executed"]
    assert "示例学生" in str(teacher.get("/api/v1/me/mcp").json["pending"][0]["targets"])
    assert approved(mark)["revision"] > submission["revision"]
    assert "示例学生" not in str(tool(client, token, "analytics"))


def test_oauth(app, teacher):
    client = app.test_client()
    challenge = client.post("/mcp")
    assert "/.well-known/oauth-protected-resource/mcp" in challenge.headers["WWW-Authenticate"]
    assert client.get("/.well-known/oauth-protected-resource/mcp").json["resource"] == URL
    for bad in [
        "http://attacker.test",
        "javascript:alert(1)",
        "http://localhost@evil.test",
        CALLBACK + "#fragment",
    ]:
        assert client.post("/oauth/register", json={"redirect_uris": [bad]}).status_code == 400
    cid = client.post("/oauth/register", json={"redirect_uris": [CALLBACK]}).json["client_id"]
    args = {
        "client_id": cid,
        "redirect_uri": CALLBACK,
        "state": "encoded&=?x",
        "response_type": "code",
        "scope": "teacher.read",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
        "resource": URL,
    }
    for invalid in [
        {"code_challenge_method": "plain"},
        {"redirect_uri": CALLBACK + "/x"},
        {"resource": SITE},
    ]:
        assert teacher.get("/oauth/authorize", query_string={**args, **invalid}).status_code == 400
    flow = teacher.get("/oauth/authorize", query_string=args).location.split("?mcp=")[1]
    assert teacher.get("/api/v1/me/mcp?flow=" + flow).json["consent"]["callback"] == CALLBACK
    body = {"flow": flow, "password": TEST_PASSWORD, "tools": ["create_class"]}
    assert change(teacher, "POST", PATH, json=body).status_code == 422
    body["tools"] = ["list_classes"]
    response = change(teacher, "POST", PATH, json=body)
    result = parse_qs(urlsplit(response.json["redirect"]).query)
    assert result["state"] == [args["state"]]
    assert change(teacher, "POST", PATH, json=body).status_code == 400
    form = {
        "grant_type": "authorization_code",
        "code": result["code"][0],
        "client_id": cid,
        "code_verifier": VERIFIER,
        "resource": URL,
        "redirect_uri": CALLBACK,
    }
    for invalid in [{"code_verifier": "b" * 50}, {"resource": SITE}, {"redirect_uri": SITE}]:
        assert client.post("/oauth/token", data={**form, **invalid}).status_code == 400
    issued = client.post("/oauth/token", data=form).json
    assert client.post("/oauth/token", data=form).status_code == 400
    assert rpc(client, issued["access_token"]).status_code == 200
    refresh = {
        "grant_type": "refresh_token",
        "client_id": cid,
        "resource": URL,
        "refresh_token": issued["refresh_token"],
    }
    rotated = client.post("/oauth/token", data=refresh).json
    assert rpc(client, issued["access_token"]).status_code == 401
    assert rpc(client, rotated["access_token"]).status_code == 200
    assert client.post("/oauth/token", data=refresh).status_code == 400
    assert rpc(client, rotated["access_token"]).status_code == 401


def test_rpc_string_ids_stay_json(teacher):
    token = issue(teacher, ["dashboard"])["token"]
    key = "<b>编号</b>"
    for method, params in [("ping", {}), ("unknown", {}), ("prompts/get", {}), ("tools/list", [])]:
        response = teacher.post(
            "/mcp",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": key, "method": method, "params": params},
        )
        assert response.mimetype == "application/json"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.json["id"] == key
