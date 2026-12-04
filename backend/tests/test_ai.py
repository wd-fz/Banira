import json
from copy import deepcopy
from datetime import timedelta

import pytest
from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import func, select
from test_flows import STUDENT, create_class, enroll, local_import, publish

from banira.ai.provider import Completion, configured_endpoint, permissible_address
from banira.api import ai
from banira.common import now
from banira.jobs import JobError, claim, run_job
from banira.models import Answer, Assignment, HomeworkDraft, Submission, SystemSettings, db

GENERATIONS = "/teacher/ai/generations"
CONVERSATIONS = "/student/ai/conversations"
REQUIREMENTS = {
    "topic": "布尔值", "questionType": "true_false", "count": 1, "scoreUnits": 100,
    "scope": "基础 Python", "difficulty": 2, "language": "zh-CN", "consent": True,
}
QUESTION = {
    "id": "ai-logic", "content": "Python 的布尔值可在条件语句中使用。", "type": "true_false",
    "maxScoreUnits": 100, "grading": {"answer": True}, "knowledgePoints": ["逻辑"],
}
DOCUMENT = {"schemaVersion": 2, "renderer": "native", "title": "布尔值练习", "questions": [QUESTION]}


class TeachingProvider:
    def __init__(self, *outputs):
        self.outputs = iter(outputs)
        self.requests = []

    def complete(self, system, document, *, structured):
        self.requests.append((structured, deepcopy(document)))
        output = next(self.outputs)
        if isinstance(output, JobError):
            raise output
        return Completion(output, 12, 8)


def enable(app, *outputs):
    provider = TeachingProvider(*outputs)
    app.extensions["banira_ai_provider"] = provider
    with app.app_context():
        db.session.add(SystemSettings(id=1, revision=1, values={"aiEnabled": True}))
        db.session.commit()
    return provider


def process_one(app):
    with app.app_context():
        lease = claim(("ai_request",))
        assert lease
        run_job(lease, ai.handler)


def test_teacher_reviews_only_owned_validated_candidates(app):
    account(app, "ai-teacher", "teacher")
    account(app, "ai-other-teacher", "teacher")
    account(app, "ai-student", "student")
    teacher = sign_in(app, "ai-teacher")
    other = sign_in(app, "ai-other-teacher")
    student = sign_in(app, "ai-student")
    assert teacher.get("/api/v1/ai/status").json == {"enabled": False}
    assert change(teacher, "POST", GENERATIONS, json=REQUIREMENTS).status_code == 503
    fake = enable(app, "{}", json.dumps(DOCUMENT))
    assert change(teacher, "POST", GENERATIONS, json={**REQUIREMENTS, "consent": False}).status_code == 422
    assert change(teacher, "POST", GENERATIONS, json={**REQUIREMENTS, "topic": "x@example.invalid"}).status_code == 422
    assert change(student, "POST", GENERATIONS, json=REQUIREMENTS).status_code == 403

    revision = change(teacher, "POST", "/teacher/question-bank", json={"question": QUESTION}).json["revisionId"]
    body = {**REQUIREMENTS, "materialIds": [revision]}
    assert change(other, "POST", GENERATIONS, json=body).status_code == 404
    created = change(teacher, "POST", GENERATIONS, json=body)
    assert created.status_code == 202, created.json
    path = f"{GENERATIONS}/{created.json['id']}"
    assert created.json["state"] == "PENDING" and fake.requests == []
    assert teacher.get(f"/api/v1{path}").json["document"] is None
    assert other.get(f"/api/v1{path}").status_code == 404
    assert change(other, "POST", path + "/accept", json={"questionIds": ["ai-logic"]}).status_code == 404
    assert change(teacher, "POST", path + "/accept", json={"questionIds": ["ai-logic"]}).status_code == 409
    process_one(app)
    assert len(fake.requests) == 2
    assert fake.requests[0] == (True, {
        **{key: value for key, value in REQUIREMENTS.items() if key != "consent"},
        "reference": [QUESTION["content"]],
    })
    assert fake.requests[1][1]["correction"]
    saved = teacher.get(f"/api/v1{path}").json
    assert saved["state"] == "SUCCEEDED" and saved["document"] == DOCUMENT
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(HomeworkDraft)) == 0
    assert change(teacher, "POST", path + "/accept", json={"questionIds": ["forged"]}).status_code == 404
    confirm = {"questionIds": ["ai-logic"]}
    draft = change(teacher, "POST", path + "/accept", json=confirm)
    assert draft.status_code == 200 and draft.json["draftId"]
    assert change(teacher, "POST", path + "/accept", json=confirm).json == draft.json
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(HomeworkDraft)) == 1
        assert db.session.get(HomeworkDraft, draft.json["draftId"]).document == DOCUMENT


