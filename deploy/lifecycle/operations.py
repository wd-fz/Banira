"""Read-only operations, installation, adoption, and verified backups."""

import json
import os
import re
import secrets
import shutil
import socket
import ssl
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener
from zipfile import ZipFile

from .host import (
    DATABASE_FILES, SERVICES, Docker, OperationError, atomic_json, atomic_write, env_text, hostname, read_json,
    sync_directory, utc,
)
from .manifest import archive_name, matches, package_sha, unpack_archive, version_key
from .source import Source, baseline

MANAGE = ("python", "/opt/banira/scripts/manage.py")
PROBE = '''
import json
from pathlib import Path
from flask import current_app
from sqlalchemy import text
from banira import create_app
from banira.maintenance import pg_matching
from banira.models import db
with create_app().app_context():
    root = Path("/opt/banira/release-version")
    database = current_app.config["DATABASE_KIND"]
    schema = db.session.scalar(text("SELECT version_num FROM alembic_version"))
    server = int(db.session.scalar(text("SHOW server_version_num"))) // 10000 if database == "postgresql" else None
    try:
        if server:
            for utility in ("pg_dump", "pg_restore"):
                pg_matching(utility)
        compatible = True
    except ValueError:
        compatible = False
    print(json.dumps(dict(version=root.read_text().strip() if root.is_file() else None,
                          schema=schema, database=database, postgresMajor=server, matchingClient=compatible,
                          sandbox=current_app.config["PYTHON_WASM"].is_file())))
'''
FIXED_VOLUME = ("data", "caddy-data", "caddy-config")
BACKUP_ID = r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}"


def source(options, settings=None):
    return Source(attestation=options.require_attestation or (settings or {}).get("requireAttestation", False))


def inspect_contract(docker, release, *, directory=None, envfile=None, extra=None):
    config = json.loads(docker.compose(release, "config", "--format", "json", directory=directory, envfile=envfile, extra=extra))
    services = config["services"]
    if set(services) - set(SERVICES):
        raise OperationError("EXTRA_SERVICES", "Manage only the four supported Banira services")
    app, worker, resources = (services[service] for service in SERVICES[:3])
    resource_mounts = resources["volumes"]
    if (len(resource_mounts) != 1 or not resource_mounts[0]["read_only"]
            or resource_mounts[0].get("volume", {}).get("subpath") != "homeworks/public"
            or "BANIRA_SECRET_KEY" in resources["environment"]
            or set(app["networks"]) & set(resources["networks"])
            or not config["networks"]["resources"].get("internal")
            or resources.get("user") != "10002:10001" or worker.get("user") != "10001:10001"):
        raise OperationError("RESOURCE_BOUNDARY_CHANGED", "The Compose resource isolation does not match the supported deployment")
    for service in (app, worker, resources):
        mounts = service.get("volumes", ())
        if any(mount["target"] in ("/var/run/docker.sock", "/run/docker.sock") for mount in mounts):
            raise OperationError("DOCKER_SOCKET_MOUNTED")
        if service.get("privileged"):
            raise OperationError("PRIVILEGED_SERVICE")
    if release["mode"] == "image" and (any(service.get("build") for service in (app, worker, resources))
            or any(service["image"] != docker.image(release) for service in (app, worker, resources))):
        raise OperationError("MIXED_IMAGES")
    origins = {key: app["environment"][f"BANIRA_{key.upper()}_ORIGIN"] for key in ("app", "resource")}
    if any(not uri.startswith("https://") or hostname(uri[8:]) != uri[8:] for uri in origins.values()) or origins["app"] == origins["resource"]:
        raise OperationError("INVALID_ORIGINS")
    data = config["volumes"]
    volumes = {name: data[name]["name"] for name in FIXED_VOLUME}
    database = "postgresql" if app["environment"].get("BANIRA_DATABASE_URL") else "sqlite"
    return {"origins": origins, "volumes": volumes, "database": database}


