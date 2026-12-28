import json
import os
from datetime import timedelta
from subprocess import TimeoutExpired
from time import monotonic

import pytest
from conftest import account, change, sign_in
from sqlalchemy import func, select
from test_flows import STUDENT, create_class, enroll, local_import, publish

from banira import sandbox
from banira.common import now
from banira.jobs import claim, finish, run_job
from banira.judging import grade_tests, handler
from banira.models import Assignment, BackgroundJob, JudgeRun, Submission, db

FULL = {
    "id": "program", "type": "programming_full", "content": "输出输入的整数的两倍。",
    "maxScoreUnits": 500, "starterCode": "", "language": "python",
    "samples": [{"input": "2\n", "output": "4\n"}],
    "grading": {
        "tests": [
            {"input": "7\n", "output": "14\n", "scoreUnits": 200},
            {"input": "31\n", "output": "62\n", "scoreUnits": 300},
        ],
        "referenceCode": "print(int(input()) * 2)  # HIDDEN_REFERENCE",
        "releaseReference": False,
    },
}


def test_output_limit_distinguishes_exact_and_truncated_results(app):
    app.config["PYTHON_OUTPUT_LIMIT"] = 16
    tests = [{"input": "16", "output": "x" * 16, "scoreUnits": 100},
             {"input": "17", "output": "x" * 16, "scoreUnits": 100}]
    with app.app_context():
        score, results = grade_tests("print('x' * int(input()), end='')", tests, monotonic() + 15)
        assert score == 100
        assert results == [
            {"passed": True, "status": "ok", "verdict": "AC"},
            {"passed": False, "status": "output_limit", "verdict": "OLE"},
        ]
        code = "import sys\nprint('x' * 16, end='')\nprint('e' * 17, end='', file=sys.stderr)"
        assert grade_tests(code, tests[:1], monotonic() + 15) == (
            0, [{"passed": False, "status": "output_limit", "verdict": "OLE"}],
        )


@pytest.mark.skipif(os.name != "posix", reason="POSIX process reaping check")
@pytest.mark.parametrize("stall", [False, True])
def test_isolated_runner_reaps_timed_out_or_crashed_child(app, tmp_path, monkeypatch, stall):
    child = tmp_path / "fixture_runner.py"
    pid_file = tmp_path / "pid"
    cwd_file = tmp_path / "cwd"
    child.write_text(
        "import os, sys, time\nfrom pathlib import Path\n"
        f"Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
        f"Path({str(cwd_file)!r}).write_text(os.getcwd())\n"
        + ("time.sleep(20)\n" if stall else "os._exit(3)\n"),
        encoding="utf-8",
    )
    monkeypatch.setattr(sandbox, "__file__", str(child))
    with app.app_context():
        if stall:
            with pytest.raises(TimeoutExpired):
                sandbox.isolated_batch("print(1)", [""], monotonic() + 1.5)
        else:
            assert sandbox.isolated_batch("print(1)", [""], monotonic() + 5) == [sandbox.Result("unavailable")]
    from pathlib import Path

    assert not Path(cwd_file.read_text(encoding="utf-8")).exists()
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text(encoding="utf-8")), 0)


def prepare(app):
    owner = account(app, "judge-teacher", "teacher")
    pupil = account(app, "judge-student", "student", owner)
    teacher, student = sign_in(app, "judge-teacher"), sign_in(app, "judge-student")
    class_id = create_class(teacher, "判分测试班")
    enroll(app, class_id, pupil)
    document = {"schemaVersion": 2, "renderer": "native", "title": "编程", "questions": [FULL]}
    imported = local_import(teacher, json.dumps(document).encode())
    assert imported.status_code == 201, imported.json
    assignment = publish(teacher, imported.json["versionId"], [class_id])
    return teacher, student, assignment["id"]


def test_full_python_receipt_partial_score_and_private_tests(app):
    teacher, student, assignment_id = prepare(app)
    path = f"{STUDENT}/{assignment_id}"
    attempt = student.get(f"/api/v1{path}")
    assert attempt.json["questions"][0]["starterCode"] == ""
    assert b"HIDDEN_REFERENCE" not in attempt.data and b"grading" not in attempt.data
    body = {"baseRevision": 0, "requestId": "test-async-accept-1", "answers": {"program": "print(14)"}}
    response = change(student, "POST", f"{path}/submit", json=body)
    assert response.status_code == 202, response.json
    receipt = response.json
    assert receipt["status"] == "PENDING_JUDGE" and receipt["totalScoreUnits"] is None
    assert change(student, "POST", f"{path}/submit", json=body).json["id"] == receipt["id"]
    changed = change(student, "POST", f"{path}/submit", json={**body, "answers": {"program": "print(62)"}})
    assert changed.status_code == 409
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(BackgroundJob)) == 1
        assignment = db.session.get(Assignment, assignment_id)
        assignment.deadline_at = now() - timedelta(seconds=2)
        db.session.commit()
        assert run_job(claim(("judge",)), handler)
        stored = db.session.get(Submission, receipt["id"])
        assert stored.status == "GRADED" and not stored.judge_pending
        assert stored.total_units == 250 and stored.objective_units == 250
        run = db.session.scalar(select(JudgeRun))
        assert run.state == "SUCCEEDED"
        assert [test["verdict"] for outcome in run.results.values() for test in outcome["tests"]] == ["AC", "WA"]
    result = student.get(f"/api/v1{path}/result")
    answer = result.json["answers"][0]
    assert answer["tests"] == {"passed": 1, "total": 2}
    assert answer["verdicts"] == ["AC", "WA"]
    assert b'"stdout"' not in result.data and b'"stderr"' not in result.data
    assert "solution" not in answer and b"HIDDEN_REFERENCE" not in result.data
    assert "input" not in answer["tests"]
    detail = teacher.get(f"/api/v1/teacher/submissions/{receipt['id']}").json
    assert len(detail["answers"][0]["tests"]) == 2
    assert "stdout" in detail["answers"][0]["detail"]["tests"][1]


