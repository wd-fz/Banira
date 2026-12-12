"""Exercise the actual management listener and Rust queue on an installed candidate."""

import argparse
import base64
import errno
import hashlib
import hmac
import http.cookiejar
import json
import os
import pty
import select
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4

OWNER = "ops-candidate-fixture"
PASSWORD = "synthetic-candidate-ops-password"
BACKUP_PASSWORD = "synthetic independent roster recovery"


def terminal(command, responses):
    """Enter synthetic fixture credentials via the production terminal prompts."""
    pid, descriptor = pty.fork()
    if pid == 0:
        os.execvp(command[0], command)
    responses = list(responses)
    output = bytearray()
    last_prompt = 0
    deadline = time.monotonic() + 180
    try:
        while time.monotonic() < deadline:
            if not select.select([descriptor], [], [], 1)[0]:
                continue
            try:
                chunk = os.read(descriptor, 4096)
            except OSError as error:
                if error.errno == errno.EIO:
                    break
                raise
            if not chunk:
                break
            output.extend(chunk)
            if responses and (position := output.find(responses[0][0].encode(), last_prompt)) >= 0:
                prompt, value = responses.pop(0)
                last_prompt = position + len(prompt)
                os.write(descriptor, value.encode() + b"\n")
        else:
            os.kill(pid, 9)
            raise RuntimeError("Timed out waiting for the native Operations command")
    finally:
        os.close(descriptor)
        _, status = os.waitpid(pid, 0)
    if responses or status != 0:
        raise RuntimeError(bytes(output).decode(errors="replace"))


def totp(secret, step):
    digest = hmac.digest(base64.b32decode(secret), step.to_bytes(8, "big"), hashlib.sha1)
    offset = digest[-1] & 15
    return f"{(int.from_bytes(digest[offset:offset + 4], 'big') & 0x7fffffff) % 1_000_000:06d}"


class Operations:
    def __init__(self, origin, ca):
        self.origin = origin
        self.csrf = None
        self.client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=ca)),
        )

    def call(self, path, body=None, *, code=200, method=None, origin=None, headers=None):
        request_headers = {"Origin": origin or self.origin}
        if self.csrf:
            request_headers["X-CSRF-Token"] = self.csrf
        if body is not None:
            request_headers["Content-Type"] = "application/json"
        request_headers.update(headers or {})
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.origin + path, data=data, headers=request_headers, method=method)
        try:
            response = self.client.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            data = response.read(1024 * 1024)
            assert response.status == code, (path, response.status, code, data[:700])
            result = json.loads(data)
            if result.get("csrfToken"):
                self.csrf = result["csrfToken"]
            return result


def cli(argv, *args):
    return json.loads(subprocess.check_output([*argv, *args], text=True))


