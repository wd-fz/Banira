from datetime import timedelta

from conftest import change, sign_in
from sqlalchemy import select, text
from test_flows import STUDENT, publish
from test_schedule import PLANS, classroom

from banira.api import student
from banira.common import iso, now
from banira.jobs import claim, run_job
from banira.models import Assignment, Draft, Submission, db


def launch(app):
    _, teacher, group, version = classroom(app)
    body = {"versionId": version, "classIds": [group], "expectedAudienceCount": 1}
    result = change(teacher, "POST", "/teacher/assignments", json=body)
    assert result.status_code == 201, result.json
    identity = result.json["id"]
    return teacher, sign_in(app, "schedule-student"), identity, f"{STUDENT}/{identity}"


def test_open_ended_and_immutable(app):
    teacher, pupil, identity, work = launch(app)
    data = pupil.get("/api/v1" + work).json
    assert data["editable"] and data["assignment"]["deadlineAt"] is None
    assert pupil.get("/api/v1" + work + "/draft").json["confirmed"] == []
    answers = {"output": "a", "strings": False}
    first = {"baseRevision": 0, "answers": answers, "requestId": "question-confirm-1"}
    url = work + "/questions/output/submit"
    assert change(pupil, "POST", url, json={**first, "answers": {}}).status_code == 422
    assert change(pupil, "POST", work + "/questions/unknown/submit", json=first).status_code == 404
    saved = change(pupil, "POST", url, json=first)
    assert saved.status_code == 200, saved.json
    review, = saved.json["confirmed"]
    assert review["solution"] == "a" and review["explanation"].startswith("print()")
    assert review["scoreUnits"] == review["question"]["maxScoreUnits"]
    assert change(pupil, "POST", url, json=first).json == saved.json
    assert pupil.get("/api/v1" + work + "/draft").json == saved.json
    assert pupil.get("/api/v1" + work + "/result").status_code == 404
    assert change(pupil, "POST", url, json={**first, "requestId": "question-confirm-2"}).status_code == 409
    for forged in ({}, {"output": "b"}, {"output": None}):
        update = {"baseRevision": 1, "answers": forged}
        for verb, path, payload in [
            ("PUT", "/draft", update), ("POST", "/submit", {**update, "requestId": "modified-final-1"}),
        ]:
            result = change(pupil, verb, work + path, json=payload)
            assert result.status_code == 409 and result.json["error"]["code"] == "QUESTION_LOCKED"
    next_answer = {**first, "baseRevision": 1, "requestId": "question-confirm-2"}
    second = change(pupil, "POST", work + "/questions/strings/submit", json=next_answer)
    assert second.json["confirmed"][1]["answer"] is False
    assert len(second.json["confirmed"]) == 2
    denied = change(pupil, "PUT", work + "/draft", json={"baseRevision": 1, "answers": {"output": "a"}})
    assert denied.status_code == 409 and denied.json["error"]["code"] == "DRAFT_CONFLICT"
    assert teacher.get(f"/api/v1/teacher/assignments/{identity}").json["deadlineAt"] is None
    row, = teacher.get(f"/api/v1/teacher/assignments/{identity}/submissions").json["rows"]["items"]
    assert row["confirmedCount"] == 2 and row["questionCount"] == 6 and row["id"] is None
    finished = change(pupil, "POST", work + "/submit", json={
        **next_answer, "baseRevision": 2, "requestId": "final-confirm-3",
    })
    assert finished.status_code == 201
    assert pupil.get("/api/v1" + work + "/result").json["answers"][0]["solution"] == "a"


def test_close_collects_only_locked_questions(app, monkeypatch):
    teacher, pupil, identity, work = launch(app)
    first = {"baseRevision": 0, "answers": {"output": "a", "strings": False}, "requestId": "single-answer-1"}
    assert change(pupil, "POST", work + "/questions/output/submit", json=first).status_code == 200
    path = f"/teacher/assignments/{identity}"
    for days in (1, 2):
        due = (now() + timedelta(days=days, hours=8)).isoformat(timespec="minutes")
        assert change(teacher, "PATCH", path, json={"deadlineLocal": due}).status_code == 200
    with app.app_context():
        deadline = db.session.get(Assignment, identity).deadline_at
        for offset in (-1, 1):
            stamp = deadline + timedelta(hours=offset)
            monkeypatch.setattr(student, "now", lambda: stamp)
            job = claim(("close_attempt",), clock=lambda: stamp)
            assert run_job(job, student.close_handler, clock=lambda: stamp)
            if offset < 0:
                assert not db.session.scalar(select(Submission))
        assert not db.session.scalar(select(Draft))
        assert db.session.scalar(select(Submission)).submitted_at == deadline
    result = pupil.get("/api/v1" + work + "/result").json
    assert result["answers"][0]["answer"] == "a"
    assert result["answers"][2]["answer"] is None


