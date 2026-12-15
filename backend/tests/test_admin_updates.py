from datetime import UTC, datetime, timedelta

from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import func, select

from banira import update_bridge
from banira.api import admin_updates
from banira.models import AuditLog, UpdateOutbox, db
from banira_update_protocol import STATUS_BYTES, read_file, timestamp, write_file

ROUTE = "/admin/updates"
IDENTITY = "a" * 32
REQUEST = "b" * 32
DIGEST = "sha256:" + "c" * 64


def provision(tmp_path, monkeypatch):
    (tmp_path / "release-version").write_text("v0.3.0\n")
    monkeypatch.setattr(admin_updates, "ROOT", tmp_path)
    requests, status = tmp_path / "requests", tmp_path / "status"
    requests.mkdir()
    status.mkdir()
    monkeypatch.setenv("BANIRA_UPDATE_INSTANCE", IDENTITY)
    monkeypatch.setenv("BANIRA_UPDATE_REQUESTS", str(requests))
    monkeypatch.setenv("BANIRA_UPDATE_STATUS", str(status))
    monkeypatch.setenv("BANIRA_DEPLOYMENT_MODE", "image")
    monkeypatch.setenv("BANIRA_RESOLVED_DIGEST", DIGEST)
    write_file(status, "heartbeat.json", {"schemaVersion": 1, "instanceId": IDENTITY, "at": timestamp()},
               replace=True, limit=STATUS_BYTES)
    write_file(status, "status.json", {"schemaVersion": 1, "instanceId": IDENTITY, "canRequest": True,
                                     "phase": "IDLE", "lastCheck": {"checkedAt": timestamp(), "candidate": {
        "version": "v0.3.1", "digest": DIGEST, "schemaRevision": "fe51b93d2c40", "notes": "<script>demo</script>",
        "ignoredSecret": "never provided to the web",
    }}}, replace=True, limit=STATUS_BYTES)
    return requests, status


def test_update_routes_fail_closed_with_roles_csrf_and_password(app, tmp_path, monkeypatch):
    account(app, "host-admin", "admin")
    account(app, "school-teacher", "teacher")
    client = sign_in(app, "host-admin")
    assert client.get("/api/v1" + ROUTE + "/status").json["agent"] == "disabled"
    assert change(client, "POST", ROUTE + "/check", json={"requestId": REQUEST}).status_code == 409
    requests, status = provision(tmp_path, monkeypatch)
    teacher = sign_in(app, "school-teacher")
    assert teacher.get("/api/v1" + ROUTE + "/status").status_code == 403
    assert app.test_client().get("/api/v1" + ROUTE + "/status").status_code == 401
    assert client.post("/api/v1" + ROUTE + "/check", json={"requestId": REQUEST}).status_code == 403
    assert "ignoredSecret" not in client.get("/api/v1" + ROUTE + "/status").json["candidate"]
    (status / "heartbeat.json").unlink()
    assert client.get("/api/v1" + ROUTE + "/status").json["agent"] == "offline"
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(UpdateOutbox)) == 0
    assert list(requests.iterdir()) == []


