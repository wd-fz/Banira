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
    assert student.get(f"/api/v1{REVIEW}").json["total"] == 0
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
