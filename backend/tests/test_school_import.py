from io import BytesIO

import pytest
from conftest import TEST_PASSWORD, account, change, sign_in
from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from test_flows import create_class, local_import, publish

from banira.api import school
from banira.jobs import claim, run_job
from banira.models import AuditLog, BackgroundJob, ClassMember, ClassRoom, SpreadsheetImport, User, db

PATH = "/teacher/imports"
STATUS = "/api/v1" + PATH + "/school"
HEADER = "年级,班级,姓名,学号\n"


def preview(client, records):
    if isinstance(records, str):
        upload = (BytesIO(records.encode("utf-8-sig")), "学校.csv")
    else:
        upload = (BytesIO(records), "学校.xlsx")
    return change(client, "POST", PATH + "/preview", data={"kind": school.KIND, "file": upload})


def submit(client, identity, partial=False):
    return change(client, "POST", f"{PATH}/{identity}/commit", json={"validRowsOnly": partial})


def work(app):
    with app.app_context():
        lease = claim((school.JOB,))
        assert lease and list(lease.payload) == ["importId"]
        assert run_job(lease, app.extensions["banira_job_handlers"][school.JOB])


def test_school_excel_class_ownership_login_password_change_and_reset(app):
    teacher_id = account(app, "roster-owner", "teacher")
    account(app, "other-owner", "teacher")
    teacher = sign_in(app, "roster-owner")
    other = sign_in(app, "other-owner")
    existing = create_class(teacher, "一班")
    foreign = create_class(other, "二班")
    template = teacher.get("/api/v1/teacher/import-templates/school-students")
    assert template.status_code == 200
    book = load_workbook(BytesIO(template.data))
    assert tuple(cell.value for cell in book.active[1]) == school.COLUMNS
    assert book.active.column_dimensions["D"].number_format == "@"
    book.active.title = "Sheet1"
    book.active.append(["高一", "一班", "合成甲", "0007"])
    book.active.append(["高一", "二班", "合成乙", 101])
    book.active.append(["高二", "一班", "合成丙", "ABC-09"])
    output = BytesIO()
    book.save(output)
    book.close()
    shown = preview(teacher, output.getvalue())
    assert shown.status_code == 201, shown.json
    assert shown.json["school"] == {
        "state": "PREVIEW", "processed": 0, "classCount": 3, "newClassCount": 2, "error": None,
    }
    identity = shown.json["id"]
    assert other.get(STATUS + "?id=" + identity).status_code == 404
    assert submit(other, identity).status_code == 404
    assert teacher.get(f"/api/v1/teacher/classes/{existing}").json["students"]["total"] == 0
    done = submit(teacher, identity)
    assert done.status_code == 200 and done.json["spreadsheet"]["committed"]
    assert submit(teacher, identity).json == done.json
    assert b"0007" not in done.data and b"123456" not in done.data
    assert other.get(f"/api/v1/teacher/classes/{foreign}").json["students"]["total"] == 0
    with app.app_context():
        rows = db.session.execute(select(User, ClassRoom).join(
            ClassMember, ClassMember.student_id == User.id
        ).join(ClassRoom, ClassMember.class_id == ClassRoom.id)).all()
        assert {(room.grade, room.name, u.username, u.display_name) for u, room in rows} == {
            ("高一", "一班", "0007", "合成甲"), ("高一", "二班", "101", "合成乙"), ("高二", "一班", "ABC-09", "合成丙"),
        }
        assert all(u.created_by == room.owner_id == teacher_id for u, room in rows)
        assert len({u.password_hash for u, _ in rows}) == 3
        assert all(u.password_hash != "123456" and not u.must_change_password for u, _ in rows)
        assert "rows" not in db.session.get(SpreadsheetImport, identity).records
        assert db.session.query(AuditLog).filter_by(target_id=identity, action="finish_school_import").count() == 1
    student = sign_in(app, "0007", "123456")
    assert student.get("/api/v1/student/assignments").status_code == 200
    assert student.get(STATUS).status_code == 403
    assert preview(student, HEADER).status_code == 403
    student_id = student.get("/api/v1/auth/me").json["id"]
    for password, status in (("123", 422), ("    ", 422), ("4321", 200)):
        result = change(student, "POST", "/me/password", json={"currentPassword": "123456", "newPassword": password})
        assert result.status_code == status, result.json
    assert change(app.test_client(), "POST", "/auth/login", json={"username": "0007", "password": "123456"}).status_code == 401
    second = sign_in(app, "0007", "4321")
    reset = f"/teacher/students/{student_id}/reset-password"
    assert change(other, "POST", reset).status_code == 404
    assert change(teacher, "POST", reset).json["credentials"] == [{"username": "0007", "temporaryPassword": "123456"}]
    for client in (student, second):
        assert client.get("/api/v1/student/assignments").status_code == 401
    after = sign_in(app, "0007", "123456")
    assert not after.get("/api/v1/auth/me").json["mustChangePassword"]
    assert after.get("/api/v1/student/assignments").status_code == 200
    assert change(teacher, "POST", f"/teacher/students/{student_id}/deactivate").status_code == 200
    assert change(teacher, "POST", reset).status_code == 404