def start(docker, release, *, include_caddy=True, staged=False):
    option = "--no-build" if staged or release["mode"] == "image" else "--build"
    services = () if include_caddy else SERVICES[:3]
    docker.compose(release, "up", "-d", option, "--wait", "--wait-timeout", "180", *services, timeout=1200)


def release_identity(manifest, arch, database, pg_major=None, local=False):
    variant = "base" if database == "sqlite" else f"pg{pg_major}"
    images = manifest["images"]
    if not local and not images:
        raise OperationError("NO_IMAGES", "This release requires the local archive build path", exit_code=3)
    metadata = None if local else (images["base"] if variant == "base" else images["postgres"].get(str(pg_major)))
    if not local and (not metadata or arch not in metadata["platforms"]):
        raise OperationError("VARIANT_UNSUPPORTED", "Use the local build with matching PostgreSQL client tools", exit_code=3)
    return {"version": manifest["version"], "schema": manifest["schemaRevision"],
            "mode": "archive" if local else "image", "digest": metadata["digest"] if metadata else None,
            "archiveDigest": manifest["archive"]["sha256"], "variant": variant}


def site_layer(instance):
    services = {name: {"env_file": [{"path": str(instance.config / ".env.app"), "required": False}]}
                for name in SERVICES[:2]}
    caddy = instance.config / "compose.Caddyfile"
    if caddy.is_file():
        services["caddy"] = {"volumes": [{"type": "bind", "source": str(caddy),
                                         "target": "/etc/caddy/Caddyfile", "read_only": True}]}
    atomic_json(instance.config / "compose.site.yaml", {"services": services})


def stage(instance, docker, manifest, release, provider, *, offline=None, offline_images=False):
    target = instance.releases / release["version"]
    if offline is not None:
        provider.archive(manifest, instance.cache / archive_name(release["version"]), offline)
    if target.is_dir():
        stored = instance.release(release["version"])
        if stored != release:
            raise OperationError("STAGED_SOURCE_CHANGED")
    else:
        archive = Path(offline) if offline else provider.archive(manifest, instance.cache / archive_name(release["version"]))
        with TemporaryDirectory(dir=instance.releases) as temporary:
            unpacked = unpack_archive(archive, Path(temporary), release["version"])
            deploy = unpacked / "deploy"
            # An offline historical archive can use the original build topology.
            if release["mode"] == "archive":
                image = docker.image(release)
                atomic_write(deploy / "compose.local.yaml", (
                    "services:\n" + "".join(f"  {key}:\n    image: {image}\n" for key in SERVICES[:3])
                ).encode())
            unpacked.replace(target)
        instance.record(release)
    site_layer(instance)
    if release["mode"] == "image":
        if offline_images:
            docker.run("image", "inspect", docker.image(release))
        else:
            docker.pull(docker.image(release))
    return inspect_contract(docker, release)


def prepare_archive(docker, release, pg_major, offline=False):
    if release["mode"] == "archive":
        if offline:
            docker.run("image", "inspect", docker.image(release))
        else:
            args = ("--build-arg", f"POSTGRES_CLIENT_MAJOR={pg_major}") if pg_major else ()
            docker.compose(release, "build", *args, "app", timeout=1500)
    caddy = json.loads(docker.compose(release, "config", "--format", "json"))["services"]["caddy"]["image"]
    if offline:
        docker.run("image", "inspect", caddy)
    else:
        docker.pull(caddy)


