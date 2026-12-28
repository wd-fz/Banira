import json

import pytest
from conftest import account, change, sign_in
from test_ai import CONVERSATIONS, DOCUMENT, enable, process_one
from test_flows import STUDENT, create_class, enroll, local_import, publish

REPORTS = "/teacher/ai/reports"


def papers(app, hidden=False):
    owner = account(app, "real-author", "teacher")
    teacher = sign_in(app, "real-author")
    group = create_class(teacher, "private-class")
    clients = []
    for i in range(2):
        name = f"pupil-private-{i}"
        enroll(app, group, account(app, name, "student", owner))
        clients.append(sign_in(app, name))
    version = local_import(teacher, json.dumps(DOCUMENT).encode()).json["versionId"]
    assignment = publish(teacher, version, [group], solutionPolicy="deadline" if hidden else "question")["id"]
    path = f"{STUDENT}/{assignment}"
    ids = []
    for i, client in enumerate(clients):
        submitted = change(client, "POST", path + "/submit", json={
            "baseRevision": 0, "requestId": "synthetic-grading", "answers": {"ai-logic": bool(i)},
        })
        ids.append(submitted.json["id"])
    return teacher, clients, group, ids, path


def request_report(teacher, kind, scope):
    plan = {"kind": kind, "scope": scope}
    preview = change(teacher, "POST", REPORTS + "/preview", json=plan)
    assert preview.status_code == 200, preview.json
    body = {**plan, "consent": True, "previewRevision": preview.json["revision"]}
    task = change(teacher, "POST", REPORTS, json=body)
    assert task.status_code == 202, task.json
    return REPORTS + "/" + task.json["id"], preview.json


def test_analysis_uses_frozen_scope_only_and_comments_require_review(app):
    teacher, clients, group, ids, path = papers(app)
    account(app, "another-instructor", "teacher")
    other = sign_in(app, "another-instructor")
    fake = enable(app, "建议先练习 K1。", json.dumps({"comments": [
        {"index": 2, "comment": "K1 掌握较好，试试举例。"}, {"index": 1, "comment": "请先练习判断。"},
    ]}))
    route, preview = request_report(teacher, "analytics", {"classId": group})
    assert other.get("/api/v1" + route).status_code == 404
    assert clients[0].get("/api/v1" + route).status_code == 403
    assert change(other, "POST", REPORTS + "/preview", json={"kind": "analytics", "scope": {"classId": group}}).status_code == 404
    assert preview["content"]["averagePercent"] == 50 and preview["content"]["graded"] == 2
    assert preview["labels"] == {"K1": "逻辑"}
    process_one(app)
    assert fake.requests == [(False, preview["content"])]
    report = teacher.get("/api/v1" + route).json
    assert report["text"] == "建议先练习 逻辑。" and report["scopeLabel"] == "private-class · 全部作业"
    scope = {"submissionIds": ids}
    body = {"kind": "comments", "scope": scope}
    assert change(other, "POST", REPORTS + "/preview", json=body).status_code == 404
    assert change(teacher, "POST", REPORTS, json={**body, "consent": True, "previewRevision": "0" * 64}).status_code == 409
    assert change(teacher, "POST", REPORTS, json={**body, "consent": False, "previewRevision": "0" * 64}).status_code == 422
    route, preview = request_report(teacher, "comments", scope)
    process_one(app)
    assert fake.requests[1] == (True, preview["content"])
    for forbidden in ("real-author", "pupil-private", "private-class", "逻辑", "布尔值", *ids, group):
        assert forbidden not in repr(fake.requests)
    suggestions = teacher.get("/api/v1" + route).json
    assert suggestions["comments"][0]["suggestion"] == "请先练习判断。"
    assert "逻辑" in suggestions["comments"][1]["suggestion"]
    result = "/api/v1" + path + "/result"
    assert clients[0].get(result).json["teacherComment"] == ""
    publish_path = route + "/publish"
    selected = {"comments": [{"submissionId": ids[0], "comment": "教师核准的建议"}]}
    assert change(other, "POST", publish_path, json=selected).status_code == 404
    assert change(teacher, "POST", publish_path, json={"comments": selected["comments"] * 2}).status_code == 422
    assert change(teacher, "POST", publish_path, json=selected).status_code == 200
    assert change(teacher, "POST", publish_path, json=selected).status_code == 409
    assert clients[0].get(result).json["teacherComment"] == "教师核准的建议"
    assert clients[1].get(result).json["teacherComment"] == ""
    assert [student.get(result).json["totalScoreUnits"] for student in clients] == [0, 100]
    detail = "/teacher/submissions/" + ids[0]
    review = teacher.get("/api/v1" + detail).json
    assert review["teacherComment"] == "教师核准的建议"
    clear = {"comment": "", "revision": review["revision"]}
    assert change(teacher, "PUT", detail + "/comment", json=clear).status_code == 200
    assert change(teacher, "PUT", detail + "/comment", json=clear).status_code == 409
    assert clients[0].get(result).json["teacherComment"] == ""


