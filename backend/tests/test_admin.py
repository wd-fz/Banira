from secrets import token_bytes
from zipfile import ZipFile

import pytest
from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import select, text
from werkzeug.security import generate_password_hash

from banira import auth
from banira.backup_crypto import MAGIC, convert
from banira.jobs import claim, heartbeat_path, run_job
from banira.maintenance import hash_file
from banira.models import AuditLog, BackgroundJob, ClassMember, ClassRoom, User, db, identifier

AUTH = {"password": TEST_PASSWORD, "reason": "合成数据运维测试"}


@pytest.mark.parametrize("encrypted", [False, True])
def test_admin_reauth_roles_locks_and_backup(app, tmp_path, encrypted):
    if encrypted:
        key = tmp_path / "backup.key"
        key.write_bytes(token_bytes(32))
        key.chmod(0o600)
        app.config["MANAGED_BACKUP_KEY_FILE"] = key
    admin_id = account(app, "web-admin", "admin")
    account(app, "web-teacher", "teacher")
    account(app, "web-student", "student")
    admin, teacher, student = (sign_in(app, name) for name in ("web-admin", "web-teacher", "web-student"))
    for client in (teacher, student):
        assert client.get("/api/v1/admin/users").status_code == 403
    assert admin.get("/api/v1/teacher/homeworks").status_code == 403
    assert admin.get("/api/v1/teacher/submissions").status_code == 403
    create = {"username": "admin-created", "displayName": "测试教师", **AUTH}
    assert change(admin, "POST", "/admin/users", json={**create, "password": "different-password"}).status_code == 403
    created = change(admin, "POST", "/admin/users", json=create)
    assert created.status_code == 201, created.json
    credentials = created.json["credentials"][0]
    first = sign_in(app, credentials["username"], credentials["temporaryPassword"])
    assert first.get("/api/v1/teacher/homeworks").status_code == 403
    user = admin.get("/api/v1/admin/users", query_string={"q": "admin-created"}).json["items"][0]
    assert change(admin, "POST", f"/admin/users/{user['id']}/revoke-sessions", json=AUTH).status_code == 200
    assert first.get("/api/v1/auth/me").json == {"viewer": None}
    assert change(admin, "POST", f"/admin/users/{admin_id}/deactivate", json=AUTH).status_code == 409
    state = admin.get("/api/v1/admin/settings").json
    result = change(admin, "PATCH", "/admin/settings", json={**state, **AUTH, "schoolName": "测试学校"})
    assert result.status_code == 200 and result.json["revision"] == 1
    assert change(admin, "PATCH", "/admin/settings", json={**state, **AUTH}).status_code == 409
    assert admin.get("/api/v1/admin/overview").json["workerLastSeen"] is None
    backup = change(admin, "POST", "/admin/backups", json=AUTH)
    assert backup.status_code == 202
    assert change(admin, "POST", "/admin/backups", json=AUTH).json["id"] == backup.json["id"]
    with app.app_context():
        assert run_job(claim(("backup",)), app.extensions["banira_job_handlers"]["backup"])
        job = db.session.get(BackgroundJob, backup.json["id"])
        assert job.state == "SUCCEEDED"
        folder = app.config["MANAGED_BACKUP_DIR"]
        if encrypted:
            (archive,) = folder.glob("banira-*.bkp")
            assert not list(folder.glob("*.zip"))
            assert archive.read_bytes().startswith(MAGIC)
            reopened = tmp_path / "verified.zip"
            convert(archive, reopened, key, decrypt=True)
            with ZipFile(reopened) as verified:
                assert "manifest.json" in verified.namelist() and verified.testzip() is None
        else:
            (archive,) = folder.glob("banira-*.zip")
        checksum = hash_file(archive)
        heartbeat = heartbeat_path()
        heartbeat.parent.mkdir(parents=True, exist_ok=True)
        heartbeat.touch()
        audit = db.session.scalar(select(AuditLog).where(AuditLog.action == "admin_update_settings"))
        assert audit.detail == {"reason": AUTH["reason"], "fields": ["schoolName"]}
    assert TEST_PASSWORD not in admin.get("/api/v1/admin/audit").get_data(as_text=True)
    metadata = admin.get("/api/v1/admin/backups").json["items"][0]
    assert metadata["cleanupAfter"] and metadata["sha256"] == checksum
    overview = admin.get("/api/v1/admin/overview").json
    assert overview["workerOnline"] and overview["workerLastSeen"]
    assert overview["lastBackupAt"] == metadata["updatedAt"]


def test_reauthentication_has_its_own_limit(app):
    account(app, "rate-limited-admin", "admin")
    administrator = sign_in(app, "rate-limited-admin")
    app.config["REAUTH_ATTEMPTS"] = 2
    wrong = {**AUTH, "password": "incorrect-synthetic-password"}
    for _ in range(2):
        assert change(administrator, "POST", "/admin/backups", json=wrong).status_code == 403
    blocked = change(administrator, "POST", "/admin/backups", json=AUTH)
    assert blocked.status_code == 429 and blocked.json["error"]["code"] == "REAUTH_RATE_LIMIT"
    assert sign_in(app, "rate-limited-admin").get("/api/v1/admin/backups").json["total"] == 0


@pytest.mark.parametrize("invalidate", ["password", "session"])
def test_reauthentication_rechecks_credentials_before_the_write(app, monkeypatch, invalidate):
    user_id = account(app, "reauth-race-admin", "admin")
    administrator = sign_in(app, "reauth-race-admin")
    check = auth.check_password_hash

    def changed_during_password_check(hashed, password):
        assert not db.session().in_transaction()
        with app.app_context():
            auth.begin_write()
            user = db.session.get(User, user_id)
            if invalidate == "password":
                user.password_hash = generate_password_hash("new-synthetic-password", method="pbkdf2:sha256:1000")
            else:
                auth.revoke_sessions(user)
            db.session.commit()
        return check(hashed, password)

    monkeypatch.setattr(auth, "check_password_hash", changed_during_password_check)
    rejected = change(administrator, "POST", "/admin/backups", json=AUTH)
    assert rejected.status_code == 403 and rejected.json["error"]["code"] == "REAUTH_REQUIRED"
    with app.app_context():
        assert db.session.scalar(select(BackgroundJob)) is None


def test_admin_migration_over_linked_legacy_users(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["db", "downgrade", "64b37c981fa2"])
    assert result.exit_code == 0, repr(result.exception) + result.output
    teacher_id = account(app, "legacy-admin-migration-teacher", "teacher")
    student_id = account(app, "legacy-admin-migration-student", "student", teacher_id)
    class_id = identifier()
    with app.app_context():
        # Populate the historical schema without fields introduced by newer ORM models.
        db.session.execute(
            text("INSERT INTO classes (id, owner_id, name) VALUES (:id, :owner, :name)"),
            {"id": class_id, "owner": teacher_id, "name": "迁移班"},
        )
        db.session.add(ClassMember(class_id=class_id, student_id=student_id))
        db.session.commit()
    result = runner.invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, repr(result.exception) + result.output
    account(app, "new-admin", "admin")
    with app.app_context():
        assert db.session.get(ClassMember, (class_id, student_id)) is not None
        assert db.session.get(ClassRoom, class_id).deleted_at is None
