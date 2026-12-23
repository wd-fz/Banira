from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import select
from test_admin import AUTH
from test_flows import STUDENT, publish
from test_publication_policy import attempt
from test_schedule import classroom

from banira.common import audit
from banira.models import AuditLog, User, db


def test_undo_preserves_enrollment_submission_grades_and_invalidates_old_sessions(app):
    owner, teacher, group, version = classroom(app)
    account(app, "neighbor", "teacher")
    other = sign_in(app, "neighbor")
    student = sign_in(app, "schedule-student")
    student_id = student.get("/api/v1/auth/me").json["id"]
    class_uri = f"/teacher/classes/{group}"
    user_uri = f"/teacher/students/{student_id}"
    assignment = publish(teacher, version, [group])
    path = f"{STUDENT}/{assignment['id']}"
    result = change(student, "POST", path + "/submit", json=attempt(0, {"output": "a"}))
    assert result.status_code == 201, result.json
    before = student.get(f"/api/v1{path}/result").json
    assert before["answers"][0]["scoreUnits"] == 1000
    assert change(teacher, "POST", user_uri + "/deactivate").status_code == 200
    assert change(teacher, "PATCH", class_uri, json={"archive": True}).status_code == 200
    assert change(student, "POST", class_uri + "/restore").status_code == 401
    assert change(other, "POST", class_uri + "/restore").status_code == 404
    assert change(other, "POST", user_uri + "/reactivate").status_code == 404
    assert change(teacher, "POST", class_uri + "/restore").status_code == 200
    assert change(teacher, "POST", class_uri + "/restore").status_code == 409
    listing = teacher.get("/api/v1" + class_uri).json
    assert listing["classInfo"]["archivedAt"] is None and listing["classInfo"]["memberCount"] == 1
    assert listing["students"]["items"][0]["canReactivate"]
    assert change(teacher, "POST", user_uri + "/reactivate").status_code == 200
    assert change(teacher, "POST", user_uri + "/reactivate").status_code == 409
    assert student.get(f"/api/v1{path}/result").status_code == 401
    again = sign_in(app, "schedule-student", TEST_PASSWORD)
    assert again.get(f"/api/v1{path}/result").json == before
    assert change(again, "POST", user_uri + "/reactivate").status_code == 403
    with app.app_context():
        logs = db.session.scalars(select(AuditLog).where(AuditLog.action.in_(["restore_class", "reactivate_student"])))
        assert {(item.actor_id, item.action, item.target_id) for item in logs} == {
            (owner, "restore_class", group), (owner, "reactivate_student", student_id),
        }


def test_administrator_lock_cannot_be_claimed_by_teacher(app):
    owner, teacher, group, _ = classroom(app)
    admin_id = account(app, "recovery-admin", "admin")
    admin = sign_in(app, "recovery-admin")
    roster = f"/api/v1/teacher/classes/{group}/students"
    student_id = teacher.get(roster).json["items"][0]["id"]
    teacher_uri = f"/teacher/students/{student_id}/"
    admin_uri = f"/admin/users/{student_id}/"
    assert change(teacher, "POST", teacher_uri + "deactivate").status_code == 200
    assert change(admin, "POST", admin_uri + "deactivate", json=AUTH).status_code == 200
    assert not teacher.get(roster).json["items"][0]["canReactivate"]
    assert change(teacher, "POST", teacher_uri + "deactivate").status_code == 409
    assert change(teacher, "POST", teacher_uri + "reactivate").status_code == 403
    assert change(teacher, "POST", admin_uri + "reactivate", json=AUTH).status_code == 403
    wrong = {**AUTH, "password": "incorrect-password"}
    assert change(admin, "POST", admin_uri + "reactivate", json=wrong).status_code == 403
    assert not teacher.get(roster).json["items"][0]["active"]
    assert change(admin, "POST", f"/admin/users/{owner}/reactivate", json=AUTH).status_code == 404
    assert change(admin, "POST", admin_uri + "reactivate", json=AUTH).status_code == 200
    assert teacher.get(roster).json["items"][0]["active"]
    with app.app_context():
        record = db.session.scalar(select(AuditLog).filter_by(action="admin_reactivate"))
        assert (record.actor_id, record.target_id, record.detail["reason"]) == (admin_id, student_id, AUTH["reason"])


def test_legacy_backfill_requires_teacher_evidence_and_no_admin_lock(app):
    owner = account(app, "migration-owner", "teacher")
    teacher = sign_in(app, "migration-owner")
    students = [account(app, f"history-{i}", "student", owner) for i in range(4)]
    with app.app_context():
        for student_id in students:
            db.session.get(User, student_id).active = False
        audit("deactivate_student", "user", students[0], actor=owner)
        audit("admin_deactivate", "user", students[1], actor=owner)
        audit("deactivate_student", "user", students[1], actor=owner)
        audit("deactivate_student", "user", students[2], detail={"operations": {"teacherId": owner}})
        db.session.commit()
    runner = app.test_cli_runner()
    for cmd in (["db", "downgrade", "ab85239fd121"], ["db", "upgrade"]):
        result = runner.invoke(args=cmd)
        assert result.exit_code == 0, result.output
    for student_id, status in zip(students, [200, 403, 200, 403], strict=True):
        assert change(teacher, "POST", f"/teacher/students/{student_id}/reactivate").status_code == status