def test_student_prompt_contains_only_current_text_and_released_context(app):
    owner = account(app, "learning-teacher", "teacher")
    pupil = account(app, "learning-pupil", "student", owner)
    account(app, "learning-other", "student")
    teacher, student = sign_in(app, "learning-teacher"), sign_in(app, "learning-pupil")
    other = sign_in(app, "learning-other")
    fake = enable(app, "**先尝试**判断条件真假。", "写一个不同的判断条件来练习。")
    class_id = create_class(teacher, "合成学习班")
    enroll(app, class_id, pupil)
    doc = {**DOCUMENT, "questions": [{**QUESTION, "content": "PRIVATE_FIXTURE_STEM", "explanation": "复习布尔运算。"}]}
    imported = local_import(teacher, json.dumps(doc).encode())
    version = imported.json["versionId"]
    assignment = publish(teacher, version, [class_id])["id"]
    wrong = change(student, "POST", f"{STUDENT}/{assignment}/submit", json={
        "baseRevision": 0, "requestId": "synthetic-ai-review", "answers": {"ai-logic": False},
    })
    assert wrong.json["totalScoreUnits"] == 0
    with app.app_context():
        review_id = db.session.scalar(select(Answer.id))
    context = {"context": "review", "contextId": review_id}
    assert change(student, "POST", CONVERSATIONS, json=context).status_code == 404
    assert change(student, "POST", CONVERSATIONS, json={"context": "study", "contextId": assignment}).status_code == 422
    assert not fake.requests
    with app.app_context():
        db.session.get(Assignment, assignment).deadline_at = now() - timedelta(seconds=1)
        db.session.commit()

    assert change(other, "POST", CONVERSATIONS, json=context).status_code == 404
    conversation = change(student, "POST", CONVERSATIONS, json=context)
    assert conversation.status_code == 201, conversation.json
    path = f"{CONVERSATIONS}/{conversation.json['id']}"
    assert other.get("/api/v1" + path).status_code == 404
    assert change(other, "DELETE", path).status_code == 404
    assert teacher.get("/api/v1" + path).status_code == 403
    question = {"mode": "hint", "text": "怎样检查条件的真假？", "consent": True}
    assert change(student, "POST", path + "/messages", json={**question, "consent": False}).status_code == 422
    assert change(student, "POST", path + "/messages", json=question).status_code == 202
    assert change(student, "POST", path + "/messages", json=question).json["error"]["code"] == "AI_PENDING_LIMIT"
    process_one(app)
    assert fake.requests == [(False, {
        "request": question["text"], "mode": "hint",
        "releasedContext": {"topic": ["逻辑"], "questionType": "true_false", "explanation": "复习布尔运算。"},
    })]
    response = student.get("/api/v1" + path).json["messages"]["items"][0]
    assert response["reply"]["text"] == "**先尝试**判断条件真假。"
    assert change(student, "POST", path + "/practice-drafts", json=question).status_code == 202
    process_one(app)
    response = student.get("/api/v1" + path).json["messages"]["items"]
    assert any(item["reply"]["unverifiedExample"] for item in response)

    assert change(student, "POST", path + "/messages", json=question).status_code == 202
    publish(teacher, version, [class_id])
    assert student.get("/api/v1" + path).status_code == 404
    process_one(app)
    assert len(fake.requests) == 2
    assert change(student, "DELETE", path).status_code == 200
    assert student.get("/api/v1" + CONVERSATIONS).json["items"]["items"] == []
    with app.app_context():
        assert db.session.get(Submission, wrong.json["id"]).total_units == 0


