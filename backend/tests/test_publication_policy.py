import json
from datetime import timedelta

import pytest
from conftest import account, change, sign_in
from sqlalchemy import select
from test_flows import STUDENT, enroll, local_import
from test_judging import FULL
from test_programs import program
from test_schedule import PLANS, classroom

from banira.common import iso, now
from banira.jobs import claim, run_job
from banira.models import Assignment, AuditLog, BackgroundJob, ClassMember, ClassRoom, db

ASSIGN = "/teacher/assignments"
REVIEW = "/student/review-items"
SETS = "/student/practice/sets"


def due():
    return (now() + timedelta(days=1, hours=8)).isoformat(timespec="minutes")


def offer(app, **options):
    owner, teacher, group, version = classroom(app)
    if options.pop("extra_student", False):
        enroll(app, group, account(app, "also-enrolled", "student", owner))
    questions = options.pop("questions", [FULL] if options.pop("full", False) else None)
    if questions is not None:
        manifest = {"schemaVersion": 2, "renderer": "native", "title": "完整程序", "questions": questions}
        version = local_import(teacher, json.dumps(manifest).encode()).json["versionId"]
    body = {"versionId": version, "classIds": [group], "title": " 学生看到的标题 ", **options}
    preview = change(teacher, "POST", ASSIGN + "/preview", json=body)
    assert preview.status_code == 200, preview.json
    data = preview.json
    assert data["title"] == "学生看到的标题" and data["versionNumber"] == 1
    assert data["classNames"] == ["预约发布班"] and data["versionTitle"]
    assert data["questionCount"] > 0 and data["maxScoreUnits"] > 0
    result = change(teacher, "POST", ASSIGN, json={**body, "expectedAudienceCount": data["audienceCount"]})
    assert result.status_code == 201, result.json
    key = result.json["id"]
    return teacher, sign_in(app, "schedule-student"), key, STUDENT + "/" + key


def attempt(revision, answers, request_id=None):
    return {"baseRevision": revision, "answers": answers, "requestId": request_id or f"policy-attempt-{revision}"}


def run(app, kind):
    with app.app_context():
        job = claim((kind,))
        assert job is not None
        assert run_job(job, app.extensions["banira_job_handlers"][kind])


def get(client, path):
    return client.get("/api/v1" + path)


def assert_hidden(response):
    for private in (b'"solution"', b'"explanation"', b'"scoreUnits"', b'"blankMatches"', b'"tests"', b'"feedback"'):
        assert private not in response.data


@pytest.mark.parametrize("policy", ["submission", "deadline"])
def test_disclosure_checked_on_draft_conflict_result_practice_and_grades(app, policy):
    teacher, student, key, work = offer(app, solutionPolicy=policy, deadlineLocal=due())
    assert get(student, work).json["assignment"]["solutionPolicy"] == policy
    answers = {"output": "b"}
    first = change(student, "POST", work + "/questions/output/submit", json=attempt(0, answers))
    assert first.json["confirmed"][0]["withheld"]
    assert_hidden(first)
    assert_hidden(get(student, work + "/draft"))
    conflict = change(student, "PUT", work + "/draft", json={"baseRevision": 0, "answers": {}})
    assert conflict.status_code == 409
    assert_hidden(conflict)
    final = change(student, "POST", work + "/submit", json=attempt(1, answers))
    assert final.status_code == 201
    if policy == "deadline":
        assert final.json["scoresWithheld"] and final.json["objectiveScoreUnits"] is None
        assert_hidden(get(student, work + "/result"))
        assert get(student, "/student/grades").json["items"][0]["totalScoreUnits"] is None
        assert get(student, REVIEW).json["total"] == 0
        assert get(student, "/student/practice/recommendations").json["items"] == []
        assert change(student, "POST", SETS, json={}).status_code == 422
        assert change(teacher, "PATCH", ASSIGN + "/" + key, json={"deadlineLocal": None}).status_code == 422
        assert change(teacher, "PATCH", ASSIGN + "/" + key, json={"solutionPolicy": "question"}).status_code == 422
        with app.app_context():
            db.session.get(Assignment, key).deadline_at = now() - timedelta(seconds=1)
            db.session.commit()
        assert change(teacher, "PATCH", ASSIGN + "/" + key, json={"deadlineLocal": due()}).status_code == 409
    result = get(student, work + "/result").json
    assert not result["scoresWithheld"] and result["totalScoreUnits"] == 0
    assert result["answers"][0]["solution"] == "a" and result["answers"][0]["explanation"]


