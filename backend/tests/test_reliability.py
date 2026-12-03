from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from statistics import quantiles
from threading import Barrier, Thread
from time import perf_counter

import pytest
from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import event, func, select, text
from test_flows import NATIVE, STUDENT, create_class, enroll, local_import, publish
from werkzeug.security import generate_password_hash

from banira.common import now
from banira.models import Assignment, ClassMember, Draft, Submission, User, db, identifier


def test_deadline_and_login_throttle(app):
    teacher_id = account(app, "deadline-teacher", "teacher")
    student_id = account(app, "deadline-student", "student", teacher_id)
    teacher = sign_in(app, "deadline-teacher")
    student = sign_in(app, "deadline-student")
    classroom = create_class(teacher, "截止测试班")
    enroll(app, classroom, student_id)
    version = local_import(teacher).json["versionId"]
    release = publish(teacher, version, [classroom])["id"]
    with app.app_context():
        db.session.get(Assignment, release).deadline_at = now()
        db.session.commit()
    assert student.get(f"/api/v1{STUDENT}/{release}").json["assignment"]["status"] == "EXPIRED"
    assert (
        change(student, "PUT", f"{STUDENT}/{release}/draft", json={"answers": {}, "baseRevision": 0}).json[
            "error"
        ]["code"]
        == "DEADLINE_PASSED"
    )
    assert (
        change(
            teacher, "PATCH", f"/teacher/assignments/{release}", json={"deadlineLocal": "2099-12-01T00:00"}
        ).status_code
        == 200
    )
    assert student.get(f"/api/v1{STUDENT}/{release}").json["assignment"]["status"] == "NOT_STARTED"
    guest = app.test_client()
    for _ in range(app.config["LOGIN_ATTEMPTS"]):
        response = change(
            guest, "POST", "/auth/login", json={"username": "unknown-fixture", "password": "wrong-password"}
        )
        assert response.status_code == 401
    assert (
        change(
            guest, "POST", "/auth/login", json={"username": "unknown-fixture", "password": "wrong-password"}
        ).status_code
        == 429
    )


def test_webdav_optional_and_import(app):
    teacher_id = account(app, "storage-teacher", "teacher")
    assert teacher_id
    teacher = sign_in(app, "storage-teacher")
    assert teacher.get("/api/v1/teacher/storage/providers").json == {"items": []}

    class Dav(BaseHTTPRequestHandler):
        def do_PROPFIND(self):
            assert self.path == "/dav/allowed/"
            assert self.headers["Depth"] == "1"
            response = b'<D:multistatus xmlns:D="DAV:"><D:response><D:href>/dav/allowed/</D:href></D:response><D:response><D:href>/dav/allowed/practice.json</D:href></D:response></D:multistatus>'
            self.send_response(207)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def do_HEAD(self):
            assert self.path == "/dav/allowed/practice.json"
            self.send_response(200)
            self.send_header("Content-Length", str(len(NATIVE)))
            self.end_headers()

        def do_GET(self):
            self.do_HEAD()
            self.wfile.write(NATIVE)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Dav) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        port = server.server_address[1]
        app.config.update(
            WEBDAV_URL=f"http://127.0.0.1:{port}/dav/",
            WEBDAV_ROOT="allowed",
            WEBDAV_IPS="127.0.0.1",
            WEBDAV_HOSTS="127.0.0.1",
        )
        try:
            listing = teacher.get("/api/v1/teacher/storage/webdav/files")
            assert listing.json["files"] == [
                {"id": "practice.json", "name": "practice.json", "directory": False}
            ]
            imported = change(
                teacher, "POST", "/teacher/storage/webdav/import", json={"fileId": "practice.json"}
            )
            assert imported.status_code == 201, imported.json
            app.config["WEBDAV_IPS"] = ""
            assert (
                teacher.get("/api/v1/teacher/storage/webdav/files").json["error"]["code"]
                == "STORAGE_UNAVAILABLE"
            )
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.parametrize("size", [60, 120])
def test_concurrent_save_submit(app, size):
    teacher_id = account(app, "capacity-teacher", "teacher")
    teacher = sign_in(app, "capacity-teacher")
    class_id = create_class(teacher, "并发测试班")
    usernames = [f"fixture-{index}" for index in range(size)]
    hashed = generate_password_hash(TEST_PASSWORD, method="pbkdf2:sha256:1000")
    with app.app_context():
        users = [
            User(
                id=identifier(),
                username=name,
                username_key=name,
                password_hash=hashed,
                display_name=name,
                role="student",
                created_by=teacher_id,
                must_change_password=False,
            )
            for name in usernames
        ]
        db.session.add_all(users)
        db.session.flush()
        db.session.add_all(ClassMember(class_id=class_id, student_id=user.id) for user in users)
        db.session.commit()
        kind = db.engine.dialect.name
        if kind == "sqlite":
            assert db.session.scalar(text("PRAGMA journal_mode")) == "wal"
            assert db.session.scalar(text("PRAGMA foreign_keys")) == 1

    imported = local_import(teacher).json
    assignment = publish(teacher, imported["versionId"], [class_id])["id"]
    clients = [sign_in(app, name) for name in usernames]
    synchronized = Barrier(size)
    waits = []
    with app.app_context():
        engine = db.engine

    # The statement that waits for the single writer's lock on each database.
    def locking(statement):
        return statement == "BEGIN IMMEDIATE" or statement.startswith("SELECT pg_advisory_xact_lock")

    @event.listens_for(engine, "before_cursor_execute")
    def begin(_connection, _cursor, statement, _parameters, context, _many):
        if locking(statement):
            context.banira_lock_start = perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def acquired(_connection, _cursor, statement, _parameters, context, _many):
        if locking(statement):
            waits.append((perf_counter() - context.banira_lock_start) * 1000)

    answers = {"output": "a", "strings": False}

    def send(item):
        index, client = item
        start = perf_counter()
        saved = change(
            client, "PUT", f"{STUDENT}/{assignment}/draft", json={"baseRevision": 0, "answers": answers}
        )
        save_ms = (perf_counter() - start) * 1000
        assert saved.status_code == 200, saved.json
        synchronized.wait(30)
        body = {
            "baseRevision": saved.json["revision"],
            "answers": answers,
            "requestId": f"parallel-fixture-{index:03d}",
        }
        start = perf_counter()
        submitted = change(client, "POST", f"{STUDENT}/{assignment}/submit", json=body)
        submit_ms = (perf_counter() - start) * 1000
        assert submitted.status_code == 201, submitted.json
        if index % 8 == 0:
            duplicate = change(client, "POST", f"{STUDENT}/{assignment}/submit", json=body)
            assert duplicate.json["id"] == submitted.json["id"]
        return submitted.json["id"], save_ms, submit_ms

    with ThreadPoolExecutor(max_workers=size) as pool:
        results = list(pool.map(send, enumerate(clients)))
    assert len({result[0] for result in results}) == size
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Submission)) == size
        assert db.session.scalar(select(func.count()).select_from(Draft)) == 0
    save = quantiles([item[1] for item in results], n=100)[94]
    submit = quantiles([item[2] for item in results], n=100)[94]
    lock = quantiles(waits, n=100)[94]
    try:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except ImportError:
        peak = "unavailable"
    print(
        f"{kind} {size}: success={len(results)}/{size} save_p95_ms={save:.1f} submit_p95_ms={submit:.1f} "
        f"begin_wait_p95_ms={lock:.1f} busy=0 process_peak_rss={peak}"
    )


