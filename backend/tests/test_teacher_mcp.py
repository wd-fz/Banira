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
    assert len(ops) == 109
    assert ops["preview_ai_report"].read and ops["publish_ai_comments"].confirm and ops["edit_comment"].confirm
    assert ops["delete_assignment"].confirm and ops["restore_assignment"].confirm
    assert ops["quiz_report"].read
    assert ops["restore_class"].confirm and ops["reactivate_student"].confirm
    assert {'withdraw_assignment', 'stop_assignment', 'rename_assignment'} <= set(ops)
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
    assert len(rpc(client, token).json["result"]["tools"]) == len(catalog()) + 1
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
    publish = {"versionId": version["versionId"], "classIds": [group["id"]],
               "title": "课堂热身", "solutionPolicy": "submission", "allowRetry": True}
    assert tool(client, token, "preview_publication", **publish)["audienceCount"] == 1
    publication = tool(client, token, "publish_assignment", expectedAudienceCount=1, **publish)
    targets = teacher.get("/api/v1/me/mcp").json["pending"][0]["targets"]
    assert "信息技术" in str(targets) and "预计 1 人" in str(targets)
    assert all(value in str(targets) for value in ("课堂热身", "整份交卷后", "再试一次", "题，共"))
    published = approve(publication)
    receipt = rpc(client, token, "resources/read", uri=publication["receipt"]).json
    assert published["id"] in receipt["result"]["contents"][0]["text"]
    assert tool(client, token, "get_assignment", assignment_id=published["id"])["deadlineAt"] is None
    rename = tool(client, token, "rename_assignment", assignment_id=published["id"], title="课堂回顾")
    assert "课堂热身" in str(teacher.get("/api/v1/me/mcp").json["pending"][0]["targets"])
    approve(rename)
    withdraw = tool(client, token, "withdraw_assignment", assignment_id=published["id"])
    assert "课堂回顾" in str(teacher.get("/api/v1/me/mcp").json["pending"][0]["targets"])
    approve(withdraw)
    approve(tool(client, token, "delete_assignment", assignment_id=published["id"]))
    deleted = tool(client, token, "list_assignments", deleted="1", select="/assignments/items")
    assert deleted["value"][0]["id"] == published["id"]
    approve(tool(client, token, "restore_assignment", assignment_id=published["id"]))
    assert tool(client, token, "get_assignment", assignment_id=published["id"])["withdrawnAt"]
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


@pytest.mark.parametrize("full", [False, True])
def test_grading_requires_teacher(app, teacher, full, monkeypatch, tmp_path):
    client = app.test_client()
    token = full_grant(teacher)["token"] if full else issue(teacher, [*catalog()])["token"]

    def approved(request):
        if full:
            assert "pending" not in request
            return request
        response = change(teacher, "POST", PATH + "/pending/" + request["pending"], json={"approve": True})
        assert response.status_code == 200, response.json
        return response.json["result"]

    group = tool(client, token, "create_class", name="高一")
    add = tool(
        client, token, "create_student", class_id=group["id"], username="pupil", displayName="示例学生"
    )
    if full:
        assert add["accounts"] == ["pupil"] and "credentials" not in add
        password = "123456"
    else:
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
                "grading": {"blanks": {"loop": {"accepted": ["range(10)"], "scoreUnits": 200}},
                            "tests": [{"input": "", "output": "0", "scoreUnits": 100}]},
            },
            {
                "id": "q2", "type": "programming", "content": "给输入加一。",
                "maxScoreUnits": 200, "code": "n = int(input('数字'))\nprint({{expression}})",
                "ignoreInputPrompts": True,
                "blanks": [{"id": "expression"}],
                "grading": {
                    "blanks": {"expression": {"accepted": ["n+1"], "scoreUnits": 100}},
                    "tests": [{"input": "8", "output": "9", "scoreUnits": 100}],
                },
            },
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
        student, "POST", f"/student/assignments/{work['id']}/questions/q2/submit",
        json={"baseRevision": 0, "requestId": "grading-variant", "answers": {"q2": {"expression": "1+n"}}},
    ).json
    # Lock the passing program before an outage prevents automatic scoring of the final question.
    with monkeypatch.context() as patch:
        patch.setitem(app.config, "PYTHON_WASM", tmp_path / "missing.wasm")
        receipt = change(
            student, "POST", f"/student/assignments/{work['id']}/questions/q1/submit",
            json={"baseRevision": receipt["revision"], "requestId": "grading-demo",
                  "answers": {"q1": {"loop": "range(9)"}, "q2": {"expression": "1+n"}}},
        ).json
    submission = tool(client, token, "get_submission", submission_id=receipt["id"])
    assert submission["answers"][0]["editable"]
    assert submission["answers"][1]["editable"]
    assert submission["answers"][1]["scoreUnits"] == 200
    mark = tool(
        client,
        token,
        "save_grades",
        submission_id=receipt["id"],
        revision=submission["revision"],
        grades=[
            {"questionId": "q1", "scoreUnits": 200, "feedback": "请检查终止条件。"},
            {"questionId": "q2", "scoreUnits": 175, "feedback": "需要说明思路。"},
        ],
    )
    if full:
        assert teacher.get("/api/v1/me/mcp").json["pending"] == []
    else:
        assert not mark["executed"]
        assert "示例学生" in str(teacher.get("/api/v1/me/mcp").json["pending"][0]["targets"])
    assert approved(mark)["revision"] > submission["revision"]
    reviewed = tool(client, token, "get_submission", submission_id=receipt["id"])
    assert reviewed["answers"][1]["scoreUnits"] == 175 and reviewed["score"]["totalScoreUnits"] == 375
    assert reviewed["answers"][1]["detail"]["autoScoreUnits"] == 200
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
    assert change(teacher, "POST", PATH, json={**body, "tools": [], "fullAccess": True}).status_code == 422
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