def test_update_commit_retries_and_cancel_revision(app, tmp_path, monkeypatch):
    account(app, "host-admin", "admin")
    client = sign_in(app, "host-admin")
    requests, status = provision(tmp_path, monkeypatch)
    local_start = datetime.now(UTC).astimezone(app.config["ZONE"]) + timedelta(minutes=10)
    submission = {"requestId": REQUEST, "targetVersion": "v0.3.1", "expectedCurrentVersion": "v0.3.0",
                  "expectedCurrentDigest": DIGEST, "maintenanceLocal": local_start.strftime("%Y-%m-%dT%H:%M"),
                  "reason": "校内维护", "password": TEST_PASSWORD}
    assert change(client, "POST", ROUTE + "/requests", json={**submission, "password": "wrong"}).status_code == 403
    assert change(client, "POST", ROUTE + "/requests", json={**submission, "targetVersion": "v8.0.0"}).status_code == 422
    assert change(client, "POST", ROUTE + "/requests", json={**submission, "expectedCurrentDigest": None}).status_code == 409
    for _ in range(2):
        assert change(client, "POST", ROUTE + "/requests", json=submission).status_code == 202
    assert change(client, "POST", ROUTE + "/check", json={"requestId": REQUEST}).status_code == 409
    assert list(requests.iterdir()) == []
    item_path = requests / (REQUEST + ".update.json")
    with app.app_context():
        count = select(func.count()).select_from(AuditLog).where(AuditLog.action == "admin_update_update")
        assert db.session.scalar(count) == 1
        update_bridge.relay()
        payload = read_file(item_path, STATUS_BYTES)
        assert payload["targetVersion"] == "v0.3.1" and payload["expectedCurrentDigest"] == DIGEST
        assert payload["notBefore"] == timestamp(local_start.replace(second=0, microsecond=0))
        assert "password" not in payload
        item_path.unlink()
        update_bridge.relay()
        assert item_path.is_file()
    state = {"requestId": REQUEST, "revision": 2, "state": "APPROVED", "targetVersion": "v0.3.1",
             "notBefore": payload["notBefore"], "expiresAt": payload["expiresAt"], "updatedAt": timestamp()}
    write_file(status, REQUEST + ".json", state, replace=True, limit=STATUS_BYTES)
    cancel = {"reason": "改期", "password": TEST_PASSWORD, "expectedRevision": 1}
    path = ROUTE + "/requests/" + REQUEST
    assert change(client, "POST", path + "/cancel", json=cancel).status_code == 409
    assert change(client, "POST", path + "/cancel", json={**cancel, "expectedRevision": 2}).status_code == 202
    with app.app_context():
        update_bridge.relay()
        assert read_file(requests / (REQUEST + ".cancel.json"), STATUS_BYTES)["expectedRevision"] == 2
        write_file(status, REQUEST + ".json", {**state, "state": "EXECUTING", "revision": 3},
                   replace=True, limit=STATUS_BYTES)
        update_bridge.relay()
    assert client.get("/api/v1" + path).json["cancelErrorCode"] == "CANCEL_CONFLICT"
    assert client.get("/api/v1" + ROUTE + "/requests").json["items"][0]["state"] == "EXECUTING"


def test_check_is_idempotent_and_rate_limited(app, tmp_path, monkeypatch):
    account(app, "host-admin", "admin")
    client = sign_in(app, "host-admin")
    provision(tmp_path, monkeypatch)
    for _ in range(2):
        assert change(client, "POST", ROUTE + "/check", json={"requestId": REQUEST}).status_code == 202
    assert change(client, "POST", ROUTE + "/check", json={"requestId": "d" * 32}).status_code == 429
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(UpdateOutbox)) == 1


def test_host_versions_are_read_only_scoped_and_fresh(app, tmp_path, monkeypatch):
    account(app, "host-viewer", "admin")
    client = sign_in(app, "host-viewer")
    _, status = provision(tmp_path, monkeypatch)
    path = "/api/v1" + ROUTE + "/status"
    assert client.get(path).json["components"] is None
    sample = dict(schemaVersion=1, instanceId=IDENTITY, cli="v0.6.0", agent="v0.6.0", compatible=True,
                  sampledAt=timestamp(), protocol=1, ignoredSecret="never expose this")
    for overrides in [{}, {"protocol": 2}, {"instanceId": "f" * 32}, {"cli": "/bin/test"},
                      {"sampledAt": timestamp(datetime.now(UTC) - timedelta(minutes=5))}]:
        write_file(status, "components.json", sample | overrides, replace=True, limit=STATUS_BYTES)
        result = client.get(path).json["components"]
        if not overrides or "protocol" in overrides:
            assert result == {"cli": "v0.6.0", "agent": "v0.6.0", "sampledAt": sample["sampledAt"],
                              "compatible": not overrides}
        else:
            assert result is None
