import json
import time
from datetime import timedelta
from io import BytesIO
from secrets import token_hex

from werkzeug.test import EnvironBuilder

from banira import create_app
from banira.common import now
from banira.models import AuditLog, ClassRoom, OperationsBusinessAudit, User, db
from banira.ops_capabilities import business_capabilities
from banira.ops_wire import HEADER, body_digest, seal
from tests.conftest import ROOT, TEST_PASSWORD, account

APP = "https://banira.school.test"
RESOURCE = "https://files.school.test"


def configured(tmp_path):
    key = tmp_path / "key"
    key.write_text(token_hex(32))
    identity = token_hex(16)
    gate = tmp_path / "gate"
    gate.write_text(identity + "\nenabled\n")
    application = create_app({
        "TESTING": True, "SECRET_KEY": token_hex(32), "DATA_DIR": tmp_path,
        "DATABASE": tmp_path / "business.sqlite3", "APP_ORIGIN": APP, "RESOURCE_ORIGIN": RESOURCE,
        "OPS_BUSINESS_KEY": key, "OPS_BUSINESS_GATE": gate,
    })
    db_upgrade = application.test_cli_runner().invoke(args=["db", "upgrade"])
    assert db_upgrade.exit_code == 0, db_upgrade.output
    return application, key, gate, identity


def incoming(method, path, identity, actor, teacher, endpoint, body=b"", **changes):
    return {
        "schemaVersion": 1, "audience": identity, "actor": actor, "profile": "operations",
        "role": "owner", "nonce": token_hex(16), "teacher": teacher, "workspace": endpoint,
        "expires": int(time.time()) + 20, "fresh": True, "method": method, "path": path,
        "bodyDigest": body_digest(body), "contentType": "application/json" if body else "",
        "reason": "School authorized fixture", **changes,
    }


def delegated(client, key, envelope, body=b""):
    return client.open(
        envelope["path"], method=envelope["method"], base_url=APP, data=body,
        headers={HEADER: seal(envelope, bytes.fromhex(key.read_text())), "Content-Type": envelope["contentType"]},
    )


def test_distinct_operations_actor_and_teacher_scope(tmp_path):
    app, key, gate, audience = configured(tmp_path)
    teacher = account(app, "teacher-one", "teacher")
    second_teacher = account(app, "teacher-two", "teacher")
    operator = token_hex(16)
    student = account(app, "student", "student")
    client = app.test_client(use_cookies=False)
    data = json.dumps({"name": "运维代管班", "grade": "高一"}).encode()
    envelope = incoming("POST", "/api/v1/teacher/classes", audience, operator, teacher, "teacher", data)
    created = delegated(client, key, envelope, data)
    assert created.status_code == 201, created.json
    identity = created.json["id"]
    assert delegated(client, key, envelope, data).status_code == 403
    assert delegated(client, key, incoming("GET", f"/api/v1/teacher/classes/{identity}", audience, operator, second_teacher, "teacher")).status_code == 404
    assert delegated(client, key, incoming("GET", f"/api/v1/teacher/classes/{identity}", audience, operator, teacher, "teacher")).status_code == 200
    assert delegated(client, key, incoming("GET", "/api/v1/teacher/classes", audience, operator, student, "teacher")).status_code == 403
    assert delegated(client, key, incoming("GET", "/api/v1/teacher/classes", audience, operator, teacher, "teacher", role="viewer")).status_code == 403
    with app.app_context():
        assert db.session.get(ClassRoom, identity).owner_id == teacher
        accepted = db.session.get(OperationsBusinessAudit, envelope["nonce"])
        assert accepted.actor_id == operator and accepted.teacher_id == teacher and accepted.status == 201
        write = next(change for change in accepted.changes if change["entity"] == "classes")
        assert write["operation"] == "create" and write["id"] == [identity]
        assert write["fields"]["name"] == {"before": None, "after": "present"}
        events = db.session.query(AuditLog).filter_by(target_id=identity).all()
        assert events[0].actor_id is None and events[0].detail["operations"]["actorId"] == operator
        assert db.session.get(User, operator) is None
    gate.write_text(audience + "\ndisabled\n")
    assert delegated(client, key, incoming("GET", "/api/v1/teacher/classes", audience, operator, teacher, "teacher")).status_code == 403
    normal = app.test_client()
    csrf = normal.get("/api/v1/auth/csrf", base_url=APP).json["csrfToken"]
    logged_in = normal.post("/api/v1/auth/login", base_url=APP,
                            headers={"Origin": APP, "X-CSRF-Token": csrf},
                            json={"username": "teacher-one", "password": TEST_PASSWORD})
    assert logged_in.status_code == 200
    assert normal.get("/api/v1/teacher/classes", base_url=APP).status_code == 200


