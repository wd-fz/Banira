from datetime import timedelta

from conftest import account, change, sign_in
from sqlalchemy import func, select
from test_flows import STUDENT, create_class, enroll, local_import, publish

from banira.api import schedule
from banira.common import iso, now
from banira.jobs import claim, run_job
from banira.models import Assignment, AssignmentStudent, ScheduledPublication, Submission, db

PLANS = "/teacher/scheduled-publications"


def classroom(app):
    owner = account(app, "schedule-teacher", "teacher")
    pupil = account(app, "schedule-student", "student", owner)
    teacher = sign_in(app, "schedule-teacher")
    class_id = create_class(teacher, "预约发布班")
    enroll(app, class_id, pupil)
    imported = local_import(teacher)
    assert imported.status_code == 201
    return owner, teacher, class_id, imported.json["versionId"]


def test_delayed_publication_freezes_the_roster_once(app, monkeypatch):
    owner, teacher, class_id, version_id = classroom(app)
    timestamp = now()
    release = timestamp + timedelta(minutes=30)
    payload = {
        "versionId": version_id, "classIds": [class_id], "releaseAt": iso(release),
        "deadlineAt": iso(release + timedelta(hours=1)),
    }
    created = change(teacher, "POST", PLANS, json=payload)
    assert created.status_code == 201, created.json
    plan_id = created.json["id"]
    new_pupil = account(app, "scheduled-added", "student", owner)
    enroll(app, class_id, new_pupil)
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Assignment)) == 0
        assert claim(("publication",), clock=lambda: release - timedelta(seconds=1)) is None
        tick = release + timedelta(minutes=1)
        monkeypatch.setattr(schedule, "now", lambda: tick)
        assert run_job(claim(("publication",), clock=lambda: tick), schedule.handler, clock=lambda: tick)
        row = db.session.get(ScheduledPublication, plan_id)
        assert row.state == "PUBLISHED"
        assert db.session.get(AssignmentStudent, (row.assignment_id, new_pupil)) is not None
        assert db.session.scalar(select(func.count()).select_from(Assignment)) == 1
        assert claim(("publication",), clock=lambda: tick) is None
    assert change(teacher, "POST", f"{PLANS}/{plan_id}/publish-now", json={"revision": 0}).status_code == 409


def test_supplement_idempotency_and_deadline_extension(app):
    owner, teacher, class_id, version_id = classroom(app)
    assignment = publish(teacher, version_id, [class_id])
    assignment_id = assignment["id"]
    original = sign_in(app, "schedule-student")
    result = change(original, "POST", f"{STUDENT}/{assignment_id}/submit", json={
        "baseRevision": 0, "requestId": "scheduled-original", "answers": {},
    })
    assert result.status_code == 201, result.json
    pupil = account(app, "supplement-student", "student", owner)
    enroll(app, class_id, pupil)
    other = account(app, "supplement-other", "student", owner)
    new = sign_in(app, "supplement-student")
    path = f"/teacher/assignments/{assignment_id}/supplement"
    assert new.get(f"/api/v1{STUDENT}/{assignment_id}").status_code == 404
    assert change(teacher, "POST", path + "/preview", json={"studentIds": [other]}).status_code == 404
    preview = change(teacher, "POST", path + "/preview", json={"studentIds": [pupil]})
    assert preview.json["addedCount"] == 1
    body = {"studentIds": [pupil], "requestId": "supplement-original"}
    receipt = change(teacher, "POST", path, json=body)
    assert receipt.status_code == 201, receipt.json
    assert receipt.json["addedCount"] == 1 and receipt.json["previousCount"] == 1
    assert change(teacher, "POST", path, json=body).json == receipt.json
    assert new.get(f"/api/v1{STUDENT}/{assignment_id}").status_code == 200
    with app.app_context():
        original = db.session.get(Submission, result.json["id"])
        assert original.total_units == result.json["totalScoreUnits"]
        row = db.session.get(Assignment, assignment_id)
        row.deadline_at = now() - timedelta(hours=1)
        db.session.commit()
    deadline = (now() + timedelta(hours=9)).isoformat(timespec="minutes")
    assert change(teacher, "PATCH", f"/teacher/assignments/{assignment_id}", json={"deadlineLocal": deadline}).status_code == 200
    enroll(app, class_id, other)
    blocked = change(teacher, "POST", path, json={"studentIds": [other], "requestId": "supplement-closed"})
    assert blocked.status_code == 409 and blocked.json["error"]["code"] == "SUPPLEMENT_CLOSED"
