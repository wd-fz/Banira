import json
import sqlite3
from io import BytesIO
from secrets import token_bytes, token_hex
from zipfile import ZipFile

import pytest
from cryptography.fernet import Fernet
from werkzeug.datastructures import MultiDict

from banira import sandbox
from banira.backup_crypto import CHUNK, MAGIC, convert
from banira.common import ApiError
from banira.maintenance import unpack
from banira.resources import create_resource_app
from banira.spreadsheets import verify_archive
from banira_ops import SCHEMA, factor_cipher
from tests.conftest import TEST_PASSWORD, account, change, sign_in


def test_ambiguous_fields_and_budget(app):
    account(app, "school", "teacher")
    client = sign_in(app, "school")
    assert client.get("/api/v1/teacher/classes?page=1&page=2").status_code == 400
    token = client.get("/api/v1/auth/csrf").json["csrfToken"]
    for raw in ('{"displayName":"A","displayName":"B"}', '{"value":NaN}', '{"value":1e999}'):
        reply = client.patch("/api/v1/me", data=raw, content_type="application/json",
                             headers={"X-CSRF-Token": token})
        assert reply.status_code == 400
    duplicate = MultiDict([("file", (BytesIO(b"x"), "a")), ("file", (BytesIO(b"y"), "b"))])
    assert change(client, "POST", "/me/avatar", data=duplicate).status_code == 400
    app.config["MAX_JSON_BYTES"] = 10
    assert change(client, "PATCH", "/me", json={"displayName": "Too long"}).status_code == 413
    assert client.get("/api/v1/auth/me").json["displayName"] == "school"


def test_reauthentication_and_independent_ip_limits(app):
    account(app, "pupil", "student")
    client = sign_in(app, "pupil")
    app.config["REAUTH_ATTEMPTS"] = 1
    wrong = {"currentPassword": "fictional-wrong", "newPassword": "another-fictional-password"}
    assert change(client, "POST", "/me/password", json=wrong).status_code == 422
    assert change(client, "POST", "/me/password", json=wrong).status_code == 429
    app.config["LOGIN_ACCOUNT_ATTEMPTS"] = 2
    for address, status in (("192.0.2.1", 401), ("192.0.2.2", 401), ("192.0.2.3", 429)):
        guest = app.test_client()
        csrf = guest.get("/api/v1/auth/csrf").json["csrfToken"]
        response = guest.post("/api/v1/auth/login", headers={"X-CSRF-Token": csrf},
                              environ_overrides={"REMOTE_ADDR": address},
                              json={"username": "PUPIL", "password": "fictional-wrong"})
        assert response.status_code == status
    assert client.get("/api/v1/admin/backups").status_code == 403
    assert client.get("/api/v1/teacher/classes").status_code == 403


def test_runner_uses_declared_parent_and_restricts_storage(tmp_path):
    (tmp_path / "python-runner.html").write_text("<html><head></head></html>")
    resource = create_resource_app({
        "APP_ORIGIN": "https://app.school.test:8443", "RESOURCE_ORIGIN": "https://files.school.test",
        "RESOURCE_KEY": token_hex(32), "UI_DIR": tmp_path, "OPS_MANAGEMENT_ORIGIN": "https://ops.school.test",
    })
    headers = resource.test_client().get("/python-runner.html", base_url="https://files.school.test")
    direct = resource.test_client().get(
        "/python-runner.html", base_url="https://files.school.test", headers={"Sec-Fetch-Dest": "document"},
    )
    assert direct.status_code == 404
    assert b'content="https://app.school.test:8443 https://ops.school.test"' in headers.data
    assert headers.cache_control.no_store
    assert headers.headers["Strict-Transport-Security"] == "max-age=31536000"
    assert "frame-ancestors https://app.school.test:8443 https://ops.school.test" in headers.headers["Content-Security-Policy"]


def test_runtime_verifies_bytes_ignores_disk_cache_and_bounds_limits(tmp_path, monkeypatch):
    import wasmtime

    runtime = tmp_path / "unused.wasm"
    runtime.write_bytes(b"not a runtime")
    runtime.with_name(runtime.name + "." + sandbox.RUNTIME_SHA256[:12] + ".cwasm").write_bytes(b"unused")
    monkeypatch.setattr(wasmtime.Module, "deserialize_file", lambda *_: pytest.fail("read disk cache"))
    assert sandbox.execute(runtime, "", "", 1, 64, 256).status == "unavailable"
    assert sandbox.execute(runtime, "", "", 1, -1, 256).status == "unavailable"