def backup_verify(path, database):
    with ZipFile(path) as archive:
        manifest = archive.getinfo("manifest.json")
        if manifest.file_size > 16 * 1024**2:
            raise OperationError("BACKUP_MANIFEST")
        data = json.loads(archive.read(manifest))
        if data.get("format") != 1 or not isinstance(data.get("files"), list):
            raise OperationError("BACKUP_MANIFEST")
        found = set()
        import hashlib

        for entry in data["files"]:
            name = entry["path"]
            if (name in found or not re.fullmatch(r"db\.(?:sqlite3|pgdump)|avatars/[a-f0-9]{32}\.webp|"
                    r"homeworks/public/[a-f0-9]{32}/[^\\:]+", name)
                    or any(part in {"", ".", ".."} for part in name.split("/"))):
                raise OperationError("BACKUP_PATH")
            found.add(name)
            info = archive.getinfo(name)
            if info.file_size != entry["size"]:
                raise OperationError("BACKUP_LENGTH")
            with archive.open(info) as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() != entry["sha256"]:
                    raise OperationError("BACKUP_HASH")
        if DATABASE_FILES[database] not in found or len(archive.namelist()) != len(found) + 1 or set(archive.namelist()) != found | {"manifest.json"}:
            raise OperationError("BACKUP_CONTENTS")


def backup(instance, docker, release, database, *, directory=None, envfile=None, output=None):
    identity = datetime_id()
    saved = instance.backups / (identity + ".zip")
    try:
        fd = os.open(saved, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as stream:
            docker.compose(release, "run", "--rm", "--no-deps", "-T", "app", "/bin/sh", "-ec",
                           "umask 077; python /opt/banira/scripts/manage.py backup /tmp/banira-backup.zip >&2; "
                           "cat /tmp/banira-backup.zip", directory=directory, envfile=envfile, stdout=stream, timeout=3900)
            stream.flush()
            os.fsync(stream.fileno())
        backup_verify(saved, database)
    except Exception:
        saved.unlink(missing_ok=True)
        raise
    record = {"schemaVersion": 1, "id": identity, "createdAt": utc(), "version": release["version"],
              "database": database, "schema": release["schema"], "sha256": package_sha(saved), "size": saved.stat().st_size}
    atomic_json(instance.backups / (identity + ".json"), record)
    if output:
        with saved.open("rb") as content, os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
            shutil.copyfileobj(content, out)
    return record


def datetime_id():
    return utc().replace(":", "").replace("-", "") + "-" + secrets.token_hex(6)


def read_probe(docker, release):
    return docker.app(release, PROBE)


def tls_check(instance, origins):
    custom = instance.config / "ca.pem"
    context = ssl.create_default_context(cafile=str(custom) if custom.is_file() else None)
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context))
    for service, path in (("app", "/api/v1/health"), ("resource", "/sdk/banira.js")):
        with opener.open(Request(origins[service] + path, headers={"User-Agent": "Banira-Deployment/1"}),
                         timeout=8) as response:
            if response.url != origins[service] + path:
                raise OperationError("REDIRECTED_ORIGIN")
            if service == "app":
                if json.loads(response.read(4096)) != {"status": "ok"}:
                    raise OperationError("APP_HEALTH_FAILED")
            elif ("BANIRA_PARENT_ORIGIN__=" + json.dumps(origins["app"])).encode() not in response.read(2 * 1024**2):
                raise OperationError("RESOURCE_ORIGIN_MISMATCH")


def status(instance, docker, release, settings):
    services = docker.services(release)
    runtime = None
    worker = None
    if any(s["Service"] == "app" and s["State"] == "running" for s in services):
        try:
            runtime = read_probe(docker, release)
        except (OperationError, ValueError):
            pass
    if any(s["Service"] == "worker" and s["State"] == "running" for s in services):
        try:
            worker = json.loads(docker.compose(release, "exec", "-T", "worker", *MANAGE, "worker", "status"))
        except (OperationError, ValueError):
            pass
    app_images = {service["Image"] for service in services if service["Service"] in SERVICES[:3] and service["State"] == "running"}
    running_digest = release["digest"] if release["digest"] and app_images == {docker.image(release)} else None
    return {"schemaVersion": 1, "instanceId": settings["instanceId"], "mode": release["mode"],
            "desiredVersion": release["version"], "runningVersion": runtime["version"] if runtime else None,
            "schema": runtime["schema"] if runtime else None, "runtime": runtime, "worker": worker,
            "services": services, "digest": release["digest"], "runningDigest": running_digest, "transaction": read_journal(instance)}


