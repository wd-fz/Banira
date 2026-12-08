"""Update and recovery operations that own the instance lock."""

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from zipfile import BadZipFile

from .host import SERVICES, OperationError, atomic_json, atomic_write, matches, read_json, sync_directory, utc
from .manifest import InvalidRelease, package_sha, version_key
from .operations import (
    MANAGE, PROBE, backup, backup_verify, datetime_id, inspect_contract, prepare_archive, read_journal, read_probe,
    release_identity, source, stage, start, tls_check,
)

TERMINAL = {"IDLE", "SUCCEEDED", "FAILED_SAFE"}
SAFE = {"CHECKING", "PREFLIGHT", "STAGED", "MAINTENANCE", "BACKING_UP", "BACKUP_VERIFIED", "SWITCHING"}
FAILURES = (OperationError, InvalidRelease, OSError, ValueError, KeyError, BadZipFile)
GUARDS = """
import json
from datetime import timedelta
from sqlalchemy import and_, or_, select
from banira import create_app
from banira.common import now
from banira.models import Assignment, BackgroundJob, LiveQuiz, db
with create_app().app_context():
    stamp = now()
    pending = select(BackgroundJob.id).where(or_(
        BackgroundJob.state == "RUNNING",
        and_(BackgroundJob.state == "QUEUED", BackgroundJob.kind == "judge", BackgroundJob.available_at <= stamp),
    ))
    queries = {
        "classroom": select(LiveQuiz.id).where(LiveQuiz.state.in_(("LOBBY", "ACTIVE"))),
        "deadline": select(Assignment.id).where(Assignment.deadline_at.between(stamp, stamp + timedelta(minutes=15))),
        "jobs": pending,
    }
    print(json.dumps({name: bool(db.session.scalar(query.limit(1))) for name, query in queries.items()}))
"""
DATA_SIZE = """
import json
import os
from flask import current_app
from sqlalchemy import text
from banira import create_app
from banira.models import db
with create_app().app_context():
    size = 0
    for directory, _, files in os.walk(current_app.config["DATA_DIR"], followlinks=False):
        for name in files:
            path = os.path.join(directory, name)
            try:
                size += os.stat(path, follow_symlinks=False).st_size
            except FileNotFoundError:
                pass
    if current_app.config["DATABASE_KIND"] == "postgresql":
        size += db.session.scalar(text("SELECT pg_database_size(current_database())"))
    print(json.dumps(dict(bytes=size)))
"""
EMPTY_PG = """
import json
from sqlalchemy import text
from banira import create_app
from banira.maintenance import pg_matching
from banira.models import db
with create_app().app_context():
    pg_matching("pg_restore")
    exists = db.session.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n"
        " ON c.relnamespace=n.oid WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema')"))
    print(json.dumps(dict(empty=not exists)))
"""


def gate_path(instance):
    return instance.config / "maintenance" / "enabled"


def prepare_gate(instance):
    directory = gate_path(instance).parent
    directory.mkdir(mode=0o755, exist_ok=True)
    directory.chmod(0o755)
    service = {
        "environment": {"BANIRA_MAINTENANCE_FILE": "/run/banira-maintenance/enabled"},
        "volumes": [{"type": "bind", "source": str(directory), "target": "/run/banira-maintenance", "read_only": True}],
    }
    atomic_json(instance.config / "compose.maintenance.yaml", {"services": {name: service for name in ("app", "worker")}})


def set_gate(instance, closed):
    flag = gate_path(instance)
    if closed:
        atomic_write(flag, b"maintenance\n")
    elif flag.parent.is_dir():
        flag.unlink(missing_ok=True)
        sync_directory(flag.parent)


def config_digest(instance):
    digest = hashlib.sha256()
    for name in (".env", ".env.app", "instance.json", "compose.host.yaml", "compose.storage.yaml",
                 "compose.agent.yaml", "compose.Caddyfile", "ca.pem"):
        path = instance.config / name
        digest.update(name.encode() + b"\0")
        if path.is_file():
            digest.update(bytes.fromhex(package_sha(path)))
    return digest.hexdigest()


