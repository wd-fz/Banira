import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from werkzeug.security import generate_password_hash

from banira import create_app
from banira.auth import normalize_username
from banira.models import User, db, identifier

ROOT = Path(__file__).resolve().parents[2]
TEST_PASSWORD = "fictional-classroom-042"


# Set to a PostgreSQL URL to run every test against PostgreSQL; its public schema is wiped before each test.
POSTGRES = os.getenv("BANIRA_TEST_DATABASE_URL")


def fresh_postgres():
    from banira.config import postgres_url

    engine = create_engine(postgres_url(POSTGRES))
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    return {"DATABASE_URL": POSTGRES}


@pytest.fixture()
def app(tmp_path):
    app = create_app(
        (fresh_postgres() if POSTGRES else {})
        | {
            "TESTING": True,
            "SECRET_KEY": "generated-only-for-banira-pytest-migration-01234",
            "DATA_DIR": tmp_path,
            "DATABASE": tmp_path / "course.sqlite3",
            "APP_ORIGIN": "http://localhost:3000",
            "RESOURCE_ORIGIN": "http://127.0.0.1:5001",
            "LOGIN_IP_ATTEMPTS": 1000,
            "WEBDAV_URL": None,
        }
    )
    result = app.test_cli_runner().invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


def account(app, username, role, owner=None, initial=False):
    with app.app_context():
        user = User(
            id=identifier(),
            username=username,
            username_key=normalize_username(username),
            display_name=username,
            password_hash=generate_password_hash(TEST_PASSWORD, method="pbkdf2:sha256:1000"),
            role=role,
            created_by=owner,
            must_change_password=initial,
        )
        db.session.add(user)
        db.session.commit()
        return user.id


def change(client, method, path, *, json=None, data=None):
    token = client.get("/api/v1/auth/csrf").json["csrfToken"]
    return client.open(
        f"/api/v1{path}", method=method, headers={"X-CSRF-Token": token}, json=json, data=data
    )


def sign_in(app, username, password=TEST_PASSWORD):
    client = app.test_client()
    response = change(client, "POST", "/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.json
    return client
