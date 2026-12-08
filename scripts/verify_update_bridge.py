"""Use the production HTTP endpoints and host commands against a dedicated CI project."""

import json
import os
import ssl
import subprocess
import sys
from datetime import datetime
from http.cookiejar import CookieJar
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import HTTPCookieProcessor, HTTPSHandler, ProxyHandler, Request, build_opener
from uuid import uuid4
from zoneinfo import ZoneInfo

root, origin, expected = sys.argv[1:]
root = Path(root)
cli = ([] if os.environ.get("LIFECYCLE_NATIVE") else [sys.executable]) + [str(root / "bin/banira"), "--root", str(root)]
opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context(cafile=str(root / "config/ca.pem"))),
                      HTTPCookieProcessor(CookieJar()))
password = "Synthetic-maintenance-ci-account-only"


def api(path, body=None, *, status=200):
    headers = {}
    if body is not None:
        headers = {"Origin": origin, "Referer": origin + "/", "Content-Type": "application/json",
                   "X-CSRF-Token": api("/auth/csrf")["csrfToken"]}
    req = Request(origin + "/api/v1" + path, headers=headers,
                  data=None if body is None else json.dumps(body).encode())
    try:
        with opener.open(req, timeout=10) as response:
            assert response.status == status, (path, response.status)
            return json.load(response)
    except HTTPError as error:
        if error.code != status:
            raise
        return json.load(error)


def wait_for(callback, message, seconds=240):
    until = monotonic() + seconds
    while monotonic() < until:
        try:
            value = callback()
            if value:
                return value
        except HTTPError as error:
            if error.code < 500:
                raise
        except (URLError, FileNotFoundError):
            pass
        sleep(2)
    raise AssertionError(message)


def approval(identity):
    result = subprocess.run([*cli, "approve", identity, "--yes", "--json"], capture_output=True, text=True, check=False)
    value = json.loads(result.stdout)
    if value.get("errorCode") == "INSTANCE_LOCKED":
        return None
    assert result.returncode == 0, value
    return value


prefix = "/admin/updates"
api("/auth/login", {"username": "lifecycle-ci-admin", "password": password})
wait_for(lambda: api(prefix + "/status")["agent"] == "online", "No agent heartbeat")
api(prefix + "/check", {"requestId": uuid4().hex}, status=202)
status = wait_for(lambda: (data := api(prefix + "/status"))["candidate"] and data, "Offline candidate missing")
assert status["candidate"]["version"] == expected
identity = uuid4().hex
body = {"requestId": identity, "targetVersion": expected, "expectedCurrentVersion": status["currentVersion"],
        "expectedCurrentDigest": status["currentDigest"], "maintenanceMinutes": 30, "reason": "CI maintenance window",
        "maintenanceLocal": datetime.now(ZoneInfo(status["schoolTimeZone"])).strftime("%Y-%m-%dT%H:%M"),
        "password": password}
assert api(prefix + "/requests", body, status=202)["id"] == identity
assert api(prefix + "/requests", body, status=202)["id"] == identity
path = prefix + "/requests/" + identity
wait_for(lambda: api(path)["state"] == "PENDING_APPROVAL", "Request was not relayed from the database")
assert api(prefix + "/status")["currentVersion"] != expected
assert wait_for(lambda: approval(identity), "Cannot lock approval", 60)["state"] == "APPROVED"
file = root / "bridge/status" / (identity + ".json")


def complete():
    state = json.loads(file.read_bytes())
    if state["state"] in {"FAILED_SAFE", "RECOVERY_REQUIRED", "REJECTED", "EXPIRED"}:
        raise AssertionError(state)
    return state["state"] == "SUCCEEDED"


wait_for(complete, "Host did not complete the transaction")
assert api(path)["state"] == "SUCCEEDED"
status = api(prefix + "/status")
assert status["currentVersion"] == expected and status["agent"] == "online", status
assert sum(row["requestId"] == identity for row in api(prefix + "/requests")["items"]) == 1
assert json.loads((root / "state/transaction.json").read_bytes())["operationId"] == identity
print("Web request, durable outbox, host approval and offline cutover verified")