def transition(instance, journal, phase, **details):
    journal.update(details)
    journal.update(phase=phase, updatedAt=utc())
    if phase in TERMINAL or phase == "RECOVERY_REQUIRED":
        journal["completedAt"] = journal["updatedAt"]
    atomic_json(instance.journal, journal)
    if phase != "IDLE":
        atomic_json(instance.history / (journal["operationId"] + ".json"), journal)
    return journal


def new_journal(instance, release, kind="update", request_id=None):
    return {"schemaVersion": 1, "operationId": request_id or secrets.token_hex(16), "kind": kind,
            "startedAt": utc(), "oldVersion": release["version"], "oldDigest": release["digest"],
            "oldSchema": release["schema"], "configSha256": config_digest(instance), "writesOpened": False}


def assert_idle(instance):
    if read_journal(instance)["phase"] not in TERMINAL:
        raise OperationError("TRANSACTION_ACTIVE", "Inspect banira status and use banira resume before another operation",
                             exit_code=5)


def teaching_window(docker, release, *, stopped=False):
    if any(docker.app(release, GUARDS, run=stopped).values()):
        raise OperationError("TEACHING_WINDOW", "An active classroom, imminent deadline or pending work blocks maintenance",
                             exit_code=3)


def stop_writes(instance, docker, release):
    set_gate(instance, True)
    docker.compose(release, "stop", "--timeout", "70", "app", timeout=100)
    docker.compose(release, "stop", "worker", "resources", timeout=200)
    if any(item["Service"] in SERVICES[:3] and item["State"] == "running" for item in docker.services(release)):
        raise OperationError("SERVICES_STILL_RUNNING")


def verify(docker, release, settings):
    actual = read_probe(docker, release)
    accepted = {release["version"], None} if release["mode"] == "legacy" else {release["version"]}
    if actual["version"] not in accepted or actual["schema"] != release["schema"]:
        raise OperationError("RUNTIME_IDENTITY_MISMATCH")
    if (actual["database"] != settings["database"] or actual["postgresMajor"] != settings["postgresMajor"]
            or not actual["matchingClient"] or not actual["sandbox"]):
        raise OperationError("RUNTIME_COMPATIBILITY")
    entries = {item["Service"]: item for item in docker.services(release)}
    if set(entries) != set(SERVICES) or any(item["State"] != "running" for item in entries.values()):
        raise OperationError("SERVICES_UNHEALTHY")
    if any(entries[name]["Health"] != "healthy" for name in SERVICES[:3]):
        raise OperationError("SERVICES_UNHEALTHY")
    if release["mode"] == "image" and any(entries[name]["Image"] != docker.image(release) for name in SERVICES[:3]):
        raise OperationError("RUNTIME_DIGEST_MISMATCH")
    docker.compose(release, "exec", "-T", "app", *MANAGE, "check-data", timeout=900)
    worker = json.loads(docker.compose(release, "exec", "-T", "worker", *MANAGE, "worker", "status"))
    heartbeat = datetime.fromisoformat(worker.get("lastHeartbeatAt") or "1970-01-01T00:00:00Z")
    worker_id = docker.compose(release, "ps", "-q", "worker").decode().strip()
    started = datetime.fromisoformat(docker.run("inspect", "--format", "{{.State.StartedAt}}", worker_id).decode().strip())
    if (heartbeat.tzinfo is None or heartbeat < started - timedelta(seconds=1)
            or not 0 <= (datetime.now(UTC) - heartbeat).total_seconds() <= 180):
        raise OperationError("WORKER_HEARTBEAT")
    tls_check(docker.instance, settings["origins"])
    return entries


def finish(instance, docker, release, settings, journal):
    services = verify(docker, release, settings)
    instance.switch(release["version"])
    transition(instance, journal, "VERIFYING", services=services, writesOpened=True)
    set_gate(instance, False)
    return transition(instance, journal, "SUCCEEDED", errorCode=None)


