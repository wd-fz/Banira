import json
from datetime import timedelta

from conftest import account, change, sign_in
from sqlalchemy import func, select
from test_flows import STUDENT, create_class, enroll, local_import, publish

from banira.common import now
from banira.models import Assignment, Submission, db

REVIEW = "/student/review-items"
PRACTICE = "/student/practice/sets"


def test_review_and_practice_are_private_and_independent(app):
    owner = account(app, "review-teacher", "teacher")
    pupil = account(app, "review-pupil", "student", owner)
    account(app, "different-review-pupil", "student")
    teacher, student = sign_in(app, "review-teacher"), sign_in(app, "review-pupil")
    stranger = sign_in(app, "different-review-pupil")
    class_id = create_class(teacher, "复习测试班")
    enroll(app, class_id, pupil)
    doc = {"schemaVersion": 2, "renderer": "native", "title": "已批改试卷", "questions": [{
        "id": "boolean", "content": "真偽测试", "type": "true_false", "maxScoreUnits": 100,
        "grading": {"answer": True}, "knowledgePoints": ["逻辑"], "explanation": "PRIVATE_FIXTURE_TEXT",
    }]}
    imported = local_import(teacher, json.dumps(doc).encode())
    assert imported.status_code == 201, imported.json
    version_id = imported.json["versionId"]
    assignment_id = publish(teacher, version_id, [class_id])["id"]
    path = f"{STUDENT}/{assignment_id}"
    first = change(student, "POST", path + "/submit", json={
        "baseRevision": 0, "requestId": "test-review-wrong", "answers": {"boolean": False},
    })
    assert first.json["totalScoreUnits"] == 0
    assert student.get(f"/api/v1{REVIEW}").json["total"] == 1
    with app.app_context():
        db.session.get(Assignment, assignment_id).deadline_at = now() - timedelta(seconds=1)
        db.session.commit()
    row = student.get(f"/api/v1{REVIEW}", query_string={"knowledge": "逻辑"}).json["items"][0]
    assert row["solution"] is True and row["explanation"] == "PRIVATE_FIXTURE_TEXT"
    assert stranger.get(f"/api/v1{REVIEW}").json["total"] == 0
    assert change(stranger, "POST", PRACTICE, json={"reviewId": row["id"]}).status_code == 422
    assert change(student, "PATCH", f"{REVIEW}/{row['id']}", json={"state": "REVIEWED"}).json["reviewCount"] == 1
    created = change(student, "POST", PRACTICE, json={"topic": "逻辑", "count": 5})
    assert created.status_code == 201, created.json
    assert b"PRIVATE_FIXTURE_TEXT" not in created.data and b"grading" not in created.data
    item = created.json
    url = f"{PRACTICE}/{item['id']}/attempts"
    body = {"answers": {item["questions"][0]["id"]: True}, "requestId": "test-practice-own-1"}
    result = change(student, "POST", url, json=body)
    assert result.status_code == 201, result.json
    assert result.json["scoreUnits"] == 100
    assert change(student, "POST", url, json=body).json["id"] == result.json["id"]
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Submission)) == 1
        assert db.session.get(Submission, first.json["id"]).total_units == 0
    publish(teacher, version_id, [class_id])
    assert student.get(f"/api/v1{REVIEW}").json["total"] == 0
    assert student.get(f"/api/v1{PRACTICE}/{item['id']}").status_code == 409


def review_class(app):
    owner = account(app, "practice-teacher", "teacher")
    pupil = account(app, "practice-student", "student", owner)
    teacher, student = sign_in(app, "practice-teacher"), sign_in(app, "practice-student")
    group = create_class(teacher, "合成复习班")
    enroll(app, group, pupil)

    def assign(title, topics, **options):
        doc = {"schemaVersion": 2, "renderer": "native", "title": title, "questions": [{
            "id": f"t{i}", "content": f"{title}第{i}题", "type": "true_false", "maxScoreUnits": 100,
            "grading": {"answer": True}, "knowledgePoints": [topic], "explanation": "仅限本人查看",
        } for i, topic in enumerate(topics)]}
        imported = local_import(teacher, json.dumps(doc).encode())
        assert imported.status_code == 201, imported.json
        return STUDENT + "/" + publish(teacher, imported.json["versionId"], [group], **options)["id"]

    return student, assign