def doctor(instance, docker, release, settings):
    result = status(instance, docker, release, settings)
    checks = {}
    for label, action in {
        "docker": lambda: docker.preflight({}),
        "disk": lambda: docker.doctor_space(512 * 1024**2),
        "dns": lambda: {key: len(socket.getaddrinfo(uri[8:], 443)) for key, uri in settings["origins"].items()},
        "tls": lambda: tls_check(instance, settings["origins"]),
        "volumes": lambda: set(settings["volumes"].values()) <= docker.volumes() or False,
        "data": lambda: docker.compose(release, "exec", "-T", "app", *MANAGE, "check-data"),
        "python": lambda: bool(result["runtime"] and result["runtime"]["sandbox"]),
        "worker": lambda: bool(result["worker"] and result["worker"].get("lastHeartbeatAt")),
        "postgres": lambda: bool(result["runtime"] and result["runtime"]["matchingClient"]),
        "backup": lambda: backup_health(instance, settings),
    }.items():
        try:
            checks[label] = {"ok": action() is not False}
        except (OSError, OperationError, ValueError):
            checks[label] = {"ok": False}
    result["checks"] = checks
    result["ok"] = all(item["ok"] for item in checks.values())
    return result


def backup_health(instance, settings):
    policy = settings.get("backupPolicy") or {}
    free = shutil.disk_usage(instance.backups).free
    minimum = int(policy.get("minimumFreeBytes", 2 * 1024**3))
    if free < minimum:
        return False
    age_days = int(policy.get("warnAfterDays", 30))
    stamps = [path.stat().st_mtime for path in instance.backups.glob("*.json") if path.with_suffix(".zip").is_file()]
    return not stamps or max(stamps) >= time() - age_days * 86400


def prune_backups(instance, release, settings, days, *, apply):
    """Remove only verified, aged snapshots, retaining the essentials for recovery."""
    days = days if days is not None else int((settings.get("backupPolicy") or {}).get("retainDays", 90))
    if not 1 <= days <= 3650:
        raise OperationError("INVALID_RETENTION", exit_code=3)
    valid = []
    for path in instance.backups.glob("*.json"):
        if not matches(path.stem, BACKUP_ID) or path.is_symlink():
            continue
        archive = path.with_suffix(".zip")
        if not archive.is_file() or archive.is_symlink():
            continue
        metadata = read_json(path)
        if (metadata["id"] != path.stem or metadata["database"] != settings["database"]
                or metadata["size"] != archive.stat().st_size or metadata["sha256"] != package_sha(archive)):
            continue
        stamp = datetime.fromisoformat(metadata["createdAt"])
        if stamp.tzinfo is not None:
            valid.append((stamp, path, metadata["version"]))
    valid.sort(reverse=True)
    journal = read_journal(instance)
    protected = {journal.get("backupId"), journal.get("beforeRestoreBackup")}
    if valid:
        protected.add(valid[0][1].stem)
    successful = [record for file in instance.history.glob("*.json") if (record := read_json(file)).get("phase") == "SUCCEEDED"]
    previous = max(successful, key=lambda record: record["updatedAt"], default={}).get("oldVersion")
    for version in {release["version"], previous}:
        newest = next((path for _, path, recorded in valid if recorded == version), None)
        if newest:
            protected.add(newest.stem)
    threshold = datetime.now(UTC) - timedelta(days=days)
    expired = [path for stamp, path, _ in valid if stamp < threshold and path.stem not in protected]
    if apply:
        for path in expired:
            path.with_suffix(".zip").unlink()
            path.unlink()
        sync_directory(instance.backups)
    return {"retentionDays": days, "applied": apply, "eligible": [path.stem for path in expired]}