def test_comments_fail_closed_on_stale_scope_hidden_results_or_bad_mapping(app):
    teacher, students, _, ids, path = papers(app, hidden=True)
    fake = enable(app, '{"comments":[{"index":1,"comment":"评语一"},{"index":1,"comment":"评语二"}]}',
                  '{"comments":[{"index":1,"comment":"评语"}]}')
    route, _ = request_report(teacher, "comments", {"submissionIds": ids})
    process_one(app)
    assert teacher.get("/api/v1" + route).json["errorCode"] == "AI_OUTPUT_INVALID"
    route, _ = request_report(teacher, "comments", {"submissionIds": ids[:1]})
    process_one(app)
    another, _ = request_report(teacher, "comments", {"submissionIds": ids[:1]})
    detail = "/teacher/submissions/" + ids[0]
    revision = teacher.get("/api/v1" + detail).json["revision"]
    assert change(teacher, "PUT", detail + "/comment", json={"revision": revision, "comment": "单独讲解"}).status_code == 200
    assert students[0].get("/api/v1" + path + "/result").json["teacherComment"] == ""
    assert change(teacher, "POST", route + "/publish", json={
        "comments": [{"submissionId": ids[0], "comment": "不能覆盖"}],
    }).status_code == 409
    process_one(app)
    assert len(fake.requests) == 2
    assert teacher.get("/api/v1" + another).json["errorCode"] == "AI_CONTEXT_DENIED"


@pytest.mark.parametrize("step", ["read", "plan", "trace", "test"])
def test_guided_programming_prompts_and_moderates_each_step(app, step):
    account(app, "coding-pupil", "student")
    student = sign_in(app, "coding-pupil")
    fake = enable(app, '{"hint":"用最小输入做一次手算。","question":"第一次循环后变量是多少？"}',
                  '{"hint":"print(123)","question":"对吗？"}')
    session = change(student, "POST", CONVERSATIONS, json={}).json["id"]
    path = CONVERSATIONS + "/" + session
    body = {"mode": "guided", "text": "想检查我的循环。", "consent": True}
    assert change(student, "POST", path + "/messages", json=body).status_code == 422
    assert change(student, "POST", path + "/messages", json={**body, "step": step}).status_code == 202
    process_one(app)
    assert fake.requests[0][1]["step"] == step and len(fake.moderated) == 2
    response = student.get("/api/v1" + path).json["messages"]["items"][0]
    assert response["step"] == step and "变量是多少？" in response["reply"]["text"]
    assert change(student, "POST", path + "/messages", json={**body, "step": step, "useHistory": True}).status_code == 202
    process_one(app)
    assert fake.requests[1][1]["recentTurns"][0]["reply"] == response["reply"]["text"]
    assert student.get("/api/v1" + path).json["messages"]["items"][0]["errorCode"] == "AI_OUTPUT_INVALID"
