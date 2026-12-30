import json
from datetime import timedelta

from conftest import account, change, sign_in
from sqlalchemy import select
from test_ai import DOCUMENT, QUESTION
from test_flows import STUDENT, create_class, enroll, local_import, publish
from test_live import classroom as live_classroom

from banira.common import iso, now
from banira.models import Assignment, AssignmentStudentClass, AuditLog, ClassMember, Submission, User, db

WARNINGS = "/api/v1/teacher/analytics/warnings"
CLASSES = "/teacher/classes"


def setup_class(app, size):
    owner = account(app, "teacher", "teacher")
    teacher = sign_in(app, "teacher")
    rooms = [create_class(teacher, name) for name in ("一班", "二班")]
    pupils = [account(app, f"pupil-{n:02}", "student", owner) for n in range(size)]
    for n, pupil in enumerate(pupils):
        enroll(app, rooms[n % 2], pupil)
    return teacher, rooms, pupils


def version(teacher, units=100):
    doc = {**DOCUMENT, "questions": [{**QUESTION, "maxScoreUnits": units}]}
    return local_import(teacher, json.dumps(doc).encode()).json["versionId"]


def submit(student, task, answer):
    result = change(student, "POST", f"{STUDENT}/{task}/submit", json={
        "baseRevision": 0, "requestId": f"work-{task}",
        "answers": {"ai-logic": answer} if answer is not None else {},
    })
    assert result.status_code == 201, result.json


def report(teacher, **params):
    response = teacher.get(WARNINGS, query_string=params)
    assert response.status_code == 200, response.json
    return response.json


def test_grade_warnings_rank_before_class_filter_and_deduplicate(app):
    teacher, rooms, pupils = setup_class(app, 11)
    enroll(app, rooms[1], pupils[0])
    tasks = [publish(teacher, version(teacher, units), rooms)["id"] for units in (100, 500, 200)]
    for n in range(10):
        student = sign_in(app, f"pupil-{n:02}")
        for i, task in enumerate(tasks[:min(3, n + 1)]):
            submit(student, task, n > 1 or i > 0)
    # An unassigned new pupil is in the cohort but neither denominator.
    enroll(app, rooms[1], account(app, "new", "student"))
    result = report(teacher)
    assert result["cohorts"] == [{"grade": "高一", "students": 12, "averageCount": 10, "completionCount": 11}]
    assert result["counts"] == {"average": 1, "completion": 3, "both": 1, "total": 3}
    rows = {r["id"]: r for r in result["rows"]["items"]}
    zero, half, absent = (rows[pupils[n]] for n in (0, 1, 10))
    assert set(zero["classIds"]) == set(rooms)
    assert (zero["assigned"], zero["submitted"], zero["average"], zero["completion"]) == (3, 1, 0, 33.3)
    assert (zero["averageRank"], zero["completionRank"]) == (1, 2)
    # Different possible scores are normalized per task and a missing task never contributes zero.
    assert (half["graded"], half["average"], half["completion"]) == (2, 50, 66.7)
    assert not half["lowAverage"] and half["lowCompletion"]
    assert absent["average"] is None and absent["averageRank"] is None and absent["completion"] == 0
    assert not absent["lowAverage"] and absent["lowCompletion"]
    filtered = report(teacher, **{"class": rooms[1]})
    assert filtered["cohorts"] == result["cohorts"]
    assert filtered["rows"]["items"] == [zero, half]
    assert report(teacher, kind="both")["rows"]["items"] == [zero]
    assert report(teacher, kind="average")["rows"]["items"] == [zero]
    assert report(teacher, kind="completion", page=2, pageSize=1)["rows"]["items"] == [absent]
    assert report(teacher, to="2000-01-01")["rows"]["total"] == 0
    assert teacher.get(WARNINGS + "?from=2025-01-02&to=2025-01-01").status_code == 422
    assert teacher.get(WARNINGS + "?kind=unknown").status_code == 422


def test_warnings_pending_blank_ties_and_no_spread(app):
    teacher, rooms, pupils = setup_class(app, 5)
    first, second = [publish(teacher, version(teacher), rooms)["id"] for _ in range(2)]
    for i in range(5):
        student = sign_in(app, f"pupil-{i:02}")
        submit(student, first, i > 1)
        submit(student, second, None if i == 0 else True)
    with app.app_context():
        pending = db.session.scalar(select(Submission).where(
            Submission.assignment_id == second, Submission.student_id == pupils[1]))
        pending.status, pending.total_units = "PENDING_REVIEW", None
        db.session.commit()
    result = report(teacher)
    assert result["counts"] == {"average": 2, "completion": 0, "both": 0, "total": 2}
    for row in result["rows"]["items"]:
        assert row["id"] in pupils[:2] and row["averageRank"] == 1
        assert row["average"] == 0 and row["graded"] == 1
        assert row["submitted"] == 2 and row["completion"] == 100
    with app.app_context():
        db.session.get(Assignment, first).withdrawn_at = now()
        db.session.commit()
    result = report(teacher)
    assert result["cohorts"][0]["averageCount"] == 3 and result["counts"]["total"] == 0
    assert change(teacher, "DELETE", f"/teacher/assignments/{second}").status_code == 200
    assert report(teacher)["cohorts"][0]["completionCount"] == 0