def test_child_has_fresh_wasi_and_no_service_environment(app, monkeypatch):
    monkeypatch.setenv("BANIRA_PRIVACY_FIXTURE", token_hex(20))
    with app.app_context():
        one = sandbox.run("import os; print(os.environ.get('BANIRA_PRIVACY_FIXTURE')); import builtins; builtins.marker = 1")
        two = sandbox.run("import builtins; print(hasattr(builtins, 'marker'))")
        assert (one.stdout.strip(), two.stdout.strip()) == ("None", "False")


def test_external_key_migration_is_atomic_and_restart_safe(tmp_path):
    db = sqlite3.connect(tmp_path / "identity")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    old = Fernet.generate_key()
    value = token_bytes(20)
    with db:
        db.execute("INSERT INTO keyring VALUES ('factor', ?)", (old.decode(),))
        db.execute("INSERT INTO factor VALUES ('a','b','totp','',?,1)", (Fernet(old).encrypt(value).decode(),))
    key = tmp_path / "factor.key"
    key.write_text(token_hex(32))
    factor_cipher(db, key)
    assert not db.execute("SELECT 1 FROM keyring WHERE name='factor'").fetchone()
    encrypted = db.execute("SELECT secret FROM factor").fetchone()[0]
    assert factor_cipher(db, key).decrypt(encrypted) == value
    key.write_text(token_hex(32))
    with pytest.raises(RuntimeError):
        factor_cipher(db, key)
    assert db.execute("SELECT secret FROM factor").fetchone()[0] == encrypted
    db.close()


def test_authenticated_exports_are_not_published_on_failure(tmp_path):
    key = tmp_path / "key"
    key.write_bytes(token_bytes(32))
    key.chmod(0o600)
    archive = tmp_path / "zip"
    archive.write_bytes(token_bytes(CHUNK + 19))
    sealed = tmp_path / "sealed"
    copy = tmp_path / "copy"
    convert(archive, sealed, key)
    content = sealed.read_bytes()
    assert content.startswith(MAGIC) and archive.read_bytes()[:256] not in content
    for invalid in (content[:-1], content + b"x", content[:80] + bytes([content[80] ^ 1]) + content[81:]):
        sealed.write_bytes(invalid)
        with pytest.raises(ValueError):
            convert(sealed, copy, key, decrypt=True)
        assert not copy.exists()
    sealed.write_bytes(content)
    convert(sealed, copy, key, decrypt=True)
    assert copy.read_bytes() == archive.read_bytes()
    with pytest.raises(FileExistsError):
        convert(sealed, copy, key, decrypt=True)
    key.write_bytes(token_bytes(32))
    with pytest.raises(ValueError):
        convert(sealed, tmp_path / "wrong", key, decrypt=True)
    key.chmod(0o644)
    with pytest.raises(ValueError):
        convert(archive, tmp_path / "b", key)


def test_real_encrypted_cli_backup_restore(app, tmp_path):
    key = tmp_path / "test.key"
    key.write_bytes(token_bytes(32))
    key.chmod(0o600)
    archive = tmp_path / "school.bkp"
    account(app, "restore-teacher", "teacher")
    runner = app.test_cli_runner()
    result = runner.invoke(args=["backup", "--key-file", str(key), str(archive)])
    assert result.exit_code == 0, result.output
    assert archive.read_bytes().startswith(MAGIC)
    result = runner.invoke(args=["restore", "--yes", "--key-file", str(key), str(archive)])
    assert result.exit_code == 0, result.output
    assert sign_in(app, "restore-teacher", TEST_PASSWORD).get("/api/v1/auth/me").json["role"] == "teacher"


def test_backup_manifest_and_workbook_members(tmp_path):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("db.sqlite3", b"data")
        archive.writestr("manifest.json", json.dumps({
            "format": 1, "files": [{"path": "db.sqlite3", "size": 4, "sha256": ""}],
        }))
    with pytest.raises(ValueError):
        unpack(data, tmp_path)
    assert not (tmp_path / "db.sqlite3").exists()
    book = BytesIO()
    with ZipFile(book, "w") as archive:
        archive.writestr("xl/a.xml", "")
        archive.writestr("XL/A.xml", "")
    with pytest.raises(ApiError):
        verify_archive(book.getvalue())