def submit(student, path, answers, revision=0):
    return change(student, "POST", path + "/submit", json={
        "baseRevision": revision, "requestId": f"review-check-{revision}", "answers": answers,
    })


def test_confirmed_wrong_answer_can_be_reviewed_and_practiced_before_hand_in(app):
    student, assign = review_class(app)
    work = assign("分题提交", ["布尔", "逻辑"])
    wrong = submit(student, work + "/questions/t0", {"t0": False})
    assert wrong.json["confirmed"][0]["solution"] is True
    row, = student.get("/api/v1" + REVIEW).json["items"]
    assert row["answer"] is False and row["explanation"] == "仅限本人查看"
    assert row["submittedAt"].endswith("Z")
    url = REVIEW + "/" + row["id"]
    for state in ["SAVED", "NEW", "REVIEWED", "REVIEWED", "MASTERED"]:
        assert change(student, "PATCH", url, json={"state": state}).json["state"] == state
    practice = change(student, "POST", PRACTICE, json={"reviewId": row["id"]}).json
    assert len(practice["questions"]) == 1
    assert submit(student, work, {"t0": False, "t1": True}, 1).status_code == 201
    after, = student.get("/api/v1" + REVIEW).json["items"]
    assert after["id"] == row["id"] and after["state"] == "MASTERED" and after["reviewCount"] == 1
    assert change(student, "PATCH", url, json={"state": "NEW"}).json["state"] == "NEW"
    set_url = f"{PRACTICE}/{practice['id']}"
    assert student.get("/api/v1" + set_url).status_code == 200
    body = {"requestId": "practice-empty", "answers": {}}
    assert change(student, "POST", set_url + "/attempts", json=body).status_code == 422
    body["answers"][practice["questions"][0]["id"]] = False
    assert change(student, "POST", set_url + "/attempts", json=body).status_code == 201


def test_priority_uses_submission_time_evidence_mastery_and_recent_practice(app):
    student, assign = review_class(app)
    old = assign("先提交有截止", ["偶发", "常错", "常错", "常错"])
    assert submit(student, old, {"t0": False, "t1": False, "t2": True, "t3": False}).status_code == 201
    topics = student.get("/api/v1/student/practice/recommendations").json["items"]
    assert [item["topic"] for item in topics] == ["常错", "偶发"]
    work = assign("后提交无截止", ["逻辑"] * 11, deadlineLocal=None)
    assert submit(student, work, {f"t{i}": False for i in range(11)}).status_code == 201
    row = student.get("/api/v1" + REVIEW).json["items"][0]
    assert row["assignmentTitle"] == "后提交无截止"
    url = REVIEW + "/" + row["id"]
    assert change(student, "PATCH", url, json={"state": "MASTERED"}).status_code == 200

    def draw():
        result = change(student, "POST", PRACTICE, json={"topic": "逻辑", "count": 5})
        assert result.status_code == 201, result.json
        return {q["content"] for q in result.json["questions"]}

    first, second = draw(), draw()
    assert len(first | second) == 10
    assert row["question"]["content"] not in (first | second)
    assert change(student, "PATCH", url, json={"state": "NEW"}).status_code == 200
    assert row["question"]["content"] in draw()


def test_private_review_intervals_and_mastery(app, monkeypatch):
    from banira.api import practice

    student, assign = review_class(app)
    path = assign("分散练习", ["逻辑"], deadlineLocal=None)
    assert submit(student, path, {"t0": False}).status_code == 201
    start = now()
    due = "/api/v1" + REVIEW + "?due=1"

    def expect(days, count):
        monkeypatch.setattr(practice, "now", lambda: start + timedelta(days=days))
        assert student.get("/api/v1" + STUDENT).json["dueReviewCount"] == count
        assert student.get(due).json["total"] == count

    expect(0, 0)
    expect(1, 1)
    row, = student.get(due).json["items"]
    assert row["due"]
    url = REVIEW + "/" + row["id"]
    assert change(student, "PATCH", url, json={"state": "REVIEWED"}).json["reviewCount"] == 1
    expect(3, 0)
    expect(4, 1)
    assert change(student, "PATCH", url, json={"state": "REVIEWED"}).json["reviewCount"] == 2
    expect(10, 0)
    expect(11, 1)
    assert change(student, "PATCH", url, json={"state": "MASTERED"}).status_code == 200
    expect(30, 0)