def test_every_registered_capability_is_routed_with_original_validations(tmp_path):
    app, key, _, audience = configured(tmp_path)
    teacher = account(app, "class-teacher", "teacher")
    operator = token_hex(16)
    client = app.test_client(use_cookies=False)
    import re

    for row in business_capabilities():
        path = re.sub(r"<[^>]+>", "a" * 32, row.path)
        # Preserve method and enforce the route's real domain validators.
        body = b"{}" if row.method not in {"GET", "DELETE"} else b""
        permit = incoming(row.method, path, audience, operator, teacher if row.role == "teacher" else None, row.role, body)
        response = delegated(client, key, permit, body)
        assert response.status_code not in {401, 403, 405, 500}, (row, response.status_code, response.json)
        with app.app_context():
            decision = db.session.get(OperationsBusinessAudit, permit["nonce"])
            assert decision.actor_id == operator and decision.capability == row.endpoint


def test_owner_imports_and_publishes_for_a_teacher_and_administers_accounts(tmp_path):
    app, key, _, audience = configured(tmp_path)
    teacher = account(app, "operations-workflow-teacher", "teacher")
    operator = token_hex(16)
    client = app.test_client(use_cookies=False)

    def submit(path, data, scope="teacher"):
        payload = json.dumps(data).encode()
        return delegated(client, key, incoming(
            "POST", "/api/v1" + path, audience, operator, teacher if scope == "teacher" else None, scope, payload,
        ), payload)

    school = submit("/admin/users", {
        "username": "teacher-created-by-operations", "displayName": "Ops test teacher", "reason": "Staff onboarding",
    }, "admin")
    assert school.status_code == 201, school.json
    classroom = submit("/teacher/classes", {"name": "Ops workflow class"})
    assert classroom.status_code == 201, classroom.json
    class_id = classroom.json["id"]
    added = submit(f"/teacher/classes/{class_id}/students", {
        "username": "operations-workflow-student", "displayName": "Ops test student",
    })
    assert added.status_code == 201, added.json
    with app.app_context():
        student = db.session.query(User).filter_by(username_key="operations-workflow-student").one()
        assert student.created_by == teacher
        student_id = student.id
    reset = submit(f"/teacher/students/{student_id}/reset-password", {})
    assert reset.status_code == 200, reset.json
    builder = EnvironBuilder(method="POST", data={
        "file": (BytesIO((ROOT / "examples/native-hwf.json").read_bytes()), "homework.json"),
    })
    try:
        upload = builder.get_environ()
        raw = upload["wsgi.input"].read()
        permit = incoming("POST", "/api/v1/teacher/homeworks/import", audience, operator, teacher, "teacher", raw,
                          contentType=upload["CONTENT_TYPE"])
        homework = delegated(client, key, permit, raw)
    finally:
        builder.close()
    assert homework.status_code == 201, homework.json
    payload = {
        "versionId": homework.json["versionId"], "classIds": [class_id],
        "deadlineLocal": (now() + timedelta(days=3)).replace(tzinfo=None).isoformat(timespec="minutes"),
    }
    review = submit("/teacher/assignments/preview", payload)
    assert review.status_code == 200 and review.json["audienceCount"] == 1
    published = submit("/teacher/assignments", {**payload, "expectedAudienceCount": 1})
    assert published.status_code == 201, published.json
    with app.app_context():
        events = db.session.query(OperationsBusinessAudit).filter_by(actor_id=operator).all()
        assert len(events) == 7
        assert any(item.teacher_id is None and item.status == 201 for item in events)
        assert sum(item.teacher_id == teacher and item.status == 201 for item in events) == 4