def test_retry_is_once_only_idempotent_and_uses_final_score(app):
    teacher, student, _, work = offer(app, allowRetry=True)
    path = work + "/questions/output/submit"
    request = attempt(0, {"output": "b"})
    first = change(student, "POST", path, json=request)
    assert_hidden(first)
    assert first.json["confirmed"] == [] and first.json["retries"] == [
        {"questionId": "output", "pending": False, "unavailable": False},
    ]
    assert change(student, "POST", path, json=request).json == first.json
    assert change(student, "POST", path, json=attempt(1, {"output": "a"}, request["requestId"])).status_code == 409
    second = change(student, "POST", path, json=attempt(1, {"output": "a"}))
    assert second.json["retries"] == []
    checked, = second.json["confirmed"]
    assert checked["solution"] == "a" and checked["firstScoreUnits"] == 0 and checked["scoreUnits"] == 1000
    assert change(student, "POST", path, json=attempt(2, {"output": "b"})).status_code == 409
    receipt = change(student, "POST", work + "/submit", json=attempt(2, {"output": "a"}))
    assert receipt.json["totalScoreUnits"] == 1000
    assert get(student, work + "/result").json["answers"][0]["firstScoreUnits"] == 0
    detail = get(teacher, "/teacher/submissions/" + receipt.json["id"]).json
    assert detail["answers"][0]["firstScoreUnits"] == 0
    assert detail["answers"][0]["scoreUnits"] == 1000


@pytest.mark.parametrize("correct", [True, False])
def test_full_program_first_attempt_runs_in_worker_and_never_returns_private_cases(app, correct):
    _, student, _, work = offer(app, full=True, allowRetry=True)
    url = work + "/questions/program/submit"
    code = "print(int(input()) * 2)"
    request = attempt(0, {"program": code if correct else "print(0)"})
    first = change(student, "POST", url, json=request)
    assert first.json["retries"][0]["pending"]
    assert change(student, "POST", url, json=request).json == first.json
    assert change(student, "POST", url, json=attempt(1, {"program": code})).status_code == 409
    with app.app_context():
        job = db.session.scalar(select(BackgroundJob).where(BackgroundJob.kind == "first_program"))
        assert set(job.payload) == {"studentId", "assignmentId", "questionId"}
    run(app, "first_program")
    if not correct:
        draft = get(student, work + "/draft")
        assert not draft.json["retries"][0]["pending"]
        assert_hidden(draft)
        second = change(student, "POST", url, json=attempt(draft.json["revision"], {"program": code}))
        assert second.status_code == 202, second.json
        run(app, "judge")
    result = get(student, work + "/result")
    assert b"stdout" not in result.data and b"HIDDEN_REFERENCE" not in result.data
    assert result.json["totalScoreUnits"] == 500, result.json
    assert result.json["answers"][0]["firstScoreUnits"] == (500 if correct else 0)