def full_grant(teacher):
    body = {"name": "完整教学", "password": TEST_PASSWORD, "fullAccess": True}
    response = change(teacher, "POST", PATH, json=body)
    assert response.status_code == 200, response.json
    return response.json


def test_full_access_ownership_reset_export_and_downgrade(app, teacher):
    from test_exports import run_export

    client = app.test_client()
    assert change(teacher, "POST", PATH, json={"name": "no", "fullAccess": True}).status_code == 403
    grant = full_grant(teacher)
    token = grant["token"]
    assert len(rpc(client, token).json["result"]["tools"]) == len(catalog()) + 1
    group = tool(client, token, "create_class", name="测试班")
    added = tool(client, token, "create_student", class_id=group["id"], username="amy", displayName="同学")
    assert added["accounts"] == ["amy"] and added["mustChangePassword"] is False
    student = sign_in(app, "amy", "123456")
    assert student.get("/api/v1/student/assignments").status_code == 200
    uid = student.get("/api/v1/auth/me").json["id"]
    assert (
        change(
            student,
            "POST",
            "/me/password",
            json={"currentPassword": "123456", "newPassword": TEST_PASSWORD},
        ).status_code
        == 200
    )
    account(app, "second", "teacher")
    outsider = full_grant(sign_in(app, "second"))["token"]
    denied = rpc(
        client, outsider, "tools/call", name="reset_student_password", arguments={"student_id": uid}
    )
    assert denied.json["result"]["isError"]
    assert student.get("/api/v1/student/assignments").status_code == 200
    reset = tool(client, token, "reset_student_password", student_id=uid)
    assert reset["accounts"] == ["amy"] and "credentials" not in reset
    assert student.get("/api/v1/student/assignments").status_code == 401
    assert sign_in(app, "amy", "123456").get("/api/v1/student/assignments").status_code == 200
    workbook = tool(client, token, "create_export", kind="bank", requestId="full-access-test")
    run_export(app)
    export_id = workbook["id"]
    assert (
        change(
            teacher, "POST", f"/teacher/exports/{export_id}/download", json={"password": "wrong"}
        ).status_code
        == 403
    )
    assert rpc(
        client, outsider, "tools/call", name="download_export", arguments={"export_id": export_id}
    ).json["result"]["isError"]
    assert tool(client, token, "download_export", export_id=export_id)["base64"].startswith("UEs")
    status = teacher.get("/api/v1/me/mcp").json
    assert status["connections"][0]["fullAccess"] and not status["pending"]
    assert (
        change(
            teacher,
            "PUT",
            PATH + "/connections/" + grant["id"],
            json={"password": TEST_PASSWORD, "tools": [*catalog(), "authoring_guide"]},
        ).status_code
        == 200
    )
    assert not teacher.get("/api/v1/me/mcp").json["connections"][0]["fullAccess"]
    assert not tool(client, token, "reset_student_password", student_id=uid)["executed"]


