from datetime import timedelta

from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import select

from banira import auth
from banira.models import AuthSession, db


def test_student_activity_has_an_idle_deadline_and_a_hard_limit(app, monkeypatch):
    clock = auth.now()
    monkeypatch.setattr(auth, "now", lambda: clock)
    account(app, "pupil", "student")
    browser = sign_in(app, "pupil")
    assert browser.get_cookie("banira_session").expires is None
    status = browser.get("/api/v1/auth/me").json["studentSession"]
    assert status["remainingMs"] == 300_000
    body = {"key": status["key"]}
    clock += timedelta(minutes=4)
    # Polling, reading account information and background draft writes never keep an abandoned device signed in.
    assert browser.get("/api/v1/student/assignments").status_code == 200
    assert browser.get("/api/v1/auth/me").json["studentSession"]["remainingMs"] == 60_000
    assert browser.post("/api/v1/auth/activity", json=body).status_code == 403
    assert change(browser, "POST", "/auth/activity", json={"key": "0" * 64}).status_code == 401
    assert change(browser, "POST", "/auth/activity", json=body).json["remainingMs"] == 300_000
    clock += timedelta(seconds=299)
    assert browser.get("/api/v1/auth/me").json["studentSession"]["remainingMs"] == 1000
    clock += timedelta(seconds=1)
    assert browser.get("/api/v1/auth/me").json == {"viewer": None}
    assert browser.get("/api/v1/student/assignments").status_code == 401
    assert change(browser, "POST", "/auth/activity", json=body).status_code == 401

    app.config["SESSION_HOURS"] = 1
    fresh = change(browser, "POST", "/auth/login", json={"username": "pupil", "password": TEST_PASSWORD})
    new = {"key": fresh.json["studentSession"]["key"]}
    assert change(browser, "POST", "/auth/activity", json=body).status_code == 401
    for _ in range(14):
        clock += timedelta(minutes=4)
        updated = change(browser, "POST", "/auth/activity", json=new)
        assert updated.status_code == 200
    assert updated.json["remainingMs"] == 240_000
    clock += timedelta(minutes=4)
    assert change(browser, "POST", "/auth/activity", json=new).status_code == 401


def test_teacher_cookie_survives_reopening_but_expires_and_can_be_revoked(app, monkeypatch):
    clock = auth.now()
    monkeypatch.setattr(auth, "now", lambda: clock)
    account(app, "educator", "teacher")
    browser = sign_in(app, "educator")
    cookie = browser.get_cookie("banira_session")
    assert cookie.expires and cookie.http_only and cookie.same_site == "Lax"
    assert abs((cookie.expires.replace(tzinfo=None) - clock).total_seconds() - 30 * 86400) < 10
    reopened = app.test_client()
    reopened.set_cookie(cookie.key, cookie.value)
    clock += timedelta(days=29)
    current = reopened.get("/api/v1/auth/me")
    assert current.json["role"] == "teacher" and current.json["studentSession"] is None
    assert not current.headers.getlist("Set-Cookie")
    assert change(reopened, "POST", "/auth/activity", json={"key": "a" * 64}).status_code == 403
    clock += timedelta(days=1)
    assert reopened.get("/api/v1/auth/me").json == {"viewer": None}

    browser = sign_in(app, "educator")
    cookie = browser.get_cookie("banira_session")
    reopened.set_cookie(cookie.key, cookie.value)
    assert change(browser, "POST", "/auth/logout").status_code == 200
    assert reopened.get("/api/v1/auth/me").json == {"viewer": None}


def test_admin_and_temporary_teacher_sessions_remain_short_lived(app):
    for user, role in [("operator", "admin"), ("temporary", "teacher")]:
        uid = account(app, user, role, initial=role == "teacher")
        client = sign_in(app, user)
        assert client.get_cookie("banira_session").expires is None
        with app.app_context():
            row = db.session.scalar(select(AuthSession).where(AuthSession.user_id == uid))
            assert row.expires_at - row.created_at == timedelta(hours=12)


def test_upgrade_only_shortens_long_active_student_sessions_and_rollback_caps_teachers(app):
    runner = app.test_cli_runner()

    def migrate(*args):
        result = runner.invoke(args=["db", *args])
        assert result.exit_code == 0, result.output

    migrate("downgrade", "91f09d5ea8dc")
    student = account(app, "legacy-pupil", "student")
    teacher = account(app, "legacy-educator", "teacher")
    start = auth.now()
    long = start + timedelta(hours=12)
    short = start + timedelta(minutes=2)
    old = start - timedelta(minutes=10)
    with app.app_context():
        for token, user, end in [
            ("long", student, long), ("short", student, short), ("expired", student, old),
            ("revoked", student, long), ("faculty", teacher, long),
        ]:
            db.session.add(AuthSession(id=token, user_id=user, version=1, created_at=start, expires_at=end,
                                       revoked_at=start if token == "revoked" else None))
        db.session.commit()
    migrate("upgrade")
    with app.app_context():
        times = {row.id: row.expires_at for row in db.session.scalars(select(AuthSession))}
        assert start + timedelta(minutes=5) <= times.pop("long") <= auth.now() + timedelta(minutes=5)
        assert times == {"short": short, "expired": old, "revoked": long, "faculty": long}
        db.session.get(AuthSession, "faculty").expires_at = start + timedelta(days=30)
        db.session.commit()

    migrate("downgrade", "91f09d5ea8dc")
    with app.app_context():
        assert db.session.get(AuthSession, "faculty").expires_at == long.replace(microsecond=0)
        assert db.session.get(AuthSession, "short").expires_at == short
    migrate("upgrade")