def test_withdrawal_and_stopping_preserve_history_and_exclude_unsent_edits(app):
    teacher, student, key, work = offer(app, extra_student=True, allowRetry=True,
                                       solutionPolicy="deadline", deadlineLocal=due())
    target = ASSIGN + "/" + key
    other = sign_in(app, "also-enrolled")
    assert change(teacher, "PATCH", target + "/title", json={"title": "修正作业名"}).status_code == 200
    assert get(student, work).json["assignment"]["title"] == "修正作业名"
    draft = change(student, "PUT", work + "/draft", json={"baseRevision": 0, "answers": {"output": "b"}})
    assert draft.status_code == 200
    assert not get(teacher, target).json["canWithdraw"]
    assert change(teacher, "POST", target + "/withdraw", json={}).status_code == 409
    change(student, "POST", work + "/questions/output/submit", json=attempt(1, {"output": "b"}))
    edit = {"baseRevision": 2, "answers": {"output": "a", "strings": False}}
    assert change(student, "PUT", work + "/draft", json=edit).status_code == 200
    assert change(teacher, "POST", target + "/stop", json={"hideUnstarted": True}).status_code == 200
    assert get(other, STUDENT).json["assignments"]["total"] == 0
    assert get(other, work + "/draft").status_code == 404
    assert change(other, "POST", work + "/submit", json=attempt(0, {})).status_code == 404
    assert not get(student, work).json["editable"]
    assert change(student, "POST", work + "/submit", json=attempt(3, edit["answers"])).status_code == 409
    assert change(teacher, "PATCH", target, json={"deadlineLocal": due()}).status_code == 409
    assert not get(teacher, target + "/supplement").json["available"]
    run(app, "close_attempt")
    result = get(student, work + "/result")
    assert_hidden(result)
    assert result.json["answers"][0]["answer"] == "b"
    assert result.json["answers"][2]["answer"] is None
    assert get(teacher, target).json["submittedCount"] == 1


def test_unstarted_withdrawal_scoped_audited_and_irreversible(app):
    teacher, student, key, work = offer(app)
    account(app, "wrong-owner", "teacher")
    target = ASSIGN + "/" + key
    assert change(sign_in(app, "wrong-owner"), "POST", target + "/withdraw", json={}).status_code == 404
    assert get(teacher, target).json["canWithdraw"]
    assert change(teacher, "POST", target + "/withdraw", json={}).status_code == 200
    assert get(student, STUDENT).json["assignments"]["total"] == 0
    assert get(student, work).status_code == get(student, work + "/draft").status_code == 404
    assert change(student, "POST", work + "/submit", json=attempt(0, {})).status_code == 404
    assert get(teacher, target).json["withdrawnAt"]
    assert get(teacher, "/teacher/submissions").json["rows"]["total"] == 0
    with app.app_context():
        assert db.session.scalar(select(AuditLog.id).where(
            AuditLog.action == "withdraw_assignment", AuditLog.target_id == key,
        ))
    assert app.test_cli_runner().invoke(args=["db", "downgrade", "b9a43c5072ed"]).exit_code != 0
    assert get(student, work).status_code == 404