def test_outstanding_job_cannot_be_manually_overridden(app):
    teacher, student, assignment_id = prepare(app)
    receipt = change(student, "POST", f"{STUDENT}/{assignment_id}/submit", json={
        "baseRevision": 0, "requestId": "test-async-manual-1", "answers": {"program": "print(int(input()) * 2)"},
    }).json
    with app.app_context():
        lease = claim(("judge",))
        result = handler.run(lease.payload)
    changed = change(teacher, "PUT", f"/teacher/submissions/{receipt['id']}/grades", json={
        "revision": 0, "grades": [{"questionId": "program", "scoreUnits": 400, "feedback": "人工复核"}],
    })
    assert changed.status_code == 422, changed.json
    with app.app_context():
        assert finish(lease, handler, result)
        saved = db.session.get(Submission, receipt["id"])
        assert saved.total_units == 500 and saved.status == "GRADED" and not saved.judge_pending
        revision = saved.revision
    path = f"/teacher/submissions/{receipt['id']}"
    for units in (0, 415):
        result = change(teacher, "PUT", path + "/grades", json={
            "revision": revision, "grades": [{"questionId": "program", "scoreUnits": units, "feedback": "调整评分"}],
        })
        assert result.status_code == 200 and result.json["status"] == "GRADED"
        revision = result.json["revision"]
        review = teacher.get("/api/v1" + path).json
        assert review["answers"][0]["detail"]["autoScoreUnits"] == 500
        assert review["score"]["totalScoreUnits"] == review["score"]["objectiveScoreUnits"] == units
        assert change(teacher, "POST", path + "/rejudge").status_code == 422


def test_missing_runtime_enters_review_and_can_be_retried(app, tmp_path):
    teacher, student, assignment_id = prepare(app)
    receipt = change(student, "POST", f"{STUDENT}/{assignment_id}/submit", json={
        "baseRevision": 0, "requestId": "test-async-unavailable", "answers": {"program": "print(int(input()) * 2)"},
    }).json
    original = app.config["PYTHON_WASM"]
    app.config["PYTHON_WASM"] = tmp_path / "missing.wasm"
    with app.app_context():
        clock = now()
        for advance in (0, 2, 4):
            clock += timedelta(seconds=advance)
            assert run_job(claim(("judge",), clock=lambda: clock), handler, clock=lambda: clock)
        failed = db.session.get(Submission, receipt["id"])
        assert (failed.status, failed.total_units, failed.judge_pending) == ("PENDING_REVIEW", None, False)
    app.config["PYTHON_WASM"] = original
    path = f"/teacher/submissions/{receipt['id']}/rejudge"
    assert change(teacher, "POST", path).status_code == 202
    assert change(teacher, "POST", path).status_code == 202
    with app.app_context():
        assert run_job(claim(("judge",)), handler)
        graded = db.session.get(Submission, receipt["id"])
        assert (graded.status, graded.total_units, graded.judge_pending) == ("GRADED", 500, False)
        assert db.session.scalars(select(JudgeRun.state).order_by(JudgeRun.generation)).all() == ["FAILED", "SUCCEEDED"]


def test_queue_rejection_keeps_draft_and_retry_creates_one_receipt(app):
    _, student, assignment = prepare(app)
    work = f"{STUDENT}/{assignment}"
    original = {"baseRevision": 0, "answers": {"program": "print(0)"}}
    saved = change(student, "PUT", work + "/draft", json=original).json
    body = {"requestId": "retry-after-full-queue", "baseRevision": saved["revision"],
            "answers": {"program": "print(int(input()) * 2)"}}
    app.config["JUDGE_PENDING_PER_STUDENT"] = 0
    rejected = change(student, "POST", work + "/submit", json=body)
    assert rejected.status_code == 429 and rejected.json["error"]["code"] == "JUDGE_QUEUE_LIMIT"
    assert student.get("/api/v1" + work + "/draft").json == saved
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Submission)) == 0
    app.config["JUDGE_PENDING_PER_STUDENT"] = 1
    first = change(student, "POST", work + "/submit", json=body)
    assert first.status_code == 202
    assert change(student, "POST", work + "/submit", json=body).json["id"] == first.json["id"]
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Submission)) == 1
        assert db.session.scalar(select(func.count()).select_from(BackgroundJob)) == 1