def test_migration_preserves_old_grant_until_explicit_consent(app, teacher):
    account(app, "existing", "student")
    grant = issue(teacher, [*catalog(), "authoring_guide"])
    for args in (["db", "downgrade", "961ad4026f3b"], ["db", "upgrade"]):
        result = app.test_cli_runner().invoke(args=args)
        assert result.exit_code == 0, result.output
    assert sign_in(app, "existing").get("/api/v1/student/assignments").status_code == 200
    assert not teacher.get("/api/v1/me/mcp").json["connections"][0]["fullAccess"]
    token = grant["token"]
    client = app.test_client()
    group = tool(client, token, "create_class", name="旧连接")
    args = {"class_id": group["id"], "username": "alex", "displayName": "新生"}
    pending = tool(client, token, "create_student", **args)
    assert not pending["executed"]
    path = PATH + "/connections/" + grant["id"]
    assert (
        change(teacher, "PUT", path, json={"fullAccess": True, "password": TEST_PASSWORD}).status_code
        == 200
    )
    status = teacher.get("/api/v1/me/mcp").json
    assert not status["pending"]
    assert status["events"][0]["action"] == "mcp_permissions_full"
    assert tool(client, token, "create_student", **args)["accounts"] == ["alex"]


def test_ai_reports_and_grade_neutral_comments_via_mcp(app):
    from test_ai import enable, process_one
    from test_ai_reports import papers

    teacher, students, _, ids, path = papers(app)
    enable(app, '{"comments":[{"index":1,"comment":"做完后再检查条件。"}]}')
    token = full_grant(teacher)["token"]
    client = app.test_client()
    plan = {"kind": "comments", "scope": {"submissionIds": ids[:1]}}
    preview = tool(client, token, "preview_ai_report", **plan)
    assert preview["content"]["papers"][0]["percent"] == 0
    request = {**plan, "consent": True, "previewRevision": preview["revision"]}
    queued = tool(client, token, "create_ai_report", **request)
    assert queued["state"] == "PENDING"
    listed = tool(client, token, "list_ai_reports", kind="comments")
    assert listed["items"]["items"][0]["id"] == queued["id"]
    assert tool(client, token, "cancel_ai_report", task_id=queued["id"])["state"] == "CANCELLED"
    task_id = tool(client, token, "create_ai_report", **request)["id"]
    process_one(app)
    report = tool(client, token, "get_ai_report", task_id=task_id)
    assert report["comments"][0]["submissionId"] == ids[0]
    tool(client, token, "publish_ai_comments", task_id=task_id, comments=[{"submissionId": ids[0], "comment": "先列条件。"}])
    review = tool(client, token, "get_submission", submission_id=ids[0])
    assert review["teacherComment"] == "先列条件。"
    tool(client, token, "edit_comment", submission_id=ids[0], revision=review["revision"], comment="请补充例子。")
    visible = students[0].get("/api/v1" + path + "/result").json
    assert visible["teacherComment"] == "请补充例子。" and visible["totalScoreUnits"] == 0


def test_class_transfer_confirmation_recycle_and_warnings(app, teacher):
    from test_flows import create_class, enroll

    rooms = [create_class(teacher, name) for name in ("一班", "二班")]
    pupil = account(app, "transfer-me", "student")
    enroll(app, rooms[0], pupil)
    client = app.test_client()
    tools = ["learning_warnings", "delete_class", "recover_class", "transfer_students", "list_classes"]
    token = issue(teacher, tools)["token"]
    assert tool(client, token, "learning_warnings", **{"class": rooms[1]})["cohorts"][0]["students"] == 1
    move = tool(client, token, "transfer_students", class_id=rooms[0], targetClassId=rooms[1], studentIds=[pupil])
    targets = teacher.get("/api/v1/me/mcp").json["pending"][0]["targets"]
    assert all(text in str(targets) for text in ["原班 高一 一班", "目标班级 高一 二班", "transfer-me"])
    assert teacher.get(f"/api/v1/teacher/classes/{rooms[0]}").json["students"]["total"] == 1
    approve = change(teacher, "POST", PATH + "/pending/" + move["pending"], json={"approve": True})
    assert approve.status_code == 200
    assert teacher.get(f"/api/v1/teacher/classes/{rooms[1]}").json["students"]["total"] == 1
    assert all(catalog()[name].confirm for name in ("transfer_students", "delete_class", "recover_class"))
    full = full_grant(teacher)["token"]
    tool(client, full, "delete_class", class_id=rooms[0])
    assert tool(client, full, "list_classes", deleted="1")["items"][0]["id"] == rooms[0]
    tool(client, full, "recover_class", class_id=rooms[0])
    assert tool(client, full, "list_classes")["total"] == 2
