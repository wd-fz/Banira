"""Host-side filesystem and Docker interfaces."""

import fcntl
import json
import os
import re
import secrets
import shutil
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .manifest import IMAGE, MIN_COMPOSE, MIN_DOCKER, matches, version_key

SERVICES = ("app", "worker", "resources", "caddy")


class OperationError(RuntimeError):
    def __init__(self, code, message=None, *, exit_code=4):
        self.code = code
        self.exit_code = exit_code
        super().__init__(message or code)


def utc():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, content):
    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, prefix=".write-", delete=False) as pending:
        staging = Path(pending.name)
        try:
            pending.write(content)
            pending.flush()
            os.fsync(pending.fileno())
            staging.replace(path)
            sync_directory(path.parent)
        finally:
            staging.unlink(missing_ok=True)


def atomic_json(path, value):
    atomic_write(path, (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode())


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def env_text(**values):
    for value in values.values():
        if not isinstance(value, str) or any(char in value for char in "\n\r\0'"):
            raise OperationError("INVALID_CONFIG", "Configuration fields cannot contain line breaks or quotes")
    return "".join(f"{key}='{value}'\n" for key, value in values.items()).encode()


def hostname(value):
    value = value.lower().rstrip(".")
    label = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if not matches(value, f"(?:{label}\\.)+{label}", 253) or not re.search("[a-z]", value.rsplit(".", 1)[1]):
        raise OperationError("INVALID_DOMAIN", "Use a DNS hostname without a scheme, port or path", exit_code=3)
    return value


class Instance:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.config = self.root / "config"
        self.state = self.root / "state"
        self.releases = self.root / "releases"
        self.backups = self.root / "backups"
        self.cache = self.root / "cache"
        self.bin = self.root / "bin"
        self.current = self.root / "current"
        self.settings = self.config / "instance.json"
        self.envfile = self.config / ".env"
        self.journal = self.state / "transaction.json"
        self.history = self.state / "operations"

    def initialize(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        for directory in (self.config, self.state, self.releases, self.backups, self.cache, self.bin, self.history):
            if directory.is_symlink():
                raise OperationError("UNSAFE_PATH")
            directory.mkdir(mode=0o700, exist_ok=True)

    def settings_value(self):
        try:
            data = read_json(self.settings)
            if (not matches(data["instanceId"], r"[0-9a-f]{32}") or not matches(data["project"], r"[a-z0-9][a-z0-9_-]*", 60)):
                raise ValueError
            if data.get("database") != "sqlite":
                raise OperationError("UNSUPPORTED_DATABASE", exit_code=3)
            return data
        except (OSError, ValueError, KeyError, TypeError):
            raise OperationError("NOT_MANAGED", "Run banira install or banira adopt for this instance", exit_code=3) from None

    def record(self, release):
        version_key(release["version"])
        atomic_json(self.state / f"{release['version']}.json", release)

    def release(self, tag=None):
        if tag is None:
            target = self.current.resolve(strict=True)
            if target.parent != self.releases:
                raise OperationError("INVALID_CURRENT")
            tag = target.name
        version_key(tag)
        record = read_json(self.state / f"{tag}.json")
        if record.get("variant") not in (None, "base"):
            raise OperationError("UNSUPPORTED_DATABASE", exit_code=3)
        return record

    def switch(self, tag):
        version_key(tag)
        if not (self.releases / tag / "deploy/compose.yaml").is_file():
            raise OperationError("RELEASE_NOT_STAGED")
        pending = self.root / (".current-" + secrets.token_hex(8))
        try:
            pending.symlink_to(Path("releases", tag), target_is_directory=True)
            pending.replace(self.current)
            sync_directory(self.root)
        finally:
            pending.unlink(missing_ok=True)

    @contextmanager
    def locked(self, project):
        if not matches(project, r"[a-z0-9][a-z0-9_-]*", 60):
            raise OperationError("INVALID_PROJECT", exit_code=3)
        # Compose project and daemon are a host-level resource, even when two paths target it.
        path = Path("/tmp", "banira-compose-" + project + ".lock")
        try:
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except OSError:
            raise OperationError("INSTANCE_LOCKED", "Cannot acquire this Compose project's host lock", exit_code=3) from None
        with os.fdopen(fd, "r+b") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise OperationError("INSTANCE_LOCKED", "Another operation owns this Compose project", exit_code=3) from None
            yield

    def install_cli(self, *, replace=False):
        here = Path(__file__).resolve().parent
        wrapper = self.bin / "banira"
        if wrapper.exists() and not replace:
            return
        versions = self.bin / "versions"
        versions.mkdir(mode=0o700, exist_ok=True)
        bundle = versions / secrets.token_hex(12)
        target = bundle / "lifecycle"
        target.mkdir(mode=0o700, parents=True)
        for path in here.glob("*.py"):
            atomic_write(target / path.name, path.read_bytes())
        protocol = here.parent / "banira_update_protocol.py"
        if not protocol.is_file():
            protocol = here.parent.parent / "backend/banira_update_protocol.py"
        atomic_write(bundle / protocol.name, protocol.read_bytes())
        entry = here.parent / "banira"
        if not entry.is_file():
            entry = here.parent / "tests/fixtures/v0.3.0-launcher.py"
        if not entry.is_file():
            entry = self.bin / "banira"
        pending = self.bin / (".runtime-" + bundle.name)
        pending.symlink_to(bundle.relative_to(self.bin), target_is_directory=True)
        pending.replace(self.bin / "runtime")
        sync_directory(self.bin)
        atomic_write(wrapper, entry.read_bytes())
        wrapper.chmod(0o700)


class Docker:
    def __init__(self, instance, project):
        if not matches(project, r"[a-z0-9][a-z0-9_-]*", 60):
            raise OperationError("INVALID_PROJECT")
        self.instance = instance
        self.project = project
        # The host selects Docker credentials/context. Banira settings come from the instance.
        self.process_env = {key: value for key, value in os.environ.items()
                            if not key.startswith(("BANIRA_", "COMPOSE_"))}
        self.process_env["COMPOSE_ANSI"] = "never"

    def run(self, *args, cwd=None, stdin=None, stdout=None, timeout=180, interactive=False, env=None):
        try:
            result = subprocess.run(["docker", *map(str, args)], cwd=cwd, env={**self.process_env, **(env or {})}, stdin=stdin,
                                    stdout=None if interactive else stdout or subprocess.PIPE,
                                    stderr=None if interactive else subprocess.PIPE, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise OperationError("DOCKER_UNAVAILABLE", "Docker is unavailable or the operation timed out") from None
        if result.returncode:
            raise OperationError("DOCKER_COMMAND_FAILED", "Docker operation failed. Use banira logs for service diagnostics.")
        return result.stdout

    def preflight(self, manifest):
        info = json.loads(self.run("version", "--format", "{{json .Server}}"))
        compose = self.run("compose", "version", "--short").decode().strip().lstrip("v")
        for selected, expected in [(info["Version"], manifest.get("minDockerEngine", MIN_DOCKER)),
                                   (compose, manifest.get("minComposeVersion", MIN_COMPOSE))]:
            number = re.match(r"^([0-9]+\.[0-9]+\.[0-9]+)", selected)
            if not number or version_key("v" + number[1]) < version_key("v" + expected):
                raise OperationError("TOOLS_TOO_OLD", f"Requires Docker {manifest.get('minDockerEngine', MIN_DOCKER)} and "
                                                       f"Compose {manifest.get('minComposeVersion', MIN_COMPOSE)}", exit_code=3)
        if info["Os"] != "linux" or info["Arch"] not in {"amd64", "arm64"}:
            raise OperationError("UNSUPPORTED_PLATFORM", exit_code=3)
        return info["Arch"]

    def container_ids(self):
        return self.run("ps", "-aq", "--filter", f"label=com.docker.compose.project={self.project}").decode().split()

    def volumes(self):
        return set(self.run("volume", "ls", "--format", "{{.Name}}").decode().splitlines())

    def image(self, release):
        if release["mode"] == "legacy":
            return release["legacyImage"]
        if release["mode"] == "archive":
            return f"banira-server:{release['version']}"
        return f"{IMAGE}@{release['digest']}"

    def compose(self, release, *args, directory=None, envfile=None, extra=None, **options):
        directory = directory or (self.instance.releases / release["version"] / "deploy")
        envfile = envfile or self.instance.envfile
        prefix = ["compose", "--project-name", self.project, "--project-directory", directory,
                  "--env-file", envfile, "-f", directory / "compose.yaml"]
        if release["mode"] != "legacy" or "legacyImage" in release:
            overlay = directory / ("compose.image.yaml" if release["mode"] == "image" else "compose.local.yaml")
            prefix.extend(("-f", overlay))
        custom = self.instance.config / "compose.host.yaml"
        if custom.is_file() and release["mode"] != "legacy":
            prefix.extend(("-f", custom))
        for layer in ("site", "maintenance", "storage", "agent"):
            managed = self.instance.config / f"compose.{layer}.yaml"
            if managed.is_file() and (layer in {"site", "storage"} or release["mode"] != "legacy"):
                prefix.extend(("-f", managed))
        if extra:
            prefix.extend(("-f", extra))
        env = {"BANIRA_DEPLOYMENT_MODE": release["mode"], "BANIRA_RESOLVED_DIGEST": release["digest"] or ""}
        if release["mode"] == "image":
            env["BANIRA_IMAGE"] = self.image(release)
        return self.run(*prefix, *args, env=env, **options)

    def services(self, release):
        output = self.compose(release, "ps", "-a", "--format", "json").decode().strip()
        records = json.loads(output) if output.startswith("[") else [json.loads(line) for line in output.splitlines()]
        return [{key: item.get(key) for key in ("Service", "State", "Health", "Image")}
                for item in records if item["Service"] in SERVICES]

    def app(self, release, source, *, run=False, **options):
        call = ("run", "--rm", "--no-deps", "-T", "app") if run else ("exec", "-T", "app")
        return json.loads(self.compose(release, *call, "python", "-c", source, **options))

    def pull(self, reference):
        self.run("pull", reference, timeout=900)

    def doctor_space(self, requested):
        size = shutil.disk_usage(self.instance.root)
        docker_root = self.run("info", "--format", "{{.DockerRootDir}}").decode().strip()
        disk = Path(docker_root)
        try:
            docker_free = shutil.disk_usage(disk).free
        except OSError:
            docker_free = None
        if size.free < requested or (docker_free is not None and docker_free < requested):
            raise OperationError("DISK_SPACE", "Insufficient space for the release and backup", exit_code=3)
        return {"hostFreeBytes": size.free, "dockerFreeBytes": docker_free}
