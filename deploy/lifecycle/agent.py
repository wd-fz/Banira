"""A host-owned agent with a restricted, durable request queue."""

import json
import os
import secrets
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

from banira_update_protocol import (
    ACTIVE, ID, NAME, OWNER_UID, PENDING, PROTOCOL, REQUEST_BYTES, STATUS_BYTES, match, read_file, request_value,
    time_value, timestamp, write_file,
)

from .host import OperationError, atomic_json, atomic_write, read_json
from .manifest import version_key
from .operations import read_journal, source, status
from .transaction import FAILURES, TERMINAL, assert_idle, resume, update

INTERVAL = 10
CHECK_COOLDOWN = 60
PUBLIC_FIELDS = ("requestId", "revision", "state", "phase", "targetVersion", "notBefore", "expiresAt", "updatedAt", "errorCode")


class Agent:
    def __init__(self, instance, docker, settings, *, clock=None, web_uid=OWNER_UID):
        self.instance = instance
        self.docker = docker
        self.settings = settings
        self.clock = clock or (lambda: datetime.now(UTC))
        self.web_uid = web_uid
        self.bridge = instance.root / "bridge"
        self.inbox = self.bridge / "requests"
        self.outbox = self.bridge / "status"
        self.ledger = instance.state / "agent"
        self.policy = instance.config / "agent.json"
        self.cache = self.ledger / "candidate.json"

    def provision(self, auto_approve, offline=None):
        # The private parent secures host access. The app gets only the inbox bind mount and can fsync it.
        for directory, mode in ((self.bridge, 0o700), (self.inbox, 0o1777), (self.outbox, 0o755), (self.ledger, 0o700)):
            if directory.is_symlink():
                raise OperationError("UNSAFE_BRIDGE_PATH")
            directory.mkdir(mode=mode, exist_ok=True)
            directory.chmod(mode)
        next_check = timestamp(self.clock() + timedelta(seconds=secrets.randbelow(3600)))
        atomic_json(self.policy, {"schemaVersion": PROTOCOL, "autoApproveStable": bool(auto_approve),
                                  "offline": offline, "nextCheckAt": next_check})
        atomic_json(self.instance.config / "compose.agent.yaml", {"services": {"app": {
            "environment": {
                "BANIRA_UPDATE_INSTANCE": self.settings["instanceId"],
                "BANIRA_UPDATE_REQUESTS": "/run/banira-update/requests",
                "BANIRA_UPDATE_STATUS": "/run/banira-update/status",
            },
            "volumes": [
                {"type": "bind", "source": str(self.inbox), "target": "/run/banira-update/requests"},
                {"type": "bind", "source": str(self.outbox), "target": "/run/banira-update/status", "read_only": True},
            ],
        }}})

    def record_path(self, identity):
        if not match(ID, identity):
            raise OperationError("INVALID_REQUEST_ID", exit_code=3)
        return self.ledger / (identity + ".json")

    def records(self):
        return [read_json(path) for path in self.ledger.glob("*.json") if ID.fullmatch(path.stem)]

    def heartbeat(self):
        write_file(self.outbox, "heartbeat.json", {"schemaVersion": PROTOCOL, "instanceId": self.settings["instanceId"],
                   "at": timestamp(self.clock())}, replace=True, limit=STATUS_BYTES)
        journal = read_journal(self.instance)
        write_file(self.outbox, "progress.json", {
            "schemaVersion": PROTOCOL, "instanceId": self.settings["instanceId"],
            "requestId": journal.get("operationId"), "phase": journal["phase"], "backupAt": journal.get("backupAt"),
        }, replace=True, limit=STATUS_BYTES)

    def snapshot(self, release, records):
        previous = {}
        path = self.outbox / "status.json"
        if path.is_file():
            previous = read_json(path)
        try:
            runtime = status(self.instance, self.docker, release, self.settings)
        except FAILURES:
            runtime = {"runningVersion": None, "schema": None}
        current = runtime["runningVersion"]
        if current is None and release["mode"] == "legacy" and runtime["schema"] == release["schema"]:
            current = release["version"]
        before = previous.get("lastCheck")
        if self.cache.is_file():
            before = read_json(self.cache)
        if before and before.get("candidate") and version_key(before["candidate"]["version"]) <= version_key(release["version"]):
            before["candidate"] = None
        journal = read_journal(self.instance)
        latest = sorted(records, key=lambda item: item["updatedAt"], reverse=True)[:32]
        backup = journal.get("backupId")
        value = {"schemaVersion": PROTOCOL, "instanceId": self.settings["instanceId"], "mode": release["mode"],
                 "currentVersion": current, "currentDigest": release["digest"] if current == release["version"] else None,
                 "schemaRevision": runtime["schema"], "lastCheck": before, "phase": journal["phase"],
                 "backupAt": journal.get("backupAt") if backup else previous.get("backupAt"),
                 "canRequest": release["mode"] != "legacy" and journal["phase"] in TERMINAL,
                 "requests": [self.public_record(item) for item in latest]}
        write_file(self.outbox, "status.json", value, replace=True, limit=STATUS_BYTES)
        return value

    @staticmethod
    def public_record(item):
        return {field: item.get(field) for field in PUBLIC_FIELDS}

    def save(self, item, state, **data):
        item.update(data)
        item["revision"] = item.get("revision", 0) + 1
        item.update(state=state, updatedAt=timestamp(self.clock()))
        atomic_json(self.record_path(item["requestId"]), item)
        self.publish(item)
        return item

    def publish(self, item):
        write_file(self.outbox, item["requestId"] + ".json", self.public_record(item),
                   replace=True, limit=STATUS_BYTES)

    def release_candidate(self, release, *, target=None, policy=None):
        offline = (policy or {}).get("offline") or {}
        provider = source(SimpleNamespace(require_attestation=False), self.settings)
        manifest = provider.manifest(target, offline=offline.get("manifest"), proof=offline.get("proof"))
        if (manifest["channel"] != "stable" or version_key(manifest["version"]) <= version_key(release["version"])
                or version_key(manifest["version"])[0] != version_key(release["version"])[0]
                or version_key(release["version"]) < version_key(manifest["upgrade"]["minimumVersion"])
                or manifest["upgrade"]["manualMigration"]):
            return None
        images = manifest["images"]
        image = None if not images else (images["base"] if release["variant"] == "base"
                                        else images["postgres"].get(release["variant"][2:]))
        arch = self.docker.preflight(manifest)
        if offline.get("localBuild"):
            return {"version": manifest["version"], "digest": None, "schemaRevision": manifest["schemaRevision"],
                    "archiveDigest": manifest["archive"]["sha256"], "notes": "由宿主机配置的离线发行包。"}
        if not image or arch not in image["platforms"]:
            return None
        return {"version": manifest["version"], "digest": image["digest"], "schemaRevision": manifest["schemaRevision"],
                "archiveDigest": manifest["archive"]["sha256"]}

    def check(self, release, policy):
        clock = self.clock()
        result = {"checkedAt": timestamp(clock), "errorCode": None, "candidate": None}
        try:
            candidate = self.release_candidate(release, policy=policy)
            if candidate and not policy.get("offline"):
                provider = source(SimpleNamespace(require_attestation=False), self.settings)
                candidate["notes"] = provider.notes(candidate["version"])
            if candidate:
                result["candidate"] = {name: candidate.get(name) for name in ("version", "digest", "schemaRevision", "notes")}
        except FAILURES:
            result["errorCode"] = "UPDATE_SOURCE_UNAVAILABLE"
            if self.cache.is_file():
                result["candidate"] = read_json(self.cache).get("candidate")
        atomic_json(self.cache, result)
        policy["nextCheckAt"] = timestamp(clock + timedelta(days=1, seconds=secrets.randbelow(3600)))
        atomic_json(self.policy, policy)
        return result

    def consume(self, release, records):
        with os.scandir(self.inbox) as incoming:
            batch = []
            for index, entry in enumerate(incoming):
                if index >= 128:
                    break
                found = NAME.fullmatch(entry.name)
                if found:
                    batch.append((found[2] == "cancel", found[1], found[2], Path(entry.path)))
                elif entry.name.startswith(".tmp-"):
                    try:
                        if self.clock().timestamp() - entry.stat(follow_symlinks=False).st_mtime > 120:
                            Path(entry.path).unlink(missing_ok=True)
                    except OSError:
                        pass
                elif not entry.is_dir(follow_symlinks=False):
                    Path(entry.path).unlink(missing_ok=True)
        for _, identity, action, path in sorted(batch):
            try:
                payload = request_value(read_file(path, REQUEST_BYTES, owner=self.web_uid),
                                        self.settings["instanceId"], self.clock())
                if payload["action"] == action and payload["requestId"] == identity:
                    self.accept(release, records, payload)
            except (ValueError, OSError):
                pass
            finally:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    def accept(self, release, records, payload):
        clock = self.clock()
        path = self.record_path(payload["requestId"])
        expired = time_value(payload["expiresAt"]) <= clock
        matches_current = (payload["expectedCurrentVersion"] == release["version"]
                           and payload["expectedCurrentDigest"] == release["digest"])
        if payload["action"] == "cancel":
            if path.is_file() and not expired and matches_current:
                item = next((item for item in records if item["requestId"] == payload["requestId"]), None)
                journal = read_journal(self.instance)
                before_stop = (item and item["state"] == "EXECUTING" and journal.get("operationId") == item["requestId"]
                               and journal["phase"] in {"CHECKING", "PREFLIGHT", "STAGED"})
                if item and (item["state"] in PENDING or before_stop) and item["revision"] == payload["expectedRevision"]:
                    self.save(item, "CANCELLED", cancelledBy=payload["actorId"])
            return
        if path.is_file():
            self.publish(read_json(path))
            return
        state, code = "PENDING_APPROVAL", None
        if expired:
            state, code = "EXPIRED", "WINDOW_EXPIRED"
        elif not matches_current:
            state, code = "REJECTED", "CURRENT_VERSION_CONFLICT"
        elif payload["action"] == "update" and any(
                item["action"] == "update" and item["state"] in ACTIVE for item in records):
            state, code = "REJECTED", "UPDATE_ALREADY_QUEUED"
        elif payload["action"] == "check":
            recent = any(item["action"] == "check" and time_value(item["updatedAt"]) > clock - timedelta(
                seconds=CHECK_COOLDOWN) for item in records[-128:])
            if recent:
                state, code = "REJECTED", "CHECK_RATE_LIMITED"
        records.append(self.save(payload, state, errorCode=code))

    def approve(self, identity, release, *, automatic=False):
        path = self.record_path(identity)
        if not path.is_file():
            raise OperationError("UNKNOWN_REQUEST", exit_code=3)
        item = read_json(path)
        if item["action"] != "update" or item["state"] != "PENDING_APPROVAL":
            raise OperationError("REQUEST_NOT_PENDING", exit_code=3)
        if time_value(item["expiresAt"]) <= self.clock() or (item["expectedCurrentVersion"], item["expectedCurrentDigest"]) != (
                release["version"], release["digest"]):
            raise OperationError("STALE_REQUEST", exit_code=3)
        try:
            candidate = self.release_candidate(release, target=item["targetVersion"], policy=read_json(self.policy))
        except FAILURES:
            raise OperationError("CANDIDATE_UNAVAILABLE", exit_code=3) from None
        if not candidate:
            raise OperationError("CANDIDATE_UNSUPPORTED", exit_code=3)
        self.save(item, "APPROVED", approvedAt=timestamp(self.clock()), approvedDigest=candidate["digest"],
                  approvedArchive=candidate.get("archiveDigest"), approval="stable-policy" if automatic else "host")
        return self.public_record(item)

    def execute(self, release, item):
        journal = read_journal(self.instance)
        if item["state"] == "EXECUTING":
            if journal.get("operationId") == item["requestId"]:
                if journal["phase"] not in TERMINAL | {"RECOVERY_REQUIRED"}:
                    journal, _ = resume(self.instance, self.docker, self.settings)
                self.save(item, journal["phase"], phase=journal["phase"], errorCode=journal.get("errorCode"))
                return
        if time_value(item["expiresAt"]) <= self.clock():
            self.save(item, "EXPIRED", errorCode="WINDOW_EXPIRED")
            return
        if (item["expectedCurrentVersion"], item["expectedCurrentDigest"]) != (release["version"], release["digest"]):
            self.save(item, "REJECTED", errorCode="CURRENT_VERSION_CONFLICT")
            return
        if time_value(item["notBefore"]) > self.clock() or journal["phase"] not in TERMINAL:
            return
        self.save(item, "EXECUTING", phase="CHECKING")
        offline = read_json(self.policy).get("offline") or {}
        options = SimpleNamespace(version=item["targetVersion"], channel="stable", manifest=offline.get("manifest"),
                                  archive=offline.get("archive"), proof=offline.get("proof"),
                                  local_build=bool(offline.get("localBuild")), offline=bool(offline),
                                  require_attestation=False, dry_run=False)

        def guard():
            self.consume(release, [item])
            if item["state"] == "CANCELLED":
                raise OperationError("REQUEST_CANCELLED", exit_code=3)
            if time_value(item["expiresAt"]) <= self.clock():
                raise OperationError("WINDOW_EXPIRED", exit_code=3)

        result, _ = update(self.instance, self.docker, release, self.settings, options,
                           approved_digest=item["approvedDigest"], approved_archive=item.get("approvedArchive"),
                           request_id=item["requestId"], before_stop=guard)
        if item["state"] != "CANCELLED":
            self.save(item, result["phase"], phase=result["phase"], errorCode=result.get("errorCode"))

    def tick(self):
        self.settings = self.instance.settings_value()
        release = self.instance.release()
        policy = read_json(self.policy)
        records = self.records()
        self.heartbeat()
        self.consume(release, records)
        for item in records:
            if item["state"] in PENDING and time_value(item["expiresAt"]) <= self.clock():
                self.save(item, "EXPIRED", errorCode="WINDOW_EXPIRED")
            if item["action"] == "check" and item["state"] == "PENDING_APPROVAL":
                result = self.check(release, policy)
                self.save(item, "CHECKED", errorCode=result["errorCode"])
        if time_value(policy["nextCheckAt"]) <= self.clock():
            self.check(release, policy)
        for item in records:
            if item["action"] != "update":
                continue
            if item["state"] == "PENDING_APPROVAL" and policy["autoApproveStable"]:
                try:
                    self.approve(item["requestId"], release, automatic=True)
                except OperationError:
                    continue
                item.update(read_json(self.record_path(item["requestId"])))
            if item["state"] in {"APPROVED", "EXECUTING"}:
                self.execute(release, item)
                release = self.instance.release()
                self.settings = self.instance.settings_value()
        return self.snapshot(release, records)

    def run(self):
        stopped = Event()

        def beat():
            while not stopped.is_set():
                try:
                    self.heartbeat()
                except (OSError, ValueError):
                    print("AGENT_STATUS_IO", file=sys.stderr, flush=True)
                stopped.wait(INTERVAL)

        thread = Thread(target=beat, daemon=True)
        thread.start()
        try:
            while True:
                try:
                    with self.instance.locked(self.settings["project"]):
                        self.tick()
                except FAILURES as error:
                    code = error.code if isinstance(error, OperationError) else "AGENT_IO"
                    if code != "INSTANCE_LOCKED":
                        print(code, file=sys.stderr, flush=True)
                stopped.wait(INTERVAL)
        finally:
            stopped.set()
            thread.join()

    def install_service(self, auto_approve, manifest=None, archive=None, proof=None, local=False):
        assert_idle(self.instance)
        if self.instance.release()["mode"] == "legacy":
            raise OperationError("AGENT_REQUIRES_MANAGED_RELEASE", "Upgrade the legacy instance using the host CLI first")
        if bool(manifest) != bool(archive) or (proof or local) and not manifest:
            raise OperationError("OFFLINE_BUNDLE_REQUIRED", exit_code=3)
        offline = None
        if manifest:
            provider = source(SimpleNamespace(require_attestation=False), self.settings)
            value = provider.manifest(offline=manifest, proof=proof)
            provider.archive(value, None, offline=archive)
            offline = {"manifest": str(manifest.resolve()), "archive": str(archive.resolve()), "localBuild": local,
                       "proof": str(proof.resolve()) if proof else None}
        self.provision(auto_approve, offline)
        self.instance.install_cli(replace=True)
        directory = Path(os.getenv("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "systemd/user"
        directory.mkdir(parents=True, exist_ok=True)
        arguments = [sys.executable, str(self.instance.bin / "banira"), "--root", str(self.instance.root), "agent", "run"]
        command = " ".join(json.dumps(arg.replace("%", "%%").replace("$", "$$"), ensure_ascii=False) for arg in arguments)
        atomic_write(directory / self.unit, ("[Unit]\nDescription=Banira host maintenance agent\n\n"
            "[Service]\nType=simple\nUMask=0077\nRestart=always\nRestartSec=10\n"
            f"NoNewPrivileges=yes\nExecStart={command}\n\n[Install]\nWantedBy=default.target\n").encode())
        return {"installed": True, "unit": self.unit}

    @property
    def unit(self):
        return f"banira-maintenance-{self.settings['instanceId']}.service"

    def enable(self):
        assert_idle(self.instance)
        release = self.instance.release()
        if not self.policy.is_file():
            raise OperationError("AGENT_NOT_INSTALLED", exit_code=3)
        self.docker.compose(release, "up", "-d", "--no-deps", "--no-build", "--wait", "app", timeout=240)
        check = """
import json, os
print(json.dumps(dict(requests=os.access(os.environ["BANIRA_UPDATE_REQUESTS"], os.W_OK)
    and os.getuid() == 10001, status=os.access(os.environ["BANIRA_UPDATE_STATUS"], os.R_OK)
    and not os.access(os.environ["BANIRA_UPDATE_STATUS"], os.W_OK))))
"""
        if self.docker.app(release, check) != {"requests": True, "status": True}:
            raise OperationError("AGENT_MOUNT_PERMISSIONS")
        for args in (("daemon-reload",), ("enable", "--now", self.unit)):
            result = subprocess.run(("systemctl", "--user", *args), capture_output=True, timeout=45)
            if result.returncode:
                raise OperationError("SYSTEMD_USER_UNAVAILABLE", "Check the host maintenance account's systemd user session")
        return {"enabled": True, "unit": self.unit}