def adopt(instance, options):
    old = instance.root / "deploy"
    if not (old / "compose.yaml").is_file() or not (old / ".env").is_file() or instance.settings.exists():
        raise OperationError("LEGACY_LAYOUT_REQUIRED", "Expected an existing, unmanaged deploy/ directory", exit_code=3)
    version = (instance.root / "release-version").read_text(encoding="ascii").strip()
    version_key(version)
    docker = Docker(instance, options.project)
    release = {"version": version, "mode": "legacy", "digest": None, "schema": None, "variant": None}
    with instance.locked(options.project):
        expected = inspect_contract(docker, release, directory=old, envfile=old / ".env")
        if not set(expected["volumes"].values()) <= docker.volumes():
            raise OperationError("LEGACY_VOLUME_MISSING", exit_code=3)
        ids = docker.container_ids()
        if not ids:
            raise OperationError("LEGACY_NOT_RUNNING", "Start the existing instance for adoption checks", exit_code=3)
        labels = json.loads(docker.run("inspect", "--format", "{{json .Config.Labels}}", ids[0]))
        if Path(labels.get("com.docker.compose.project.working_dir", "/")).resolve() != old:
            raise OperationError("OTHER_INSTANCE", "These containers belong to another deployment directory", exit_code=3)
        info = docker.app(release, PROBE, directory=old, envfile=old / ".env")
        if info["version"] not in (None, version) or not info["matchingClient"] or not info["schema"]:
            raise OperationError("LEGACY_VERSION_OR_CLIENT", exit_code=3)
        release.update(schema=info["schema"], variant="base" if not info["postgresMajor"] else f"pg{info['postgresMajor']}")
        summary = {"schemaVersion": 1, "version": version, "schema": info["schema"], **expected}
        if options.dry_run:
            return summary
        app_id = docker.compose(release, "ps", "-q", "app", directory=old, envfile=old / ".env").decode().strip()
        running_image = docker.run("inspect", "--format", "{{.Image}}", app_id).decode().strip()
        release["legacyImage"] = f"banira-legacy-{options.project}:{version}"
        docker.run("image", "tag", running_image, release["legacyImage"])
        instance.initialize()
        backup(instance, docker, {key: value for key, value in release.items() if key != "legacyImage"},
               info["database"], directory=old, envfile=old / ".env")
        target = instance.releases / version
        with TemporaryDirectory(dir=instance.releases) as scratch:
            incoming = Path(scratch, version)
            incoming.mkdir()
            for entry in ("backend", "deploy", "frontend", "sdk", "scripts", "runtime", "specifications", "release-version"):
                source_path = instance.root / entry
                if source_path.is_dir():
                    shutil.copytree(source_path, incoming / entry, ignore=shutil.ignore_patterns(".venv", "node_modules", "__pycache__"))
                elif source_path.is_file():
                    shutil.copy2(source_path, incoming / entry)
            atomic_write(incoming / "deploy/compose.local.yaml", (
                "services:\n" + "".join(f"  {name}:\n    image: {release['legacyImage']}\n" for name in SERVICES[:3])
            ).encode())
            incoming.replace(target)
        for name in (".env", ".env.app", "compose.Caddyfile"):
            if (old / name).is_file():
                atomic_write(instance.config / name, (old / name).read_bytes())
        site_layer(instance)
        instance.record(release)
        instance.switch(version)
        instance.install_cli()
        atomic_json(instance.settings, {"instanceId": secrets.token_hex(16), "project": options.project,
                    "requireAttestation": options.require_attestation, "legacyDirectory": str(old),
                    "postgresMajor": info["postgresMajor"], **expected})
        return summary


