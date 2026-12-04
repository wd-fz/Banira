from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import select

from banira.jobs import claim, heartbeat_path, run_job
from banira.maintenance import hash_file
from banira.models import AuditLog, BackgroundJob, ClassMember, ClassRoom, db, identifier

AUTH = {"password": TEST_PASSWORD, "reason": "合成数据运维测试"}


def test_admin_reauth_roles_locks_and_backup(app):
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
        (archive,) = app.config["MANAGED_BACKUP_DIR"].glob("banira-*.zip")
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


def test_admin_migration_over_linked_legacy_users(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["db", "downgrade", "64b37c981fa2"])
    assert result.exit_code == 0, repr(result.exception) + result.output
    teacher_id = account(app, "legacy-admin-migration-teacher", "teacher")
    student_id = account(app, "legacy-admin-migration-student", "student", teacher_id)
    class_id = identifier()
    with app.app_context():
        db.session.add(ClassRoom(id=class_id, owner_id=teacher_id, name="迁移班"))
        db.session.flush()
        db.session.add(ClassMember(class_id=class_id, student_id=student_id))
        db.session.commit()
    result = runner.invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, repr(result.exception) + result.output
    account(app, "new-admin", "admin")
    with app.app_context():
        assert db.session.get(ClassMember, (class_id, student_id)) is not None