@pytest.mark.parametrize("role", ["teacher", "admin"])
def test_business_password_minimum_and_role_boundaries(app, role):
    account(app, "roster-staff", role)
    client = sign_in(app, "roster-staff")
    for short in ("123", "    "):
        response = change(client, "POST", "/me/password", json={"currentPassword": TEST_PASSWORD, "newPassword": short})
        assert response.status_code == 422 and response.json["error"]["code"] == "INVALID_PASSWORD"
    response = change(client, "POST", "/me/password", json={"currentPassword": TEST_PASSWORD, "newPassword": "4321"})
    assert response.status_code == 200
    assert sign_in(app, "roster-staff", "4321").get("/api/v1/auth/me").json["role"] == role
    if role == "admin":
        assert client.get(STATUS).status_code == 403


def test_school_csv_conflicts_errors_and_explicit_partial_import(app):
    account(app, "teacher", "teacher")
    client = sign_in(app, "teacher")
    archived = create_class(client, "归档")
    assert change(client, "PATCH", f"/teacher/classes/{archived}", json={"archive": True}).status_code == 200
    create_class(client, "同名")
    create_class(client, "同名")
    body = HEADER + """高一,甲,示例甲,TeAcHer
高一,甲,示例乙,Ａ01
高一,乙,示例丙,a01
高一,归档,示例丁,0004
高一,同名,示例戊,0005
高一,,示例己,0006
高一,甲,示例庚,0 07
高一,甲,示例辛,0008,extra
高一,甲,示例壬,0009
"""
    shown = preview(client, body).json
    assert (shown["errorCount"], shown["validCount"]) == (8, 1)
    assert submit(client, shown["id"]).status_code == 422
    errors = client.get("/api/v1" + PATH + "/" + shown["id"] + "/errors")
    assert len(list(load_workbook(BytesIO(errors.data)).active.values)) == 9
    assert submit(client, shown["id"], True).json["spreadsheet"]["committed"]
    assert preview(client, body).json["validCount"] == 0
    assert sign_in(app, "0009", "123456").get("/api/v1/auth/me").json["displayName"] == "示例壬"
    assert sign_in(app, "teacher").get("/api/v1/teacher/classes").json["total"] == 4


def test_school_rejects_malformed_files_and_keeps_spreadsheet_limits(app):
    account(app, "roster-format", "teacher")
    client = sign_in(app, "roster-format")
    for text in (HEADER, "班级,姓名,学号,年级\nx,y,z,w", HEADER + '"broken'):
        assert preview(client, text).status_code == 422
    assert preview(client, HEADER + ("1,A,X,001\n" * (school.MAX_ROWS + 1))).status_code == 413
    book = Workbook()
    book.active.append(school.COLUMNS)
    book.active.append([1, 2, "合成学生", "=1+1"])
    output = BytesIO()
    book.save(output)
    assert preview(client, output.getvalue()).status_code == 422
    book.active["D2"] = 1234567890123456
    output = BytesIO()
    book.save(output)
    assert preview(client, output.getvalue()).json["errorCount"] == 1
    book.close()
    many = preview(client, HEADER + "".join(f"1,2,合成学生,Q{i:05d}\n" for i in range(school.MAX_ROWS)))
    assert many.json["validCount"] == school.MAX_ROWS


def test_school_worker_resumes_and_commits_once(app, monkeypatch):
    monkeypatch.setattr(school, "INLINE_LIMIT", 1)
    monkeypatch.setattr(school, "HASH_BATCH", 2)
    account(app, "roster-queue", "teacher")
    client = sign_in(app, "roster-queue")
    identity = preview(client, HEADER + "1,1,合成甲,0001\n1,1,合成乙,0002\n1,2,合成丙,0003").json["id"]
    assert submit(client, identity).status_code == 202
    other = preview(client, HEADER + "1,2,合成丁,0004").json["id"]
    assert submit(client, other).status_code == 409
    work(app)
    progress = client.get(STATUS)
    assert progress.json["spreadsheet"]["school"]["processed"] == 2
    assert b"0001" not in progress.data and b"scrypt" not in progress.data
    assert submit(client, identity).status_code == 202
    assert client.get("/api/v1/teacher/classes").json["total"] == 0
    work(app)
    result = client.get(STATUS + "?id=" + identity)
    assert result.json["spreadsheet"]["school"]["state"] == "COMPLETED"
    assert submit(client, identity).json == result.json
    assert client.get("/api/v1/teacher/classes").json["total"] == 2
    with app.app_context():
        assert db.session.query(ClassMember).count() == 3
        assert not claim((school.JOB,))
        assert "hashes" not in db.session.get(SpreadsheetImport, identity).records