def test_delete_preserves_submissions_and_drafts_but_removes_access(app):
    teacher, student, key, work = offer(app, extra_student=True)
    target = ASSIGN + "/" + key
    other_student = sign_in(app, "also-enrolled")
    account(app, "wrong-owner", "teacher")
    other = sign_in(app, "wrong-owner")
    assert change(student, "POST", work + "/submit", json=attempt(0, {"output": "b"})).status_code == 201
    draft = {"baseRevision": 0, "answers": {"output": "a"}}
    assert change(other_student, "PUT", work + "/draft", json=draft).status_code == 200
    before = get(student, work + "/result").json
    assert before["answers"] and get(student, REVIEW).json["total"]
    assert change(other, "DELETE", target).status_code == 404
    assert change(student, "DELETE", target).status_code == 403
    assert change(teacher, "DELETE", target).status_code == 200
    assert change(teacher, "DELETE", target).status_code == 404
    assert change(other, "POST", target + "/restore").status_code == 404
    assert not get(other, ASSIGN + "?deleted=1").json["assignments"]["items"]
    assert not get(teacher, ASSIGN).json["assignments"]["items"]
    item, = get(teacher, ASSIGN + "?deleted=1").json["assignments"]["items"]
    assert item["id"] == key and item["submittedCount"] == 1
    dashboard = get(teacher, "/teacher/dashboard").json
    assert not dashboard["recent"] and not dashboard["counts"]["publications"]
    assert get(teacher, "/teacher/submissions").json["rows"]["total"] == 0
    for suffix in ("", "/submissions", "/export", "/export.xlsx", "/supplement"):
        assert get(teacher, target + suffix).status_code == 404
    assert get(teacher, "/teacher/analytics/assignments/" + key).status_code == 404
    analytics = get(teacher, "/teacher/analytics").json
    assert not analytics["overview"]["assignments"] and not analytics["facts"]["assignments"]
    assert change(teacher, "POST", target + "/stop", json={}).status_code == 404
    assert get(student, STUDENT).json["assignments"]["total"] == 0
    assert get(student, "/student/grades").json["total"] == get(student, REVIEW).json["total"] == 0
    assert get(student, work + "/result").status_code == 404
    assert get(other_student, work + "/draft").status_code == 404
    assert change(other_student, "POST", work + "/submit", json=attempt(1, {})).status_code == 404
    assert change(teacher, "POST", target + "/restore").status_code == 200
    assert change(teacher, "POST", target + "/restore").status_code == 404
    assert get(teacher, ASSIGN + "?deleted=1").json["assignments"]["total"] == 0
    assert get(teacher, target).json["submittedCount"] == 1
    assert get(student, work + "/result").json == before
    assert get(other_student, work + "/draft").json["answers"] == draft["answers"]
    with app.app_context():
        events = set(db.session.scalars(select(AuditLog.action).where(AuditLog.target_id == key)))
        assert {"delete_assignment", "restore_assignment"} <= events


def test_all_classes_across_pages_and_overlapping_rosters(app):
    owner, teacher, group, version = classroom(app)
    with app.app_context():
        extra = [ClassRoom(owner_id=owner, name=f"班级{i}") for i in range(100)]
        db.session.add_all([*extra, ClassRoom(owner_id=owner, name="已归档", archived_at=now())])
        db.session.flush()
        pupil = db.session.scalar(select(ClassMember.student_id).where(ClassMember.class_id == group))
        db.session.add(ClassMember(student_id=pupil, class_id=extra[0].id))
        db.session.commit()
    ids = [item["id"] for item in get(teacher, ASSIGN).json["classes"]]
    assert len(ids) == 101 and group in ids
    body = {"versionId": version, "classIds": ids}
    assert change(teacher, "POST", ASSIGN + "/preview", json=body).json["audienceCount"] == 1
    assert change(teacher, "POST", ASSIGN, json={**body, "expectedAudienceCount": 1}).status_code == 201
    body["releaseAt"] = iso(now() + timedelta(hours=1))
    assert set(change(teacher, "POST", PLANS, json=body).json["classIds"]) == set(ids)


def test_schedules_validate_and_freeze_disclosure_settings(app):
    _, teacher, group, version = classroom(app)
    body = {"versionId": version, "classIds": [group], "solutionPolicy": "deadline", "allowRetry": True}
    assert change(teacher, "POST", ASSIGN, json=body).status_code == 422
    body["releaseAt"] = iso(now() + timedelta(hours=1))
    assert change(teacher, "POST", PLANS, json=body).status_code == 422
    body["deadlineAt"] = iso(now() + timedelta(hours=2))
    plan = change(teacher, "POST", PLANS, json=body).json
    assert plan["solutionPolicy"] == "deadline" and plan["allowRetry"]
    published = change(teacher, "POST", PLANS + "/" + plan["id"] + "/publish-now", json={"revision": 0})
    assert published.status_code == 200, published.json
    data = get(teacher, ASSIGN + "/" + published.json["assignmentId"]).json
    assert data["solutionPolicy"] == "deadline" and data["allowRetry"]
    target = ASSIGN + "/" + data["id"]
    assert change(teacher, "DELETE", target).status_code == 200
    assert get(teacher, PLANS).json["plans"]["total"] == 0
    assert change(teacher, "POST", target + "/restore").status_code == 200
    assert get(teacher, PLANS).json["plans"]["items"][0]["assignmentId"] == data["id"]


