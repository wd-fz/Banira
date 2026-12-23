from conftest import account, change, sign_in
from sqlalchemy import select
from test_flows import STUDENT, create_class, enroll, local_import, publish
from test_programs import homework, program
from test_schedule import classroom

from banira.models import GradingLog, User, db
from banira.sandbox import Result
from banira.sandbox import test_result as classify
from banira.scoring import public_feedback


def test_hidden_test_diagnostics_never_cross_student_boundary():
    for result, expected in [
        (Result("error", stderr="line 1\nSyntaxError: invalid syntax"), "CE"),
        (Result("error", stderr="ZeroDivisionError: secret"), "RE"),
        (Result("timeout"), "TLE"), (Result("output_limit"), "OLE"),
        (Result("ok", stdout="prompt" * 1024), "WA"),
    ]:
        check = classify(result, "secret", capture=True)
        assert check["verdict"] == expected
        assert check["truncated"] == (expected in {"WA", "OLE"})
        assert len(check["stdout"]) <= 1024
        assert public_feedback(None, None, None, {"tests": [check]}) == {
            "tests": {"passed": 0, "total": 1}, "verdicts": [expected],
        }


def test_equivalent_program_flagged_in_teacher_queue_and_output_is_private(app, monkeypatch):
    owner, teacher, group, other_version = classroom(app)
    account(app, "unrelated", "teacher")
    enroll(app, group, account(app, "wrong-code", "student", owner))
    pupil = sign_in(app, "schedule-student")
    definition = program(
        "n = int(input())\nprint({{test}})",
        {"test": {"accepted": ["n % 2 == 0"], "scoreUnits": 500}},
        [{"input": "73128", "output": "True", "scoreUnits": 750},
         {"input": "95171", "output": "False", "scoreUnits": 750}],
    )
    second = {"id": "b", "content": "填空", "type": "fill_blank", "maxScoreUnits": 100,
              "blanks": [{"id": "len"}], "grading": {"blanks": {"len": {"accepted": ["len", "len()"], "scoreUnits": 100}}}}
    version = local_import(teacher, homework(definition, second)).json["versionId"]
    assignment = publish(teacher, version, [group])["id"]
    path = f"{STUDENT}/{assignment}"
    answers = {"p": {"test": "0 == n % 2"}, "b": {"len": "len()"}}
    request = {"answers": answers, "baseRevision": 0, "requestId": "equivalent-test-1"}
    partial = change(pupil, "POST", path + "/questions/p/submit", json=request)
    assert partial.status_code == 200, partial.json
    assert change(pupil, "POST", path + "/questions/p/submit", json=request).json == partial.json
    assert b"73128" not in partial.data and b"stdout" not in partial.data
    review, = partial.json["confirmed"]
    assert review["scoreUnits"] is None and review["blankMatches"] == {"test": False}
    assert review["verdicts"] == ["AC", "AC"]
    # A different sandbox run on hand-in could contradict feedback already shown.
    def reject_duplicate(*args, **kwargs):
        raise AssertionError("Repeated sandbox evaluation of a locked question")

    monkeypatch.setattr("banira.scoring.run", reject_duplicate)
    receipt = change(pupil, "POST", path + "/submit", json={
        **request, "baseRevision": 1, "requestId": "equivalent-test-final",
    }).json
    assert receipt["status"] == "PENDING_REVIEW"
    table = teacher.get("/api/v1/teacher/submissions?status=PENDING_REVIEW").json["rows"]["items"]
    assert table[0]["equivalentReview"]
    url = "/teacher/submissions/" + receipt["id"]
    detail = teacher.get("/api/v1" + url).json["answers"]
    assert detail[0]["detail"]["tests"][0]["stdout"].strip() == "True"
    assert detail[1]["accepted"] == {"len": ["len", "len()"]}
    adoption = {"questionId": "p", "scoreUnits": None, "acceptEquivalent": True}
    update = {"revision": 0, "grades": [adoption]}
    draft = "/teacher/homework-drafts/from-version/" + version
    copy = draft + "?adoptedFrom=" + receipt["id"]
    assert change(teacher, "POST", copy).status_code == 404
    assert change(teacher, "PUT", url + "/grades", json={
        "revision": 0, "grades": [{**adoption, "scoreUnits": 2000}],
    }).status_code == 422
    assert change(pupil, "PUT", url + "/grades", json=update).status_code == 403
    saved = change(teacher, "PUT", url + "/grades", json=update)
    assert saved.status_code == 200, saved.json
    assert saved.json["status"] == "GRADED"
    assert change(teacher, "PUT", url + "/grades", json=update).status_code == 409
    assert change(teacher, "PUT", url + "/grades", json={**update, "revision": 1}).status_code == 422
    assert teacher.get("/api/v1" + url).json["draftVersionId"] == version
    after = teacher.get("/api/v1" + url).json["answers"][0]
    assert after["detail"]["adoptedBlanks"] == ["test"] and after["detail"]["blanks"] == {"test": True}
    assert after["detail"]["tests"] == detail[0]["detail"]["tests"]
    assert after["accepted"]["test"] == ["n % 2 == 0", "0 == n % 2"]
    assert after["scoreUnits"] == 2000
    with app.app_context():
        assert db.session.scalar(select(GradingLog)).after["scoreUnits"] == 2000
    assert change(sign_in(app, "unrelated"), "POST", copy).status_code == 404
    assert change(teacher, "POST", copy.replace(version, other_version)).status_code == 404
    assert change(pupil, "POST", copy).status_code == 403
    copied = change(teacher, "POST", copy)
    assert copied.status_code == 201, copied.json
    assert copied.json["document"]["questions"][0]["grading"]["blanks"]["test"]["accepted"] == after["accepted"]["test"]
    base = change(teacher, "POST", draft)
    assert base.json["document"]["questions"][0]["grading"]["blanks"]["test"]["accepted"] == ["n % 2 == 0"]
    response = pupil.get("/api/v1" + path + "/result")
    assert b"stdout" not in response.data and b"stderr" not in response.data
    assert response.json["answers"][1]["blankMatches"] == {"len": True}
    assert response.json["answers"][0]["blankMatches"] == {"test": True}
    assert response.json["answers"][0]["solution"] == {"test": "n % 2 == 0"}
    assert b"accepted" not in response.data and b"adoptedBlanks" not in response.data
    assert response.json["objectiveScoreUnits"] == response.json["totalScoreUnits"] == 2100
    monkeypatch.undo()
    failed = change(sign_in(app, "wrong-code"), "POST", path + "/submit", json={
        "baseRevision": 0, "requestId": "another-student", "answers": {"p": {"test": "False"}},
    }).json
    failed_url = "/teacher/submissions/" + failed["id"]
    assert change(teacher, "PUT", failed_url + "/grades", json=update).status_code == 422
    other = teacher.get("/api/v1" + failed_url).json["answers"][0]
    assert other["accepted"] == {"test": ["n % 2 == 0"]} and other["scoreUnits"] < 2000