def failed(instance, docker, old, settings, journal, code):
    phase = journal["phase"]
    if phase in {"CHECKING", "PREFLIGHT", "STAGED"}:
        return transition(instance, journal, "FAILED_SAFE", errorCode=code)
    if phase in SAFE and journal["kind"] == "update":
        try:
            if docker.app(old, PROBE, run=True)["schema"] != old["schema"]:
                raise OperationError("SCHEMA_CHANGED")
            start(docker, old, staged=True)
            verify(docker, old, settings)
            instance.switch(old["version"])
            set_gate(instance, False)
            return transition(instance, journal, "FAILED_SAFE", errorCode=code)
        except FAILURES:
            pass
    return transition(instance, journal, "RECOVERY_REQUIRED", errorCode=code)


def update(instance, docker, old, settings, options, *, approved_digest=None, approved_archive=None,
           request_id=None, before_stop=None):
    assert_idle(instance)
    journal = new_journal(instance, old, request_id=request_id)
    emit = (lambda phase, **data: journal.update(phase=phase, **data)) if options.dry_run else (
        lambda phase, **data: transition(instance, journal, phase, **data)
    )
    emit("CHECKING")
    try:
        provider = source(options, settings)
        manifest = provider.manifest(options.version, channel=options.channel, offline=options.manifest, proof=options.proof)
        if version_key(manifest["version"]) == version_key(old["version"]):
            if not options.dry_run:
                emit("FAILED_SAFE", errorCode="ALREADY_CURRENT")
            return {"phase": "IDLE", "current": old["version"], "available": False}, 2
        if (version_key(manifest["version"]) < version_key(old["version"])
                or version_key(manifest["version"])[0] != version_key(old["version"])[0]
                or version_key(old["version"]) < version_key(manifest["upgrade"]["minimumVersion"])
                or manifest["upgrade"]["manualMigration"]):
            raise OperationError("UNSUPPORTED_UPGRADE", exit_code=3)
        emit("PREFLIGHT")
        arch = docker.preflight(manifest)
        new = release_identity(manifest, arch, settings["database"], settings["postgresMajor"], local=options.local_build)
        if approved_digest is not None and new["digest"] != approved_digest:
            raise OperationError("APPROVED_DIGEST_CHANGED", exit_code=3)
        if approved_archive is not None and new["archiveDigest"] != approved_archive:
            raise OperationError("APPROVED_ARCHIVE_CHANGED", exit_code=3)
        emit("PREFLIGHT", targetVersion=new["version"], targetDigest=new["digest"], targetSchema=new["schema"])
        estimated = docker.app(old, DATA_SIZE)["bytes"]
        docker.doctor_space(1024**3 + 2 * manifest["archive"]["size"] + 3 * estimated)
        if inspect_contract(docker, old) != {field: settings[field] for field in ("origins", "volumes", "database")}:
            raise OperationError("INSTALLED_CONFIG_CHANGED", exit_code=3)
        if not set(settings["volumes"].values()) <= docker.volumes():
            raise OperationError("VOLUME_MISSING", exit_code=3)
        services = verify(docker, old, settings)
        teaching_window(docker, old)
        if not options.dry_run:
            prepare_gate(instance)
        expected = stage(instance, docker, manifest, new, provider, offline=options.archive,
                         offline_images=options.offline)
        if expected != {field: settings[field] for field in ("origins", "volumes", "database")}:
            raise OperationError("NEW_CONFIG_INCOMPATIBLE", exit_code=3)
        if options.dry_run:
            return {"phase": "PREFLIGHT", "dryRun": True, "current": old["version"], "candidate": new["version"],
                    "digest": new["digest"]}, 0
        prepare_archive(docker, new, settings["postgresMajor"], options.offline)
        emit("STAGED", services=services)
        if config_digest(instance) != journal["configSha256"]:
            raise OperationError("CONFIG_CHANGED", exit_code=3)
        teaching_window(docker, old)
        if before_stop:
            before_stop()
        emit("MAINTENANCE")
        stop_writes(instance, docker, old)
        teaching_window(docker, old, stopped=True)
        emit("BACKING_UP")
        saved = backup(instance, docker, old, settings["database"])
        emit("BACKUP_VERIFIED", backupId=saved["id"], backupSha256=saved["sha256"], backupAt=saved["createdAt"])
        emit("SWITCHING")
        emit("MIGRATING")
        start(docker, new, staged=True)
        emit("VERIFYING")
        return finish(instance, docker, new, settings, journal), 0
    except FAILURES as exc:
        code = exc.code if isinstance(exc, OperationError) else (
            "UPDATE_SOURCE_UNAVAILABLE" if isinstance(exc, URLError) else "UPDATE_VERIFICATION_FAILED")
        if options.dry_run:
            raise
        result = failed(instance, docker, old, settings, journal, code)
        return result, 5 if result["phase"] == "RECOVERY_REQUIRED" else getattr(exc, "exit_code", 4)