def test_warning_grade_scope_accounts_permissions_and_transfer(app):
    teacher, rooms, pupils = setup_class(app, 4)
    task = publish(teacher, version(teacher), rooms)["id"]
    for i in (0, 1, 2):
        submit(sign_in(app, f"pupil-{i:02}"), task, i != 0)
    assert change(teacher, "POST", f"{CLASSES}/{rooms[0]}/students/transfer", json={
        "targetClassId": rooms[1], "studentIds": [pupils[0]],
    }).status_code == 200
    assert report(teacher, **{"class": rooms[0]})["rows"]["total"] == 0
    result = report(teacher, **{"class": rooms[1]})
    assert {p["id"] for p in result["rows"]["items"]} == {pupils[0], pupils[3]}
    assert change(teacher, "DELETE", f"{CLASSES}/{rooms[0]}").status_code == 200
    # A transfer within the grade keeps historical work even if the former class is later deleted.
    assert report(teacher, kind="average")["rows"]["items"][0]["id"] == pupils[0]
    assert teacher.get(WARNINGS + "?class=" + rooms[0]).status_code == 404
    assert change(teacher, "POST", f"/teacher/students/{pupils[3]}/deactivate").status_code == 200
    assert report(teacher)["counts"]["completion"] == 0
    other = create_class(teacher, "高二一班")
    assert change(teacher, "PATCH", f"{CLASSES}/{other}", json={"grade": "高二"}).status_code == 200
    enroll(app, other, pupils[0])
    assert report(teacher, **{"class": other})["cohorts"] == [
        {"grade": "高二", "students": 1, "averageCount": 0, "completionCount": 0},
    ]
    assert change(teacher, "PATCH", f"{CLASSES}/{other}", json={"grade": ""}).status_code == 200
    assert not report(teacher, **{"class": other})["cohorts"]
    account(app, "other", "teacher")
    stranger = sign_in(app, "other")
    assert not report(stranger)["classes"]
    assert stranger.get(WARNINGS + "?class=" + rooms[1]).status_code == 404
    assert sign_in(app, "pupil-00").get(WARNINGS).status_code == 403


def test_atomic_transfer_ownership_existing_enrolment_search_and_history(app):
    teacher, (source, target), pupils = setup_class(app, 3)
    other = create_class(teacher, "选修班")
    enroll(app, other, pupils[0])
    enroll(app, target, pupils[2])
    student = sign_in(app, "pupil-00")
    old_task = publish(teacher, version(teacher), [source])["id"]
    submit(student, old_task, True)
    base = f"{CLASSES}/{source}"
    path = f"{base}/students/transfer"
    move = {"targetClassId": target, "studentIds": [pupils[0], pupils[2]]}
    account(app, "other", "teacher")
    stranger = sign_in(app, "other")
    foreign = create_class(stranger, "外班")
    detail = teacher.get("/api/v1" + base + "?q=PUPIL-02").json
    assert detail["students"]["total"] == 1 and detail["students"]["items"][0]["id"] == pupils[2]
    assert set(row["id"] for row in detail["transferTargets"]) == {other, target}
    assert change(stranger, "POST", path, json=move).status_code == 404
    assert change(student, "POST", path, json=move).status_code == 403
    for diff, code in [
        ({"targetClassId": source}, 422), ({"targetClassId": foreign}, 404),
        ({"studentIds": []}, 422), ({"studentIds": [pupils[0]] * 2}, 422),
        ({"studentIds": pupils}, 409), ({"studentIds": [pupils[0], "missing"]}, 409),
    ]:
        assert change(teacher, "POST", path, json={**move, **diff}).status_code == code
    assert teacher.get("/api/v1" + base).json["students"]["total"] == 2
    assert change(teacher, "POST", path, json=move).status_code == 200
    assert change(teacher, "POST", path, json=move).status_code == 409
    assert teacher.get("/api/v1" + base).json["students"]["total"] == 0
    assert teacher.get(f"/api/v1{CLASSES}/{target}").json["students"]["total"] == 3
    new = publish(teacher, version(teacher), [target])
    assert new["audienceCount"] == 3
    with app.app_context():
        assert db.session.get(ClassMember, (other, pupils[0]))
        assert db.session.get(AssignmentStudentClass, (old_task, pupils[0], source))
        assert not db.session.get(AssignmentStudentClass, (old_task, pupils[0], target))
        assert db.session.get(AssignmentStudentClass, (new["id"], pupils[0], target))
        audit = db.session.scalars(select(AuditLog).where(AuditLog.action == "transfer_students")).one()
        assert audit.target_id == source and audit.detail == move
    assert student.get(f"/api/v1{STUDENT}/{old_task}/result").json["totalScoreUnits"] == 100