def test_external_database_configuration_fails_before_creating_files(tmp_path, monkeypatch):
    from banira.config import config

    secret = token_hex(24)
    url = f"external://sample:{secret}@localhost/db"
    root = tmp_path / "unused"
    settings = {"DATA_DIR": root, "DATABASE": root / "db.sqlite3", "SECRET_KEY": token_hex(32)}
    for key in ("DATABASE", "SQLALCHEMY_DATABASE_URI", "DATABASE_URL"):
        with pytest.raises(RuntimeError, match="Only SQLite") as error:
            config({**settings, key: url})
        assert secret not in str(error.value)
    monkeypatch.setenv("BANIRA_DATABASE", url)
    with pytest.raises(RuntimeError, match="Only SQLite"):
        config({"DATA_DIR": root, "SECRET_KEY": token_hex(32)})
    monkeypatch.setenv("BANIRA_UNSUPPORTED_DATABASE", "1")
    with pytest.raises(RuntimeError, match="Only SQLite"):
        config(settings)
    monkeypatch.delenv("BANIRA_UNSUPPORTED_DATABASE")
    monkeypatch.setenv("BANIRA_DATABASE_URL", url)
    with pytest.raises(RuntimeError, match="Only SQLite") as error:
        config(settings)
    assert secret not in str(error.value)
    assert not root.exists()


def test_unhandled_error_log_redacts_student_path_and_exception(app, caplog):
    marker = token_hex(24)
    with app.test_request_context(f"/school/{marker}?signed={marker}"):
        app.log_exception((ValueError, ValueError(marker), None))
    assert "exception=ValueError" in caplog.text
    assert marker not in caplog.text


def test_login_budget_counts_failures_and_preserves_failed_attempts(app):
    account(app, "regular", "teacher")
    app.config.update(LOGIN_ATTEMPTS=2, LOGIN_ACCOUNT_ATTEMPTS=2, LOGIN_IP_ATTEMPTS=2)
    guest = app.test_client()

    def attempt(password):
        return change(guest, "POST", "/auth/login", json={"username": "regular", "password": password}).status_code

    assert attempt("not-the-password") == 401
    for _ in range(10):
        assert attempt(TEST_PASSWORD) == 200
    assert attempt("not-the-password") == 401
    assert attempt(TEST_PASSWORD) == 429


def test_https_cookie_and_configured_limits(app, tmp_path, monkeypatch):
    from banira.config import config

    monkeypatch.setenv("BANIRA_LOGIN_ATTEMPTS", "7")
    settings = config({
        "APP_ORIGIN": "https://school.test", "RESOURCE_ORIGIN": "https://files.test",
        "DATA_DIR": tmp_path, "DATABASE": tmp_path / "test.db", "SECRET_KEY": token_hex(32),
    })
    assert settings["LOGIN_ATTEMPTS"] == 7
    assert settings["SESSION_COOKIE_NAME"] == "__Host-banira_session"
    assert app.config["SESSION_COOKIE_NAME"] == "banira_session"
    app.config.update({name: value for name, value in settings.items() if name.startswith("SESSION_COOKIE_")})
    app.config.update(APP_ORIGIN=settings["APP_ORIGIN"], TRUSTED_HOSTS=settings["TRUSTED_HOSTS"])
    client = app.test_client()
    client.set_cookie("banira_session", "old", domain="school.test")
    result = client.get("/api/v1/auth/csrf", base_url="https://school.test")
    cookies = result.headers.getlist("Set-Cookie")
    cookie = next(value for value in cookies if value.startswith("__Host-banira_session="))
    assert all(flag in cookie for flag in ("Path=/", "HttpOnly", "Secure", "SameSite=Lax"))
    assert "Domain=" not in cookie
    assert any(value.startswith("banira_session=") and "Max-Age=0" in value for value in cookies)


def test_reject_non_sqlite_backup_preserves_existing_database(app, tmp_path):
    from hashlib import sha256

    account(app, "backup-owner", "teacher")
    data = b"not a SQLite backup"
    archive = tmp_path / "external.zip"
    name = "db.dump"
    with ZipFile(archive, "w") as source:
        source.writestr(name, data)
        source.writestr("manifest.json", json.dumps({
            "format": 1, "files": [{"path": name, "size": len(data), "sha256": sha256(data).hexdigest()}],
        }))
    database = app.config["DATABASE"]
    previous = database.read_bytes()
    result = app.test_cli_runner().invoke(args=["restore", "--yes", str(archive)])
    assert result.exit_code != 0
    assert database.read_bytes() == previous
    assert sign_in(app, "backup-owner", TEST_PASSWORD).get("/api/v1/auth/me").json["role"] == "teacher"