def test_schedule_without_deadline(app):
    _, teacher, group, version = classroom(app)
    body = {"versionId": version, "classIds": [group], "releaseAt": iso(now() + timedelta(hours=1))}
    created = change(teacher, "POST", PLANS, json=body)
    assert created.status_code == 201 and created.json["deadlineAt"] is None
    result = change(teacher, "POST", PLANS + "/" + created.json["id"] + "/publish-now",
                    json={"revision": created.json["revision"]})
    assert result.status_code == 200 and result.json["deadlineAt"] is None


def test_migration_preserves_timed_work_and_refuses_to_discard_locks(app):
    _, teacher, group, version = classroom(app)
    work = f"{STUDENT}/{publish(teacher, version, [group])['id']}"
    pupil = sign_in(app, "schedule-student")
    release = now() + timedelta(hours=4)
    plan = {
        "versionId": version, "classIds": [group], "releaseAt": iso(release),
        "deadlineAt": iso(release + timedelta(hours=1)),
    }
    assert change(teacher, "POST", PLANS, json=plan).status_code == 201
    answers = {"output": "a"}
    draft = {"baseRevision": 0, "answers": answers}
    assert change(pupil, "PUT", work + "/draft", json=draft).status_code == 200

    def snapshot():
        with app.app_context():
            assert not db.session.execute(text("PRAGMA foreign_key_check")).all()
            return (
                db.session.execute(text("SELECT id, deadline_at FROM assignments")).one(),
                db.session.execute(text("SELECT id, deadline_at FROM scheduled_publications")).one(),
                db.session.execute(text("SELECT revision, answers FROM drafts")).one(),
            )

    original = snapshot()
    runner = app.test_cli_runner()
    for command in (["downgrade", "0c429ba1e7a2"], ["upgrade"]):
        result = runner.invoke(args=["db", *command])
        assert result.exit_code == 0, result.output
        assert snapshot() == original

    confirmed = {"requestId": "migration-confirm-1", "baseRevision": 1, "answers": answers}
    assert change(pupil, "POST", work + "/questions/output/submit", json=confirmed).status_code == 200
    assert runner.invoke(args=["db", "downgrade", "0c429ba1e7a2"]).exit_code != 0
    assert len(pupil.get("/api/v1" + work + "/draft").json["confirmed"]) == 1


def test_student_priorities_and_roster_labels(app):
    from conftest import account
    from test_flows import create_class, enroll

    owner, teacher, group, version = classroom(app)
    other = create_class(teacher, "别的班")
    enroll(app, other, account(app, "other-pupil", "student", owner))
    pupil = sign_in(app, "schedule-student")
    body = {"versionId": version, "classIds": [group, other], "expectedAudienceCount": 2}
    old, new = [change(teacher, "POST", "/teacher/assignments", json=body).json["id"] for _ in range(2)]
    due = publish(teacher, version, [group, other])["id"]
    with app.app_context():
        db.session.get(Assignment, old).published_at -= timedelta(days=1)
        db.session.commit()
    url = "/api/v1" + STUDENT
    data = pupil.get(url).json
    items = data["assignments"]["items"]
    assert [item["id"] for item in items] == [due, new, old]
    assert items[1]["publishedAt"] > items[2]["publishedAt"]
    assert all(item["classLabel"] == "预约发布班" for item in items)
    assert data["nextAssignment"]["id"] == due
    assert change(pupil, "PUT", f"{STUDENT}/{old}/draft", json={
        "baseRevision": 0, "answers": {"output": "b"},
    }).status_code == 200
    data = pupil.get(url).json
    assert data["nextAssignment"]["id"] == old == data["assignments"]["items"][0]["id"]
    assert change(pupil, "POST", f"{STUDENT}/{due}/submit", json={
        "baseRevision": 0, "answers": {}, "requestId": "submit-priority",
    }).status_code == 201
    assert [item["id"] for item in pupil.get(url).json["assignments"]["items"]] == [old, new, due]
    assert pupil.get("/api/v1/student/grades").json["items"][0]["classLabel"] == "预约发布班"
