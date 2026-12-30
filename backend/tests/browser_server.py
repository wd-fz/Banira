"""Launch two real WSGI services against a migrated, temporary SQLite database."""

import json
import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from werkzeug.serving import make_server

from banira import create_app
from banira.ai.provider import Completion
from banira.auth import hash_password
from banira.jobs import claim, run_job
from banira.models import Preference, SystemSettings, User, db
from banira.resources import create_resource_app
from banira.sandbox import available

main_port = int(os.getenv("BANIRA_TEST_APP_PORT", "4361"))
resource_port = int(os.getenv("BANIRA_TEST_RESOURCE_PORT", "4362"))


class BrowserTeachingProvider:
    def flagged(self, text):
        return False

    def complete(self, system, content, *, structured):
        if not structured:
            return Completion("先用两个不同的值检查条件。")
        return Completion(json.dumps({
            "schemaVersion": 2, "renderer": "native", "title": content["topic"], "questions": [{
                "id": "fixture-condition", "type": "true_false", "content": "条件表达式可用于分支选择。",
                "maxScoreUnits": content["scoreUnits"], "grading": {"answer": True},
            }],
        }))


with TemporaryDirectory(prefix="banira-browser-") as directory:
    settings = {
        "SECRET_KEY": secrets.token_urlsafe(48),
        "DATA_DIR": Path(directory),
        "DATABASE": Path(directory, "test.sqlite3"),
        "APP_ORIGIN": f"http://localhost:{main_port}",
        "RESOURCE_ORIGIN": f"http://127.0.0.1:{resource_port}",
        "WEBDAV_URL": None,
        "AI_STUDENT_APPROVED": True,
        "AI_MODERATION_MODEL": "browser-fixture",
    }
    app = create_app(settings)
    upgrade = app.test_cli_runner().invoke(args=["db", "upgrade"])
    if upgrade.exit_code != 0:
        raise RuntimeError(upgrade.output) from upgrade.exception
    with app.app_context():
        for username, display_name in [
            ("sample-teacher", "林老师"), ("lite-teacher", "陈老师"), ("authoring-teacher", "周老师"),
            ("theme-teacher", "配色测试教师"), ("offline-teacher", "许老师"), ("trial-teacher", "试运行教师"),
            ("live-teacher", "课堂教师"), ("mcp-new-teacher", "首次接入教师"),
        ]:
            db.session.add(
                User(
                    username=username,
                    username_key=username,
                    role="teacher",
                    display_name=display_name,
                    password_hash=hash_password("classroom-initial-2026"),
                    must_change_password=username not in {"theme-teacher", "offline-teacher", "live-teacher", "trial-teacher"},
                )
            )
        for role in ("teacher", "student"):
            db.session.add(User(
                username=f"ai-browser-{role}", username_key=f"ai-browser-{role}", role=role,
                display_name=f"AI 测试 {role}", password_hash=hash_password("classroom-initial-2026"),
                must_change_password=False,
            ))
        for engine in ("md3e", "miuix", "html"):
            username = "roster-teacher-" + engine
            owner = User(username=username, username_key=username, role="teacher", display_name="名单测试教师",
                         password_hash=hash_password("classroom-initial-2026"), must_change_password=False)
            db.session.add(owner)
            db.session.flush()
            db.session.add(Preference(user_id=owner.id, ui_engine=engine, animations=False))
            username = "idle-student-" + engine
            pupil = User(username=username, username_key=username, role="student", display_name="会话测试学生",
                         password_hash=owner.password_hash, must_change_password=False)
            db.session.add(pupil)
            db.session.flush()
            db.session.add(Preference(user_id=pupil.id, ui_engine=engine, animations=False))
            username = "warnings-teacher-" + engine
            instructor = User(username=username, username_key=username, role="teacher", display_name="预警测试教师",
                              password_hash=owner.password_hash, must_change_password=False)
            db.session.add(instructor)
            db.session.flush()
            db.session.add(Preference(user_id=instructor.id, ui_engine=engine, animations=False))
            username = "update-admin-" + engine
            user = User(username=username, username_key=username, role="admin", display_name="更新测试管理员",
                        password_hash=hash_password("classroom-initial-2026"), must_change_password=False)
            db.session.add(user)
            db.session.flush()
            db.session.add(Preference(user_id=user.id, ui_engine=engine, animations=False))
        db.session.add(SystemSettings(id=1, revision=1, values={"personalDrafts": True, "aiEnabled": True}))
        db.session.commit()
    app.extensions["banira_ai_provider"] = BrowserTeachingProvider()
    stopping = Event()

    def process_test_jobs():
        with app.app_context():
            assert available()
        handlers = app.extensions["banira_job_handlers"]
        while not stopping.wait(0.25):
            with app.app_context():
                lease = claim(("judge", "first_program", "close_attempt", "practice", "ai_request", "spreadsheet_export", "school_import"))
                if lease:
                    run_job(lease, handlers[lease.kind])

    worker = Thread(target=process_test_jobs, daemon=True)
    worker.start()
    resources = make_server("127.0.0.1", resource_port, create_resource_app(settings), threaded=True)
    Thread(target=resources.serve_forever, daemon=True).start()
    main = make_server("127.0.0.1", main_port, app, threaded=True)
    try:
        main.serve_forever()
    finally:
        stopping.set()
        worker.join()
        resources.shutdown()