def test_deleted_classes_are_recoverable_and_cannot_receive_new_work(app):
    teacher, (source, target), pupils = setup_class(app, 2)
    student = sign_in(app, "pupil-00")
    v = version(teacher)
    task = publish(teacher, v, [source])["id"]
    base = f"{CLASSES}/{source}"
    account(app, "other", "teacher")
    stranger = sign_in(app, "other")
    assert change(stranger, "DELETE", base).status_code == 404
    assert change(student, "DELETE", base).status_code == 403
    assert change(teacher, "DELETE", base).status_code == 200
    assert change(teacher, "DELETE", base).status_code == 404
    assert change(stranger, "POST", base + "/recover").status_code == 404
    assert teacher.get("/api/v1" + base).status_code == 404
    assert teacher.get("/api/v1" + base + "/students").status_code == 404
    assert change(teacher, "POST", base + "/restore").status_code == 404
    assert teacher.get("/api/v1" + CLASSES).json["total"] == 1
    removed = teacher.get("/api/v1" + CLASSES + "?deleted=1").json["items"]
    assert len(removed) == 1 and removed[0]["id"] == source and removed[0]["deletedAt"]
    assert not teacher.get(f"/api/v1{CLASSES}/{target}").json["transferTargets"]
    move = {"targetClassId": source, "studentIds": [pupils[1]]}
    assert change(teacher, "POST", f"{CLASSES}/{target}/students/transfer", json=move).status_code == 404
    preview = change(teacher, "POST", "/teacher/assignments/preview", json={"versionId": v, "classIds": [source]})
    assert preview.status_code in (404, 422)
    submit(student, task, True)
    analytics = teacher.get("/api/v1/teacher/analytics").json
    facts = analytics["facts"]
    old = next(room for room in facts["classes"] if room["id"] == source)
    assert old["deleted"] and not old["archived"] and old["name"].endswith("（已删除）")
    assert facts["recipients"] and facts["submissions"]
    assert all(facts["classes"][index]["id"] != source for index, _ in facts["members"])
    assert not any(room["id"] == source for room in analytics["overview"]["classes"])
    # The other room has no historic recipients. Once deleted it disappears from filters.
    assert change(teacher, "DELETE", f"{CLASSES}/{target}").status_code == 200
    assert [room["id"] for room in teacher.get("/api/v1/teacher/analytics").json["classes"]] == [source]
    assert change(teacher, "POST", f"{CLASSES}/{target}/recover").status_code == 200
    with app.app_context():
        assert db.session.get(User, pupils[0]).active
        assert db.session.get(AssignmentStudentClass, (task, pupils[0], source))
    assert change(teacher, "POST", base + "/recover").status_code == 200
    assert teacher.get("/api/v1" + base).json["students"]["total"] == 1
    assert change(teacher, "PATCH", base, json={"archive": True}).status_code == 200
    assert change(teacher, "POST", f"{CLASSES}/{target}/students/transfer", json=move).status_code == 404
    assert change(teacher, "DELETE", base).status_code == 200
    assert change(teacher, "POST", base + "/recover").status_code == 200
    assert teacher.get("/api/v1" + base).json["classInfo"]["archivedAt"]


def test_delete_blocks_active_plans_and_live_rooms(app):
    teacher, _, _, room, _ = live_classroom(app)
    base = f"{CLASSES}/{room}"
    assert change(teacher, "DELETE", base).json["error"]["code"] == "CLASS_LIVE"
    release = now() + timedelta(hours=1)
    created = change(teacher, "POST", "/teacher/scheduled-publications", json={
        "versionId": version(teacher), "classIds": [room], "releaseAt": iso(release),
        "deadlineAt": iso(release + timedelta(hours=1)),
    })
    assert created.status_code == 201
    assert change(teacher, "DELETE", base).json["error"]["code"] == "CLASS_SCHEDULED"
    assert teacher.get("/api/v1" + base).status_code == 200


def test_rollback_cannot_silently_reactivate_deleted_classes(app):
    teacher, (source, _), _pupils = setup_class(app, 1)
    path = f"{CLASSES}/{source}"
    assert change(teacher, "DELETE", path).status_code == 200
    runner = app.test_cli_runner()
    result = runner.invoke(args=["db", "downgrade", "b54c3e218ad7"])
    assert result.exit_code != 0
    assert teacher.get("/api/v1" + path).status_code == 404
    assert change(teacher, "POST", path + "/recover").status_code == 200
    assert runner.invoke(args=["db", "downgrade", "b54c3e218ad7"]).exit_code == 0
    assert runner.invoke(args=["db", "upgrade"]).exit_code == 0
    assert teacher.get("/api/v1" + path).json["students"]["total"] == 1