def test_prompts_and_private_hints_apply_in_worker_retries_and_final_grades(app):
    hint = "把输入转换成整数后再运算。"
    question = {
        **FULL, "ignoreInputPrompts": True,
        "grading": {**FULL["grading"], "retryHint": hint},
    }
    _, student, _, path = offer(app, questions=[question], allowRetry=True)
    work = get(student, path)
    assert work.json["questions"][0]["ignoreInputPrompts"] is True
    assert "retryHint" not in work.get_data(as_text=True)
    url = path + "/questions/program/submit"
    bad = "print('额外输出')\nprint(int(input('数字：')) * 2)"
    first = change(student, "POST", url, json=attempt(0, {"program": bad}))
    assert first.json["retries"][0]["pending"] and "hint" not in first.json["retries"][0]
    run(app, "first_program")
    draft = get(student, path + "/draft")
    assert draft.json["retries"][0]["hint"] == hint
    assert_hidden(draft)
    code = "print(int(input('数字：')) * 2)"
    final = change(student, "POST", url, json=attempt(draft.json["revision"], {"program": code}))
    assert final.status_code == 202
    run(app, "judge")
    result = get(student, path + "/result")
    assert result.json["totalScoreUnits"] == 500 and result.json["answers"][0]["firstScoreUnits"] == 0
    assert b"retryHint" not in result.data and b"HIDDEN_REFERENCE" not in result.data


def test_opt_in_is_frozen_for_each_program_and_does_not_change_output_matching(app):
    item = program("print(int(input('请输入：')) + {{x}})", tests=[{"input": "3", "output": "4", "scoreUnits": 100}])
    quiet = {**item, "id": "quiet", "ignoreInputPrompts": True}
    _, student, _, path = offer(app, questions=[item, quiet])
    final = change(student, "POST", path + "/submit", json=attempt(0, {"p": {"x": "1"}, "quiet": {"x": "1"}}))
    assert final.status_code == 201
    strict, ignored = get(student, path + "/result").json["answers"]
    assert strict["scoreUnits"] == 100 and strict["verdicts"] == ["WA"]
    assert ignored["scoreUnits"] == 200 and ignored["verdicts"] == ["AC"]


def test_retry_hint_never_sent_before_the_first_miss_or_in_place_of_a_solution(app):
    q = {"id": "check", "type": "true_false", "content": "1 < 2", "maxScoreUnits": 100,
         "grading": {"answer": True, "retryHint": "看比较符号。"}, "explanation": "小于"}
    teacher, student, _, path = offer(app, questions=[q], allowRetry=True, solutionPolicy="deadline", deadlineLocal=due())
    assert "看比较符号" not in str(get(student, path).json)
    url = path + "/questions/check/submit"
    first = change(student, "POST", url, json=attempt(0, {"check": False}))
    assert first.json["retries"][0]["hint"] == "看比较符号。"
    assert_hidden(first)
    final = change(student, "POST", url, json=attempt(1, {"check": True}))
    assert final.json["scoresWithheld"]
    assert_hidden(get(student, path + "/result"))
    for bad in [{**q, "ignoreInputPrompts": True}, {**q, "grading": {"answer": True, "retryHint": " "}},
                {**q, "grading": {"answer": True, "retryHint": "a" * 501}}, {**FULL, "ignoreInputPrompts": "yes"}]:
        payload = {"schemaVersion": 2, "renderer": "native", "title": "校验", "questions": [bad]}
        assert local_import(teacher, json.dumps(payload).encode()).status_code == 422
