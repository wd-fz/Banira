"""Version and artifact contract shared by publishing and the deployment client."""

import hashlib
import json
import re
import tarfile
from datetime import datetime
from pathlib import Path, PurePosixPath

REPOSITORY = "wd-fz/Banira"
IMAGE = "ghcr.io/wd-fz/banira"
MANIFEST = "release-manifest.json"
ARCHITECTURES = ("amd64", "arm64")
MIN_DOCKER = "26.0.0"
MIN_COMPOSE = "2.40.3"
BASELINE = "v0.2.0"
BASELINE_COMMIT = "87d96031b6ec9a99d94893390c00e1082b63c413bfd17c4f2a28eb5bb4224e2c"
BASELINE_SCHEMA = "92530ab46fa1"
BASELINE_SHA256 = "42525c2f942a626708180c203fef0b2ec922ac271f58051ad12f0dd91f5dd0e0"
VERSION = r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
TOOL_VERSION = r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
DIGEST = r"sha256:[a-f0-9]{64}"
MAX_MANIFEST = 65_536
MAX_ARCHIVE = 512 * 1024**2
MAX_EXPANDED = 2 * 1024**3


class InvalidRelease(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InvalidRelease(message)


def matches(value, pattern, limit=128):
    return isinstance(value, str) and len(value) <= limit and re.fullmatch(pattern, value) is not None


def version_key(tag):
    require(matches(tag, VERSION, 80), "Invalid release tag")
    major, minor, patch, suffix = re.fullmatch(VERSION, tag).groups()
    identifiers = []
    for part in suffix.split(".") if suffix else ():
        if part.isdecimal():
            require(part == "0" or not part.startswith("0"), "Invalid numeric prerelease identifier")
            identifiers.append((0, int(part)))
        else:
            identifiers.append((1, part))
    return int(major), int(minor), int(patch), suffix is None, tuple(identifiers)


def archive_name(tag):
    version_key(tag)
    return f"banira-{tag}.tar.gz"


def object_fields(value, names):
    require(isinstance(value, dict) and set(value) == set(names.split()), "Unexpected manifest fields")


def package_sha(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def archive_descriptor(path):
    path = Path(path)
    return {"name": path.name, "sha256": package_sha(path), "size": path.stat().st_size}


def validate_image(value):
    object_fields(value, "digest platforms")
    require(matches(value["digest"], DIGEST), "Invalid image index digest")
    platforms = value["platforms"]
    require(isinstance(platforms, dict) and set(platforms) == set(ARCHITECTURES), "Invalid image platforms")
    require(all(matches(item, DIGEST) for item in platforms.values()), "Invalid platform digest")


def validate(value, *, require_images=False):
    object_fields(value, "schemaVersion version sourceCommit channel publishedAt schemaRevision archive images "
                         "minDockerEngine minComposeVersion cliProtocol agentProtocol upgrade")
    require(type(value["schemaVersion"]) is int and value["schemaVersion"] == 1, "Unknown manifest schema")
    tag = value["version"]
    stable = version_key(tag)[3]
    require(value["channel"] == ("stable" if stable else "prerelease"), "Release channel does not match the tag")
    require(matches(value["sourceCommit"], r"[a-f0-9]{40}(?:[a-f0-9]{24})?"), "Invalid source commit")
    require(matches(value["schemaRevision"], r"[a-f0-9]{12,32}"), "Invalid Alembic revision")
    stamp = value["publishedAt"]
    require(matches(stamp, r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"), "Invalid UTC timestamp")
    try:
        datetime.fromisoformat(stamp)
    except ValueError:
        raise InvalidRelease("Invalid UTC timestamp") from None
    archive = value["archive"]
    object_fields(archive, "name sha256 size")
    require(archive["name"] == archive_name(tag), "Unexpected archive name")
    require(matches(archive["sha256"], r"[a-f0-9]{64}"), "Invalid archive digest")
    require(type(archive["size"]) is int and 0 < archive["size"] <= MAX_ARCHIVE, "Invalid archive size")
    for name in ("minDockerEngine", "minComposeVersion"):
        require(matches(value[name], TOOL_VERSION, 24), "Invalid tool version")
    for name in ("cliProtocol", "agentProtocol"):
        require(type(value[name]) is int and value[name] == 1, "Unsupported host protocol")
    upgrade = value["upgrade"]
    object_fields(upgrade, "minimumVersion manualMigration rollback")
    require(version_key(upgrade["minimumVersion"]) <= version_key(tag), "Invalid upgrade boundary")
    require(type(upgrade["manualMigration"]) is bool and upgrade["rollback"] == "verified-backup", "Invalid recovery policy")
    images = value["images"]
    if images is None:
        require(not require_images, "Release has no verified images")
    else:
        # Read the base image from historical signed v1 manifests only.
        if isinstance(images, dict) and version_key(tag)[:3] < (0, 7, 0):
            images = {key: item for key, item in images.items() if key != "postgres"}
            value = {**value, "images": images}
        object_fields(images, "repository base")
        require(images["repository"] == IMAGE, "Untrusted image repository")
        validate_image(images["base"])
    return value


def unique_object(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, "Duplicate JSON key")
        data[key] = value
    return data


def load(raw, **options):
    require(len(raw) <= MAX_MANIFEST, "Manifest exceeds size limit")
    try:
        data = json.loads(raw, object_pairs_hook=unique_object)
    except (UnicodeError, ValueError, RecursionError) as error:
        raise InvalidRelease("Invalid manifest JSON") from error
    return validate(data, **options)


def verify_archive(path, manifest):
    path = Path(path)
    expected = manifest["archive"]
    require(path.stat().st_size == expected["size"] and package_sha(path) == expected["sha256"],
            "Archive length or SHA-256 mismatch")


def unpack_archive(path, destination, tag):
    """Extract a verified bundle into a newly created, private directory."""
    prefix = f"banira-{tag}"
    seen = set()
    expanded = 0
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            parts = PurePosixPath(member.name).parts
            require(parts and parts[0] == prefix and ".." not in parts
                    and (member.isdir() or member.isfile()) and member.name not in seen,
                    "Unexpected bundle member")
            seen.add(member.name)
            expanded += member.size
            require(len(seen) <= 20_000 and expanded <= MAX_EXPANDED, "Expanded bundle exceeds limit")
            archive.extract(member, destination, filter="data", set_attrs=False)
    directory = destination / prefix
    require((directory / "release-version").read_text(encoding="ascii").strip() == tag, "Bundle version mismatch")
    return directory


def make_manifest(tag, commit, timestamp, schema, path, images=None):
    return validate({
        "schemaVersion": 1, "version": tag, "sourceCommit": commit,
        "channel": "stable" if version_key(tag)[3] else "prerelease",
        "publishedAt": timestamp, "schemaRevision": schema, "archive": archive_descriptor(path),
        "images": images, "minDockerEngine": MIN_DOCKER, "minComposeVersion": MIN_COMPOSE,
        "cliProtocol": 1, "agentProtocol": 1,
        "upgrade": {"minimumVersion": min((tag, BASELINE), key=version_key),
                    "manualMigration": False, "rollback": "verified-backup"},
    })