def check_deployed(args, argv):
    root = args.root
    assert cli(argv, "ops", "status")["enabled"] is False
    assert not (root / "config/ops").exists()
    instance = json.loads((root / "config/instance.json").read_text())
    project = "banira-ops-" + instance["instanceId"]
    ca, ca_key = args.work / "ops-ca.pem", args.work / "ops-ca.key"
    cert, key, csr = (args.work / f"ops.{kind}" for kind in ("pem", "key", "csr"))
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=Banira Operations CI CA", "-keyout", ca_key, "-out", ca,
        "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([
        "openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes",
        "-subj", f"/CN={args.hostname}", "-keyout", key, "-out", csr,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    extensions = args.work / "ops-tls.ext"
    extensions.write_text("basicConstraints=critical,CA:FALSE\n"
                          "keyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n"
                          f"subjectAltName=DNS:{args.hostname}\n")
    subprocess.run([
        "openssl", "x509", "-req", "-in", csr, "-CA", ca, "-CAkey", ca_key, "-CAcreateserial",
        "-out", cert, "-days", "1", "-extfile", extensions,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not args.no_queue:
        cli(argv, "agent", "install", "--yes")
    terminal([
        *argv, "ops", "enable", "--yes", "--bind", args.bind, "--port", str(args.port), "--host", args.hostname,
        "--cert-file", str(cert), "--key-file", str(key), "--ca-file", str(ca), "--owner", OWNER,
    ], [("New Operations password:", PASSWORD), ("Confirm Operations password:", PASSWORD)])
    assert cli(argv, "ops", "status")["runtime"]["state"] == "running"

    containers = subprocess.check_output(["docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={project}"], text=True).split()
    assert len(containers) == 1
    details = json.loads(subprocess.check_output(["docker", "inspect", containers[0]], text=True))[0]
    assert details["Config"]["User"] == "10003:10003"
    assert details["HostConfig"]["ReadonlyRootfs"]
    mounted = {part["Destination"] for part in details["Mounts"]}
    assert mounted == {
        "/var/lib/banira-ops", "/run/banira-ops/control", "/run/banira-ops/tls",
        "/run/banira-ops/status", "/run/banira-ops/business", "/run/banira-ops/requests",
    }

    site = Operations(f"https://{args.hostname}:{args.port}", str(ca))
    assert site.call("/api/v1/ops/health")["status"] == "ok"
    site.call("/api/v1/ops/status", code=401)
    site.call("/api/v1/ops/auth/session")
    site.call("/api/v1/ops/auth/login", {"username": OWNER, "password": PASSWORD}, origin=args.app_origin, code=403)
    assert site.call("/api/v1/ops/auth/login", {"username": OWNER, "password": PASSWORD})["stage"] == "enroll"
    secret = site.call("/api/v1/ops/auth/totp/enroll", {})["secret"]
    if time.time() % 30 > 28:
        time.sleep(2)
    counter = int(time.time()) // 30
    session = site.call("/api/v1/ops/auth/totp/verify", {"code": totp(secret, counter - 1)})
    assert session["user"]["role"] == "owner"
    assert site.call("/api/v1/admin/overview").get("users") is not None
    teachers = site.call("/api/v1/admin/users?role=teacher")["items"]
    assert teachers
    teacher = teachers[0]["id"]
    teacher_headers = {
        "X-Banira-Ops-Teacher": teacher, "X-Banira-Ops-Reason": "CI authorized classroom change",
    }
    classroom = site.call("/api/v1/teacher/classes", headers=teacher_headers)["items"][0]
    path = "/api/v1/teacher/classes/" + classroom["id"]
    site.call(path, {"name": "Operations candidate test"}, headers=teacher_headers, method="PATCH")
    rows = site.call("/api/v1/ops/audit")["business"]
    assert any(row["actor"] == session["user"]["id"] and row.get("teacher") == teacher
               and row["method"] == "PATCH" and row["status"] == 200 and row["changes"] > 0 for row in rows)
    site.call(path, {"name": classroom["name"]}, headers=teacher_headers, method="PATCH")

    cli(argv, "ops", "refresh")
    assert site.call("/api/v1/ops/status")["state"] == "current"
    assert site.call("/api/v1/ops/metrics")["samples"]
    if args.no_queue:
        return
    status_id = uuid4().hex
    create_backup = uuid4().hex
    queue = "/api/v1/ops/requests"
    site.call(queue, {"requestId": status_id, "action": "status.refresh", "params": {}}, code=202)
    site.call(queue, {"requestId": create_backup, "action": "backup.create", "params": {}}, code=403)
    site.call("/api/v1/ops/auth/reauth", {"password": PASSWORD})
    assert site.call("/api/v1/ops/auth/totp/verify", {"code": totp(secret, int(time.time()) // 30)})["fresh"]
    site.call(queue, {"requestId": create_backup, "action": "backup.create", "params": {}}, code=202)
    cli(argv, "agent", "once")
    states = {row["requestId"]: row for row in site.call(queue)["items"]}
    assert states[status_id]["state"] == "SUCCEEDED"
    assert states[create_backup]["state"] == "PENDING_APPROVAL"
    cli(argv, "ops", "approve", create_backup, "--yes")
    cli(argv, "agent", "once")
    states = {row["requestId"]: row for row in site.call(queue)["items"]}
    assert states[create_backup]["state"] == "SUCCEEDED", states[create_backup]
    backup_id = states[create_backup]["result"]["backupId"]
    verify_id = uuid4().hex
    site.call(queue, {"requestId": verify_id, "action": "backup.verify", "params": {"backupId": backup_id}}, code=202)
    cli(argv, "agent", "once")
    states = {row["requestId"]: row for row in site.call(queue)["items"]}
    assert states[verify_id]["state"] == "SUCCEEDED", states[verify_id]

    if args.postgres_trial:
        target = root / "config/ops/postgres-trial-url"
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as destination:
            destination.write(args.postgres_trial.read_bytes())
    for action, params in (
        ("database.maintain", {"operation": "analyze"}),
        ("backup.restore-drill", {"backupId": backup_id}),
    ):
        operation = uuid4().hex
        site.call(queue, {"requestId": operation, "action": action, "params": params}, code=202)
        cli(argv, "agent", "once")
        record = next(row for row in site.call(queue)["items"] if row["requestId"] == operation)
        assert record["state"] == "PENDING_APPROVAL", record
        cli(argv, "ops", "approve", operation, "--yes")
        cli(argv, "agent", "once")
        record = next(row for row in site.call(queue)["items"] if row["requestId"] == operation)
        assert record["state"] == "SUCCEEDED", record
        if action == "backup.restore-drill":
            assert record["result"]["trialPassed"] and not record["result"]["applied"]

    terminal([*argv, "ops", "export-security", str(args.work / "ops-security.bak")], [
        ("New Operations backup passphrase:", BACKUP_PASSWORD), ("Confirm Operations backup passphrase:", BACKUP_PASSWORD),
    ])


def check_rollback(args, argv):
    assert cli(argv, "ops", "status")["enabled"] is False
    assert cli(argv, "ops", "status")["runtime"]["errorCode"] == "OPS_RELEASE_UNSUPPORTED"
    site = Operations(f"https://{args.hostname}:{args.port}", str(args.work / "ops-ca.pem"))
    try:
        site.call("/api/v1/ops/health")
    except urllib.error.URLError:
        pass
    else:
        raise AssertionError("The historical release still has a management listener")
    cli(argv, "ops", "disable-user", OWNER)
    terminal([*argv, "ops", "import-security", str(args.work / "ops-security.bak"), "--yes"],
             [("Operations backup passphrase:", BACKUP_PASSWORD)])
    owner = cli(argv, "ops", "list-users")["users"][0]
    assert owner["username"] == OWNER and not owner["active"]
    output = args.work / "ops-audit.json"
    cli(argv, "ops", "export-audit", str(output))
    assert output.stat().st_mode & 0o777 == 0o600
    archive = json.loads(output.read_text())
    assert any(row["event"] == "login" and row["result"] == "accepted" for row in archive["authentication"])
    assert any(record["state"] == "SUCCEEDED" and record["approval"] for record in archive["hostRequests"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("candidate", "rollback"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--hostname", required=True)
    parser.add_argument("--bind", required=True)
    parser.add_argument("--port", type=int, default=19443)
    parser.add_argument("--app-origin", required=True)
    parser.add_argument("--no-queue", action="store_true")
    parser.add_argument("--postgres-trial", type=Path)
    args, argv = parser.parse_known_args()
    assert argv and argv.pop(0) == "--"
    action = check_deployed if args.phase == "candidate" else check_rollback
    action(args, argv)
    print(f"Installed Operations {args.phase} acceptance passed")


if __name__ == "__main__":
    main()