def test_quota_cancellation_and_expiry_keep_core_working(app, monkeypatch):
    account(app, "ai-learner", "student")
    account(app, "ai-admin", "admin")
    student = sign_in(app, "ai-learner")
    administrator = sign_in(app, "ai-admin")
    fake = enable(app, JobError("AI_TIMEOUT"), "秘密地址 https://example.invalid")
    app.config.update(AI_DAILY_PER_USER=3, AI_MONTHLY_REQUESTS=3, AI_RETENTION_HOURS=1)
    convo = change(student, "POST", CONVERSATIONS, json={})
    path = f"{CONVERSATIONS}/{convo.json['id']}"
    request = {"mode": "explain", "text": "布尔值怎么用？", "consent": True}
    errors = {}
    for code in ("AI_TIMEOUT", "AI_OUTPUT_INVALID"):
        task = change(student, "POST", path + "/messages", json=request)
        assert task.status_code == 202
        process_one(app)
        errors[task.json["id"]] = code
    messages = student.get("/api/v1" + path).json["messages"]["items"]
    assert {item["id"]: item["errorCode"] for item in messages} == errors
    assert all(item["reply"] is None for item in messages)
    cancelled = change(student, "POST", path + "/messages", json=request)
    assert cancelled.status_code == 202
    assert change(student, "PATCH", "/student/ai/settings", json={"allowed": False}).json == {"allowed": False}
    assert student.get("/api/v1/ai/status").json == {"enabled": False}
    assert any(item["state"] == "CANCELLED" for item in student.get("/api/v1" + path).json["messages"]["items"])
    with app.app_context():
        assert claim(("ai_request",)) is None
    assert len(fake.requests) == 2
    assert change(student, "POST", path + "/messages", json=request).status_code == 403
    assert change(student, "PATCH", "/student/ai/settings", json={"allowed": True}).status_code == 200
    assert change(student, "POST", path + "/messages", json=request).json["error"]["code"] == "AI_QUOTA"
    overview = administrator.get("/api/v1/admin/overview").json["ai"]
    assert overview["monthRequests"] == 3 and overview["monthLimit"] == 3
    assert administrator.get("/api/v1" + path).status_code == 403
    shut_off = change(administrator, "PATCH", "/admin/settings", json={
        "revision": 1, "schoolName": "合成测试", "classroomLimit": 120, "aiEnabled": False,
        "password": TEST_PASSWORD, "reason": "验收暂停服务",
    })
    assert shut_off.status_code == 200, shut_off.json
    assert change(student, "POST", path + "/messages", json=request).status_code == 503
    later = now() + timedelta(hours=3)
    monkeypatch.setattr(ai, "now", lambda: later)
    with app.app_context():
        lease = claim(("ai_expiry",), clock=lambda: later)
        assert lease
        run_job(lease, ai.expiry_handler, clock=lambda: later)
        assert db.session.get(ai.AiConversation, convo.json["id"]) is None
        assert db.session.scalar(select(func.count()).select_from(ai.AiRequest)) == 0
    assert student.get("/api/v1/student/review-items").status_code == 200


def test_untrusted_endpoint_uses_exact_hosts_and_forbids_internal_peers(app):
    config = {**app.config, "AI_BASE_URL": "https://llm.example.invalid/v1", "AI_MODEL": "fixture",
              "AI_ALLOWED_HOSTS": "llm.example.invalid", "AI_API_KEY": "fixture-key"}
    assert configured_endpoint(config).path == "/v1/chat/completions"
    for url in ("http://llm.example.invalid/v1", "https://unapproved.example.invalid/v1",
                "https://secret@llm.example.invalid/v1", "https://llm.example.invalid/v1?secret=fixture"):
        assert configured_endpoint({**config, "AI_BASE_URL": url}) is None
    for address in ("127.0.0.1", "::ffff:127.0.0.1", "::1", "192.168.0.1", "169.254.169.254"):
        assert not permissible_address(address, local=False)
    assert permissible_address("127.0.0.1", local=True)
    assert not permissible_address("169.254.169.254", local=True)
    assert permissible_address("8.8.8.8", local=False)
    assert not permissible_address("8.8.8.8", local=True)


@pytest.mark.parametrize("output", ["{}", "<html>unexpected response</html>"])
def test_twice_invalid_generation_stays_out_of_drafts(app, output):
    account(app, "ai-invalid-teacher", "teacher")
    teacher = sign_in(app, "ai-invalid-teacher")
    fake = enable(app, output, output)
    task = change(teacher, "POST", GENERATIONS, json=REQUIREMENTS)
    assert task.status_code == 202
    process_one(app)
    path = f"{GENERATIONS}/{task.json['id']}"
    assert teacher.get("/api/v1" + path).json["errorCode"] == "AI_OUTPUT_INVALID"
    assert change(teacher, "POST", path + "/accept", json={"questionIds": ["ai-logic"]}).status_code == 409
    assert len(fake.requests) == 2