def resume(instance, docker, settings):
    journal = read_journal(instance)
    phase = journal["phase"]
    if phase in TERMINAL:
        return journal, 0
    if phase in SAFE:
        result = failed(instance, docker, instance.release(journal["oldVersion"]), settings, journal, "INTERRUPTED")
        return result, 5 if result["phase"] == "RECOVERY_REQUIRED" else 0
    try:
        release = instance.release(journal["targetVersion"])
        if journal["kind"] == "restore":
            active = inspect_contract(docker, release)
            if active["volumes"]["data"] != journal["targetVolume"]:
                raise OperationError("RESTORE_NOT_SWITCHED")
            if not any(item["State"] == "running" and item["Service"] == "app" for item in docker.services(release)):
                raise OperationError("RESTORED_APP_NOT_RUNNING")
            settings = {**settings, **active}
            atomic_json(instance.settings, settings)
        elif config_digest(instance) != journal["configSha256"]:
            raise OperationError("CONFIG_CHANGED")
        # Never start an image or retry a migration with an unverified schema.
        return finish(instance, docker, release, settings, journal), 0
    except FAILURES:
        return transition(instance, journal, "RECOVERY_REQUIRED", errorCode="INTERRUPTED_OR_UNVERIFIED"), 5


def storage_layer(volume, pg):
    result = {"volumes": {"data": {"name": volume}}}
    if pg is not None:
        result["services"] = {name: {"environment": {"BANIRA_DATABASE_URL": pg.replace("$", "$$")}}
                              for name in SERVICES[:2]}
    return result


def postgres_target(path):
    if path is None or not path.is_file() or path.stat().st_mode & 0o077:
        raise OperationError("POSTGRES_TARGET_REQUIRED", "Provide a private file containing the URL of a dedicated empty database",
                             exit_code=3)
    value = path.read_bytes()[:8193].decode().strip()
    parsed = urlsplit(value)
    if len(value) > 8192 or parsed.scheme not in {"postgresql", "postgres", "postgresql+psycopg"} or not parsed.hostname \
            or parsed.path in {"", "/"} or any(char.isspace() for char in value):
        raise OperationError("INVALID_POSTGRES_TARGET", exit_code=3)
    return value