@pytest.mark.parametrize("conflict", ["username", "class", "teacher"])
def test_school_worker_conflict_is_atomic(app, monkeypatch, conflict):
    monkeypatch.setattr(school, "INLINE_LIMIT", 0)
    teacher = account(app, "roster-conflict", "teacher")
    client = sign_in(app, "roster-conflict")
    group = create_class(client, "甲")
    identity = preview(client, HEADER + "高一,甲,合成甲,0001\n高一,乙,合成乙,0002").json["id"]
    assert submit(client, identity).status_code == 202
    if conflict == "username":
        account(app, "0002", "teacher")
    elif conflict == "class":
        change(client, "PATCH", f"/teacher/classes/{group}", json={"archive": True})
    else:
        with app.app_context():
            db.session.get(User, teacher).active = False
            db.session.commit()
    work(app)
    with app.app_context():
        item = db.session.get(SpreadsheetImport, identity)
        job = db.session.get(BackgroundJob, item.result_id)
        assert job.state == "FAILED" and job.attempts == 1
        assert job.last_error_code == ("SCHOOL_OWNER_CHANGED" if conflict == "teacher" else "SCHOOL_CHANGED")
        data = item.records
        assert data["state"] == "FAILED" and "hashes" not in data and "rows" not in data
        assert db.session.query(ClassMember).count() == 0
        assert db.session.query(ClassRoom).count() == 1
        assert db.session.query(User).filter_by(role="student").count() == 0


def test_preview_expiry_and_sync_conflict_do_not_create_partial_accounts(app):
    from datetime import timedelta

    from banira.api.exports import expire
    from banira.common import now

    account(app, "roster-sync", "teacher")
    client = sign_in(app, "roster-sync")
    identity = preview(client, HEADER + "1,1,合成甲,0101\n1,2,合成乙,0102").json["id"]
    account(app, "0102", "student")
    assert submit(client, identity).status_code == 409
    with app.app_context():
        assert not db.session.scalar(select(User).where(User.username == "0101"))
        assert not db.session.scalar(select(ClassRoom))
        db.session.get(SpreadsheetImport, identity).expires_at = now() - timedelta(minutes=1)
        db.session.commit()
    assert submit(client, identity).status_code == 404
    assert client.get(STATUS + "?id=" + identity).status_code == 404
    with app.app_context():
        expire()
        db.session.commit()
        assert db.session.get(SpreadsheetImport, identity) is None


def test_business_cli_password_boundary_is_independent_of_operations(app):
    for role in ("teacher", "admin"):
        command = [role, "create", f"roster-{role}", "--name", "合成教职工"]
        assert app.test_cli_runner().invoke(args=command, input="123\n123\n").exit_code != 0
        assert app.test_cli_runner().invoke(args=command, input="4567\n4567\n").exit_code == 0
        client = sign_in(app, f"roster-{role}", "4567")
        assert client.get("/api/v1/auth/me").json["mustChangePassword"]


def test_publication_and_analytics_distinguish_same_name_classes_by_grade(app):
    account(app, "roster-labels", "teacher")
    account(app, "separate-labels", "teacher")
    client = sign_in(app, "roster-labels")
    other = sign_in(app, "separate-labels")
    create_class(other, "一班")
    shown = preview(client, HEADER + "七年级,一班,合成甲,0011\n八年级,一班,合成乙,0012").json
    assert submit(client, shown["id"]).json["spreadsheet"]["committed"]
    endpoint = "/api/v1/teacher/assignments"
    options = {item["text"]: item["id"] for item in client.get(endpoint).json["classes"]}
    assert set(options) == {"七年级 · 一班", "八年级 · 一班"}
    assert other.get(endpoint).json["classes"][0]["text"] == "一班"
    analytics = client.get("/api/v1/teacher/analytics").json
    for section in ("overview", "facts"):
        assert {entry["name"] for entry in analytics[section]["classes"]} == set(options)
    version = local_import(client).json["versionId"]
    group = options["七年级 · 一班"]
    task = publish(client, version, [group])
    assert task["audienceCount"] == 1
    assert sign_in(app, "0011", "123456").get("/api/v1/student/assignments").json["assignments"]["total"] == 1
    assert sign_in(app, "0012", "123456").get("/api/v1/student/assignments").json["assignments"]["total"] == 0
    assert change(client, "PATCH", f"/teacher/classes/{group}", json={"grade": "九年级"}).status_code == 200
    assert client.get(endpoint + "/" + task["id"]).json["classLabel"] == "七年级 · 一班"