def test_owner_school_import_records_real_identity_through_worker(tmp_path, monkeypatch):
    from banira.api import school
    from banira.jobs import claim, run_job
    app, key, _, audience = configured(tmp_path)
    teacher = account(app, "ops-school-teacher", "teacher")
    operator = token_hex(16)
    client = app.test_client(use_cookies=False)
    monkeypatch.setattr(school, "INLINE_LIMIT", 0)
    builder = EnvironBuilder(method="POST", data={
        "file": (BytesIO("年级,班级,姓名,学号\n高一,测试班,合成甲,00056".encode()), "roster.csv"),
        "kind": school.KIND,
    })
    try:
        upload = builder.get_environ()
        raw = upload["wsgi.input"].read()
        permit = incoming("POST", "/api/v1/teacher/imports/preview", audience, operator, teacher, "teacher", raw,
                          contentType=upload["CONTENT_TYPE"])
        shown = delegated(client, key, permit, raw)
    finally:
        builder.close()
    assert shown.status_code == 201, shown.json
    identity = shown.json["id"]
    path = f"/api/v1/teacher/imports/{identity}/commit"
    stale = incoming("POST", path, audience, operator, teacher, "teacher", b"{}", fresh=False)
    assert delegated(client, key, stale, b"{}").status_code == 403
    commit = incoming("POST", path, audience, operator, teacher, "teacher", b"{}")
    assert delegated(client, key, commit, b"{}").status_code == 202
    with app.app_context():
        assert run_job(claim((school.JOB,)), school.handler)
        assert db.session.query(User).filter_by(username_key="00056").one().created_by == teacher
        assert db.session.query(ClassRoom).one().owner_id == teacher
        assert db.session.get(OperationsBusinessAudit, commit["nonce"]).status == 202
        events = db.session.query(AuditLog).filter_by(target_id=identity).all()
        assert {event.action for event in events} == {"request_school_import", "finish_school_import"}
        for event in events:
            assert event.actor_id is None
            assert event.detail["operations"] == {
                "actorId": operator, "teacherId": teacher, "reason": commit["reason"], "requestId": commit["nonce"],
            }
            assert "00056" not in json.dumps(event.detail)


def test_owner_uses_teacher_scope_and_fresh_auth_for_roster_changes(tmp_path):
    app, key, _, audience = configured(tmp_path)
    owner = account(app, "roster-owner", "teacher")
    other = account(app, "other-owner", "teacher")
    operator = token_hex(16)
    client = app.test_client(use_cookies=False)

    def send(method, path, payload=None, *, teacher=owner, fresh=True):
        data = json.dumps(payload).encode() if payload else b""
        permit = incoming(method, "/api/v1/teacher/" + path, audience, operator, teacher, "teacher", data, fresh=fresh)
        return delegated(client, key, permit, data)

    source, target = [
        send("POST", "classes", {"name": name, "grade": "七年级"}).json["id"] for name in ("甲", "乙")
    ]
    room = f"classes/{source}"
    added = send("POST", room + "/students", {"username": "original", "displayName": "学生甲"})
    assert added.status_code == 201
    pupil = send("GET", room).json["students"]["items"][0]["id"]
    assert send("GET", "analytics/warnings", fresh=False).json["cohorts"][0]["students"] == 1
    assert not send("GET", "analytics/warnings", teacher=other).json["cohorts"]
    changes = [
        ("POST", room + "/students/transfer", {"studentIds": [pupil], "targetClassId": target}),
        ("DELETE", room, None),
        ("POST", room + "/recover", None),
    ]
    for method, path, data in changes:
        assert send(method, path, data, fresh=False).status_code == 403
        assert send(method, path, data, teacher=other).status_code == 404
        assert send(method, path, data).status_code == 200
    assert send("GET", f"classes/{target}").json["students"]["items"][0]["id"] == pupil
    with app.app_context():
        events = db.session.query(AuditLog).filter(AuditLog.action.in_(
            ("delete_class", "recover_class", "transfer_students")
        )).all()
        assert len(events) == 3
        for event in events:
            assert event.actor_id is None and event.detail["operations"]["actorId"] == operator
            assert event.detail["operations"]["teacherId"] == owner