def install(instance, options):
    with instance.locked(options.project):
        if instance.settings.exists() or (instance.root / "deploy/compose.yaml").exists():
            raise OperationError("INSTANCE_EXISTS", "Use banira adopt or the update command")
        docker = Docker(instance, options.project)
        if docker.container_ids() or set(f"{options.project}_{item}" for item in FIXED_VOLUME) & docker.volumes():
            raise OperationError("COMPOSE_PROJECT_EXISTS")
        first, second = hostname(options.app_host), hostname(options.resource_host)
        if first == second:
            raise OperationError("SAME_ORIGIN", exit_code=3)
        provider = source(options)
        if options.archive and not options.manifest:
            if options.require_attestation:
                raise OperationError("ATTESTED_MANIFEST_REQUIRED", exit_code=3)
            manifest = baseline()
            if options.version and options.version != manifest["version"]:
                raise OperationError("OFFLINE_MANIFEST_REQUIRED")
        else:
            manifest = provider.manifest(options.version, offline=options.manifest, proof=options.proof)
        arch = docker.preflight(manifest)
        instance.initialize()
        if not instance.envfile.exists():
            configuration = env_text(BANIRA_APP_HOST=first, BANIRA_RESOURCE_HOST=second,
                                     BANIRA_SECRET_KEY=secrets.token_hex(32), BANIRA_RESOURCE_KEY=secrets.token_hex(32))
            if options.env_file:
                extra = options.env_file.read_bytes()
                if len(extra) > 65536 or any(re.match(rb"\s*(?:export\s+)?BANIRA_(?:APP_HOST|RESOURCE_HOST|SECRET_KEY|RESOURCE_KEY)\s*=", line)
                                              for line in extra.splitlines()):
                    raise OperationError("INVALID_ENV")
                configuration += extra + b"\n"
            atomic_write(instance.envfile, configuration)
        pg = options.pg_major
        release = release_identity(manifest, arch, "postgresql" if pg else "sqlite", pg,
                                   local=options.local_build or manifest["images"] is None)
        expected = stage(instance, docker, manifest, release, provider, offline=options.archive,
                         offline_images=options.offline)
        if bool(pg) != (expected["database"] == "postgresql"):
            raise OperationError("DATABASE_VARIANT", "Use --pg-major for the configured PostgreSQL server")
        instance.record(release)
        instance.switch(release["version"])
        instance.install_cli()
        settings = {"instanceId": secrets.token_hex(16), "project": options.project,
                    "requireAttestation": options.require_attestation, "postgresMajor": pg, **expected}
        atomic_json(instance.settings, settings)
        from .transaction import prepare_gate

        prepare_gate(instance)
        prepare_archive(docker, release, pg, options.offline)
        start(docker, release, staged=True)
        actual = read_probe(docker, release)
        if not actual["matchingClient"] or (pg is not None and actual["postgresMajor"] != pg):
            raise OperationError("DATABASE_VARIANT", "The PostgreSQL client and configured server major must match")
        if options.teacher:
            if not sys.stdin.isatty():
                raise OperationError("INTERACTIVE_TEACHER_REQUIRED")
            docker.compose(release, "exec", "app", *MANAGE, "teacher", "create", "--", options.teacher, interactive=True, timeout=900)
        return status(instance, docker, release, settings)


_SECRET_URL = re.compile(r"([a-z][a-z0-9+.-]*://)[^ /@]+@", re.IGNORECASE)
_SECRET_PARAMETER = re.compile(r"(?i)(password|secret|token|key|authorization)(\s*[:=]\s*)([^\s,;]+)")


def sanitized_logs(instance, docker, release, service):
    if service == "updater":
        return json.dumps(read_journal(instance), ensure_ascii=False)
    command = ("logs", "--no-color", "--tail", "120") + ((service,) if service else ())
    text = docker.compose(release, *command).decode(errors="replace")
    for file in (instance.envfile, instance.config / ".env.app"):
        if file.is_file():
            for line in file.read_text().splitlines():
                name, separator, value = line.partition("=")
                value = value.strip().strip(chr(39) + chr(34))
                if separator and value and re.search(r"PASSWORD|KEY|TOKEN|SECRET|_URL", name, re.I):
                    text = text.replace(value, "[redacted]")
    text = _SECRET_URL.sub(r"\1[redacted]@", text)
    text = _SECRET_PARAMETER.sub(r"\1\2[redacted]", text)
    return text


def read_journal(instance):
    return read_json(instance.journal) if instance.journal.is_file() else {"phase": "IDLE"}
