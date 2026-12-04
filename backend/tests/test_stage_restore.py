from datetime import timedelta

from conftest import change, sign_in
from sqlalchemy import select
from test_ai import GENERATIONS, REQUIREMENTS, enable
from test_flows import STUDENT, create_class, local_import, sample_zip
from test_judging import prepare

from banira.api import schedule
from banira.common import iso, now
from banira.jobs import claim, run_job
from banira.judging import handler
from banira.models import Assignment, AssignmentTarget, Submission, db


def test_restore_recovers_attachments_answer_queue_and_scheduled_publication(app, tmp_path, monkeypatch):
    teacher, student, assignment_id = prepare(app)
    attempt = f"{STUDENT}/{assignment_id}"
    accepted = change(student, "POST", attempt + "/submit", json={
        "baseRevision": 0, "requestId": "restore-python-queue", "answers": {"program": "print(int(input()) * 2)"},
    })
    assert accepted.status_code == 202, accepted.json
    html = local_import(teacher, sample_zip(), "restore-fixture.zip")
    assert html.status_code == 201, html.json
    with app.app_context():
        assignment = db.session.get(Assignment, assignment_id)
        class_id = db.session.scalar(select(AssignmentTarget.class_id).where(AssignmentTarget.assignment_id == assignment_id))
        version = assignment.version_id
    release = now() + timedelta(minutes=10)
    planner = change(teacher, "POST", "/teacher/scheduled-publications", json={
        "classIds": [class_id], "versionId": version, "releaseAt": iso(release),
        "deadlineAt": iso(release + timedelta(hours=1)),
    })
    assert planner.status_code == 201, planner.json
    question = {"id": "restore", "type": "true_false", "content": "保留题库版本。", "maxScoreUnits": 100, "grading": {"answer": True}}
    bank = change(teacher, "POST", "/teacher/question-bank", json={"question": question})
    assert bank.status_code == 201, bank.json
    fake = enable(app)
    waiting_ai = change(teacher, "POST", GENERATIONS, json=REQUIREMENTS)
    assert waiting_ai.status_code == 202, waiting_ai.json

    archive = str(tmp_path / "stage-fixture.zip")
    runner = app.test_cli_runner()
    backed_up = runner.invoke(args=["backup", archive])
    assert backed_up.exit_code == 0, backed_up.output
    later_class = create_class(teacher, "应由恢复撤回的临时班")
    restored = runner.invoke(args=["restore", archive, "--yes"])
    assert restored.exit_code == 0, restored.output
    checked = runner.invoke(args=["check-data"])
    assert checked.exit_code == 0, checked.output
    assert "3 个附件" in checked.output

    teacher = sign_in(app, "judge-teacher")
    assert teacher.get(f"/api/v1/teacher/classes/{later_class}").status_code == 404
    preserved = teacher.get(f"/api/v1/teacher/question-bank/{bank.json['id']}").json
    assert preserved["revisionId"] == bank.json["revisionId"]
    assert teacher.get("/api/v1/ai/status").json == {"enabled": False}
    assert teacher.get(f"/api/v1{GENERATIONS}/{waiting_ai.json['id']}").json["state"] == "CANCELLED"
    tick = release + timedelta(minutes=1)
    monkeypatch.setattr(schedule, "now", lambda: tick)
    with app.app_context():
        assert claim(("ai_request",)) is None and not fake.requests
        assert run_job(claim(("judge",)), handler)
        marked = db.session.get(Submission, accepted.json["id"])
        assert marked.total_units == 500 and marked.status == "GRADED"
        assert run_job(claim(("publication",), clock=lambda: tick), schedule.handler, clock=lambda: tick)
        assert claim(("publication",), clock=lambda: tick) is None
    assert app.test_client().get("/api/v1/health").json == {"status": "ok"}
