import json
import time
from secrets import token_hex

from banira import create_app
from banira.models import AuditLog, ClassRoom, OperationsBusinessAudit, User, db
from banira.ops_capabilities import business_capabilities
from banira.ops_wire import HEADER, body_digest, seal
from tests.conftest import TEST_PASSWORD, account

APP = "https://banira.school.test"
RESOURCE = "https://files.school.test"


def configured(tmp_path, postgres):
    key = tmp_path / "key"
    key.write_text(token_hex(32))
    identity = token_hex(16)
    gate = tmp_path / "gate"
    gate.write_text(identity + "\nenabled\n")
    application = create_app({
        **postgres, "TESTING": True, "SECRET_KEY": token_hex(32), "DATA_DIR": tmp_path,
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
    from tests.conftest import POSTGRES, fresh_postgres

    app, key, gate, audience = configured(tmp_path, fresh_postgres() if POSTGRES else {})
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
    from tests.conftest import POSTGRES, fresh_postgres

    app, key, _, audience = configured(tmp_path, fresh_postgres() if POSTGRES else {})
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
