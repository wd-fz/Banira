"""The banira command-line interface."""

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.error import URLError
from zipfile import BadZipFile

from .host import SERVICES, Docker, Instance, OperationError
from .manifest import InvalidRelease, version_key
from .operations import adopt, backup, doctor, install, sanitized_logs, source, start, status
from .transaction import assert_idle, recover_from_backup, resume, update


def arguments():
    parser = argparse.ArgumentParser(prog="banira", description="Maintain a Banira Docker Compose instance")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--json", action="store_true", help="Print a versioned JSON response")
    parser.add_argument("--require-attestation", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, help_text):
        child = commands.add_parser(name, help=help_text)
        child.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        return child

    def release_args(child):
        child.add_argument("--version")
        child.add_argument("--manifest", type=Path)
        child.add_argument("--archive", type=Path)
        child.add_argument("--proof", type=Path, help="GitHub attestation bundle for an offline manifest")
        child.add_argument("--local-build", action="store_true", help="Use the archive and local Docker build")
        child.add_argument("--offline", action="store_true", help="Use a local manifest, archive and available Docker images")

    new = command("install", "Install a new instance")
    release_args(new)
    new.add_argument("--app-host", required=True)
    new.add_argument("--resource-host", required=True)
    new.add_argument("--project", default="banira")
    new.add_argument("--pg-major", type=int)
    new.add_argument("--env-file", type=Path, help="Optional host database settings in Compose dotenv format")
    new.add_argument("--teacher", help="Create a teacher interactively once healthy")
    old = command("adopt", "Adopt a legacy release without replacing its data")
    old.add_argument("--dry-run", action="store_true")
    old.add_argument("--project", default="banira")
    check = command("check-update", "Check the published channel")
    check.add_argument("--channel", choices=("stable", "prerelease"), default="stable")
    command("status", "Report running and desired state")
    command("doctor", "Check origins, Docker, database and worker health")
    command("backup", "Create and verify a database and attachment backup").add_argument("--output", type=Path)
    command("logs", "Read recent redacted logs").add_argument("service", choices=(*SERVICES, "updater"), nargs="?")
    restart = command("restart", "Restart the stack or a fixed service")
    restart.add_argument("service", choices=SERVICES, nargs="?")
    restart.add_argument("--yes", action="store_true")
    change = command("update", "Verify, back up, migrate and switch releases")
    release_args(change)
    change.add_argument("--channel", choices=("stable", "prerelease"), default="stable")
    change.add_argument("--dry-run", action="store_true")
    change.add_argument("--yes", action="store_true")
    command("resume", "Reconcile an interrupted operation with running services and database schema")
    for action in ("restore", "rollback"):
        restore = command(action, "Verify a backup independently, or explicitly switch to the restored snapshot")
        restore.add_argument("--backup", required=True)
        restore.add_argument("--postgres-target", type=Path)
        restore.add_argument("--apply", action="store_true")
        restore.add_argument("--yes", action="store_true")
        restore.add_argument("--retain-unhealthy", action="store_true",
                             help="During manual recovery, retain failed volumes/database when a fresh backup is impossible")
    account = command("create-admin", "Create an administrator interactively")
    account.add_argument("username")
    return parser


def confirm(prompt, approved):
    if approved:
        return
    if not sys.stdin.isatty() or input(prompt + " [y/N] ").lower().strip() != "y":
        raise OperationError("CONFIRMATION_REQUIRED", "Explicit confirmation is required", exit_code=3)


def check_update(instance, settings, release, options):
    candidate = source(options, settings).manifest(channel=options.channel)
    is_new = version_key(candidate["version"]) > version_key(release["version"])
    variant = release["variant"]
    images = candidate["images"]
    image = None if not images else (
        images["base"] if variant == "base" else images["postgres"].get(variant[2:]))
    return {"schemaVersion": 1, "current": release["version"], "currentDigest": release["digest"], "available": is_new,
            "candidate": candidate["version"] if is_new else None, "candidateDigest": image["digest"] if image else None,
            "channel": options.channel}


def execute(instance, options):
    if getattr(options, "offline", False) and not (options.archive and options.manifest):
        raise OperationError("OFFLINE_BUNDLE_REQUIRED", "Provide --archive and --manifest for offline mode", exit_code=3)
    if options.command == "install":
        return install(instance, options), 0
    if options.command == "adopt":
        return adopt(instance, options), 0
    settings = instance.settings_value()
    release = instance.release()
    docker = Docker(instance, settings["project"])
    if options.command == "status":
        return status(instance, docker, release, settings), 0
    if options.command == "doctor":
        result = doctor(instance, docker, release, settings)
        return result, 0 if result["ok"] else 3
    if options.command == "check-update":
        result = check_update(instance, settings, release, options)
        return result, 0 if result["available"] else 2
    if options.command == "logs":
        return sanitized_logs(instance, docker, release, options.service), 0
    with instance.locked(settings["project"]):
        settings = instance.settings_value()
        release = instance.release()
        if options.command == "resume":
            return resume(instance, docker, settings)
        if options.command in {"restore", "rollback"}:
            if options.apply:
                confirm("Switch to verified restored data? Changes made after this backup will be absent.", options.yes)
            return recover_from_backup(instance, docker, release, settings, options)
        assert_idle(instance)
        if options.command == "update":
            if not options.dry_run:
                confirm("Start the update and enter a maintenance window after verification?", options.yes)
            return update(instance, docker, release, settings, options)
        if options.command == "create-admin":
            if not sys.stdin.isatty():
                raise OperationError("INTERACTIVE_ADMIN_REQUIRED", exit_code=3)
            from .operations import MANAGE

            docker.compose(release, "exec", "app", *MANAGE, "admin", "create", "--", options.username,
                           interactive=True, timeout=900)
            return {"ok": True}, 0
        if options.command == "restart":
            confirm("Restart the selected Banira services?", options.yes)
            if options.service is None:
                start(docker, release, staged=True)
            else:
                docker.compose(release, "restart", options.service)
            return status(instance, docker, release, settings), 0
        return backup(instance, docker, release, settings["database"], output=options.output), 0


def main(argv=None, default_root=None):
    os.umask(0o077)
    options = arguments().parse_args(argv)
    instance = Instance(options.root or default_root or Path.home() / "banira")
    try:
        result, code = execute(instance, options)
    except OperationError as error:
        result, code = {"schemaVersion": 1, "ok": False, "errorCode": error.code, "message": str(error)}, error.exit_code
    except (InvalidRelease, URLError, OSError, BadZipFile, ValueError, KeyError):
        result, code = {"schemaVersion": 1, "ok": False, "errorCode": "PREFLIGHT_OR_IO",
                        "message": "Release, deployment configuration or storage could not be verified."}, 3
    if isinstance(result, dict):
        result.setdefault("schemaVersion", 1)
    if isinstance(result, dict) or options.json:
        print(json.dumps(result, ensure_ascii=False, indent=None if options.json else 2))
    else:
        print(result)
    return code