def recover_from_backup(instance, docker, old, settings, options):
    previous = read_journal(instance)
    if previous["phase"] not in TERMINAL | {"RECOVERY_REQUIRED"}:
        raise OperationError("TRANSACTION_ACTIVE", exit_code=5)
    if not matches(options.backup, r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}"):
        raise OperationError("INVALID_BACKUP_ID", exit_code=3)
    saved = read_json(instance.backups / (options.backup + ".json"))
    path = instance.backups / (options.backup + ".zip")
    if (saved["id"] != options.backup or saved["database"] != settings["database"]
            or saved["size"] != path.stat().st_size or saved["sha256"] != package_sha(path)):
        raise OperationError("BACKUP_IDENTITY_MISMATCH", exit_code=3)
    backup_verify(path, saved["database"])
    target = instance.release(saved["version"])
    if target["schema"] != saved["schema"] or target["variant"] != old["variant"]:
        raise OperationError("BACKUP_RELEASE_MISMATCH", exit_code=3)
    pg = postgres_target(options.postgres_target) if saved["database"] == "postgresql" else None
    if pg is None and options.postgres_target:
        raise OperationError("DATABASE_VARIANT", exit_code=3)
    docker.doctor_space(max(512 * 1024**2, saved["size"] * 4))
    volume = f"{docker.project}_recovery_{secrets.token_hex(8)}"
    scratch = instance.state / ("restore-" + datetime_id())
    scratch.mkdir(mode=0o700)
    layer = scratch / "compose.restore.yaml"
    atomic_json(layer, storage_layer(volume, pg))
    published = False
    verified_target = False
    try:
        if pg and not docker.app(target, EMPTY_PG, run=True, extra=layer)["empty"]:
            raise OperationError("POSTGRES_TARGET_NOT_EMPTY", exit_code=3)
        with path.open("rb") as content:
            docker.compose(target, "run", "--rm", "--no-deps", "-T", "app", "/bin/sh", "-ec",
                           "umask 077; cat > /tmp/banira-restore.zip; "
                           "python /opt/banira/scripts/manage.py restore --yes /tmp/banira-restore.zip >&2; "
                           "python /opt/banira/scripts/manage.py check-data >&2",
                           extra=layer, stdin=content, timeout=3900)
        actual = docker.app(target, PROBE, run=True, extra=layer)
        if actual["schema"] != target["schema"] or actual["database"] != settings["database"]:
            raise OperationError("RESTORE_SCHEMA_MISMATCH")
        verified_target = True
        result = {"backupId": saved["id"], "version": target["version"], "schema": target["schema"],
                  "dataAfter": saved["createdAt"], "trialPassed": True, "applied": False}
        if not options.apply:
            return {**result, "postgresTrialRetained": pg is not None}, 0
        prepare_gate(instance)
        journal = new_journal(instance, old, kind="restore")
        storage = instance.config / "compose.storage.yaml"
        if storage.is_file():
            atomic_write(scratch / "compose.storage.previous.yaml", storage.read_bytes())
        transition(instance, journal, "MAINTENANCE", targetVersion=target["version"], targetDigest=target["digest"],
                   targetVolume=volume, preservedVolume=settings["volumes"]["data"], backupId=saved["id"],
                   backupSha256=saved["sha256"], backupAt=saved["createdAt"])
        try:
            stop_writes(instance, docker, old)
            transition(instance, journal, "BACKING_UP")
            if previous["phase"] != "RECOVERY_REQUIRED" or not options.retain_unhealthy:
                pre_restore = backup(instance, docker, old, settings["database"])
                transition(instance, journal, "BACKUP_VERIFIED", beforeRestoreBackup=pre_restore["id"])
            transition(instance, journal, "SWITCHING")
            published = True
            atomic_write(storage, layer.read_bytes())
            transition(instance, journal, "MIGRATING")
            start(docker, target, staged=True)
            desired = {**settings, **inspect_contract(docker, target)}
            verify(docker, target, desired)
            atomic_json(instance.settings, desired)
            return {**finish(instance, docker, target, desired, journal), **result, "applied": True}, 0
        except FAILURES:
            return transition(instance, journal, "RECOVERY_REQUIRED", errorCode="RESTORE_SWITCH_FAILED"), 5
    finally:
        if not published:
            if volume in docker.volumes():
                docker.run("volume", "rm", volume)
            layer.unlink(missing_ok=True)
        if pg and not verified_target:
            # A failed external trial can leave a dump behind for the operator to inspect.
            sync_directory(scratch)
        if not any(scratch.iterdir()):
            scratch.rmdir()