def test_submission_identity_and_neighbors_follow_frozen_class_and_search(app):
    owner, teacher, group, version = classroom(app)
    second = create_class(teacher, "另一班")
    for name, target in (("student-a", group), ("student-b", second), ("student-c", group)):
        enroll(app, target, account(app, name, "student", owner))
    with app.app_context():
        for user in db.session.scalars(select(User).where(User.username.like("student-%"))):
            user.display_name = "同名"
        db.session.commit()
    assignment = publish(teacher, version, [group, second])["id"]
    ids = []
    for name in ("student-a", "student-b", "student-c"):
        ids.append(change(sign_in(app, name), "POST", f"{STUDENT}/{assignment}/submit", json={
            "baseRevision": 0, "answers": {}, "requestId": "finish-" + name,
        }).json["id"])
    url = "/api/v1/teacher/submissions"
    scope = f"class={group}&q=同名"
    result = teacher.get(f"{url}?assignment={assignment}&{scope}&pageSize=1").json["rows"]
    assert result["total"] == 2
    row = result["items"][0]
    assert row["username"] == "student-a" and row["classLabel"] == "预约发布班"
    assert row["studentId"] and row["assignmentId"] == assignment
    assert teacher.get(f"{url}?q=student-b").json["rows"]["total"] == 1
    assert teacher.get(f"{url}?class=unknown").status_code == 404
    detail = teacher.get(f"{url}/{ids[0]}?{scope}").json
    assert detail["nextId"] == ids[2] and detail["previousId"] is None
    assert detail["username"] == "student-a" and detail["classLabel"] == row["classLabel"]
    assert detail["answers"][0]["solution"] == "a"
    assert teacher.get(f"{url}/{ids[2]}?{scope}").json["previousId"] == ids[0]
    assert teacher.get(f"{url}/{ids[0]}?q=student-a").json["nextId"] is None