def test_same_student_concurrent_submission_and_rollback(app, monkeypatch):
    from banira.api import student as exam

    teacher_id = account(app, "once-teacher", "teacher")
    student_id = account(app, "once-student", "student", teacher_id)
    teacher = sign_in(app, "once-teacher")
    classroom = create_class(teacher, "唯一答卷班")
    enroll(app, classroom, student_id)
    version = local_import(teacher).json["versionId"]
    release = publish(teacher, version, [classroom])["id"]
    payload = {"baseRevision": 0, "answers": {"output": "a"}, "requestId": "same-student-request-001"}
    path = f"{STUDENT}/{release}/submit"
    first, second = sign_in(app, "once-student"), sign_in(app, "once-student")
    mark = exam.grade_answer

    def fail(*_):
        raise RuntimeError("Simulated scoring failure")

    with monkeypatch.context() as patch:
        patch.setattr(exam, "grade_answer", fail)
        with pytest.raises(RuntimeError, match="Simulated scoring failure"):
            change(first, "POST", path, json=payload)
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Submission)) == 0
    assert exam.grade_answer is mark

    barrier = Barrier(2)

    def send(client):
        barrier.wait(5)
        return change(client, "POST", path, json=payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(send, [first, second]))
    assert {response.status_code for response in responses} == {200, 201}
    assert responses[0].json == responses[1].json
    assert (
        change(first, "POST", path, json={**payload, "answers": {"output": "b"}}).json["error"]["code"]
        == "SUBMISSION_REQUEST_CHANGED"
    )
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Submission)) == 1


def test_https_mutations_with_origin_and_no_referrer(app):
    app.config.update(APP_ORIGIN="https://localhost:3000", SESSION_COOKIE_SECURE=True)
    account(app, "https-teacher", "teacher")
    client = app.test_client()
    base = app.config["APP_ORIGIN"]
    token = client.get("/api/v1/auth/csrf", base_url=base).json["csrfToken"]
    attempt = client.post(
        "/api/v1/auth/login",
        base_url=base,
        json={"username": "https-teacher", "password": TEST_PASSWORD},
        headers={"X-CSRF-Token": token, "Origin": "https://elsewhere.test"},
    )
    assert attempt.status_code == 403 and attempt.json["error"]["code"] == "BAD_ORIGIN"
    login = client.post(
        "/api/v1/auth/login",
        base_url=base,
        json={"username": "https-teacher", "password": TEST_PASSWORD},
        headers={"X-CSRF-Token": token, "Origin": base},
    )
    assert login.status_code == 200
    assert all(flag in login.headers["Set-Cookie"] for flag in ("HttpOnly", "Secure", "SameSite=Lax"))
