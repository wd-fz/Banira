"""Fetch only official release metadata and assets, or read an offline bundle."""

import json
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .manifest import (
    BASELINE, BASELINE_COMMIT, BASELINE_SCHEMA, BASELINE_SHA256, MANIFEST, MAX_ARCHIVE, MAX_MANIFEST,
    REPOSITORY, InvalidRelease, archive_name, load, require, validate, verify_archive, version_key,
)

API = f"https://api.github.com/repos/{REPOSITORY}/releases"
DOWNLOADS = f"https://github.com/{REPOSITORY}/releases/download"
ASSET_HOSTS = {"github.com", "api.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}


class OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        remote = urlsplit(newurl)
        require(remote.scheme == "https" and remote.netloc in ASSET_HOSTS, "Untrusted release redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit, target=None):
    request = Request(url, headers={"User-Agent": "Banira-Deployment/1", "Accept": "application/vnd.github+json"})
    with build_opener(OfficialRedirects).open(request, timeout=30) as response:
        if target is None:
            raw = response.read(limit + 1)
            require(len(raw) <= limit, "Release response exceeds size limit")
            return raw
        with target.open("xb") as output:
            available = limit
            while chunk := response.read(1024 * 1024):
                available -= len(chunk)
                require(available >= 0, "Release asset exceeds size limit")
                output.write(chunk)
    return None


def baseline():
    return validate({
        "schemaVersion": 1, "version": BASELINE, "sourceCommit": BASELINE_COMMIT, "channel": "stable",
        "publishedAt": "2026-12-06T12:09:36Z", "schemaRevision": BASELINE_SCHEMA,
        "archive": {"name": archive_name(BASELINE), "sha256": BASELINE_SHA256, "size": 24_944_524},
        "images": None, "minDockerEngine": "26.0.0", "minComposeVersion": "2.40.3",
        "cliProtocol": 1, "agentProtocol": 1,
        "upgrade": {"minimumVersion": BASELINE, "manualMigration": False, "rollback": "verified-backup"},
    })


class Source:
    def __init__(self, *, attestation=False):
        self.attestation = attestation

    def latest(self, channel="stable"):
        releases = json.loads(fetch(API + "?per_page=30", 2 * 1024**2))
        candidates = []
        for record in releases:
            tag = record.get("tag_name")
            try:
                key = version_key(tag)
            except InvalidRelease:
                continue
            if not record.get("draft") and (key[3] or channel == "prerelease"):
                candidates.append((key, tag))
        require(candidates, "No published Banira releases found")
        return max(candidates)[1]

    def notes(self, tag):
        version_key(tag)
        record = json.loads(fetch(f"{API}/tags/{tag}", 2 * 1024**2))
        require(record.get("tag_name") == tag and record.get("draft") is False, "Release is not published")
        value = record.get("body")
        return value[:4000] if isinstance(value, str) else ""

    def attest(self, path, tag, proof=None):
        if not self.attestation:
            return
        command = ["gh", "attestation", "verify", str(path), "--repo", REPOSITORY, "--signer-workflow",
                   f"{REPOSITORY}/.github/workflows/release.yml", "--source-ref", f"refs/tags/{tag}"]
        if proof:
            command.extend(("--bundle", str(proof)))
        try:
            verified = subprocess.run(command, timeout=75, capture_output=True)
        except (OSError, subprocess.TimeoutExpired):
            raise InvalidRelease("GitHub attestation verification unavailable") from None
        require(verified.returncode == 0, "GitHub release attestation did not verify")

    def manifest(self, tag=None, channel="stable", *, offline=None, proof=None):
        if offline:
            value = load(Path(offline).read_bytes())
            require(tag is None or tag == value["version"], "Offline manifest does not match requested version")
            self.attest(offline, value["version"], proof)
            return value
        tag = tag or self.latest(channel)
        version_key(tag)
        record = json.loads(fetch(f"{API}/tags/{tag}", 2 * 1024**2))
        require(record.get("tag_name") == tag and record.get("draft") is False
                and record.get("prerelease") == (not version_key(tag)[3]), "Release tag or channel is not published")
        if tag == BASELINE:
            require(not self.attestation, "Historical v0.2.0 predates attestation")
            return baseline()
        assets = record.get("assets", ())
        require({MANIFEST, archive_name(tag), archive_name(tag) + ".sha256"} <= {
            asset["name"] for asset in assets if asset.get("state") == "uploaded"
        }, "Release is missing required assets")
        raw = fetch(f"{DOWNLOADS}/{tag}/{MANIFEST}", MAX_MANIFEST)
        value = load(raw, require_images=True)
        require(value["version"] == tag, "Manifest does not match the published tag")
        asset = next(asset for asset in assets if asset["name"] == archive_name(tag))
        require(asset.get("size") == value["archive"]["size"], "Published archive size differs from manifest")
        digest = asset.get("digest")
        require(digest is None or digest == "sha256:" + value["archive"]["sha256"], "Published asset digest differs")
        if self.attestation:
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as scratch:
                candidate = Path(scratch, MANIFEST)
                candidate.write_bytes(raw)
                self.attest(candidate, tag)
        return value

    def archive(self, manifest, target, offline=None):
        if offline:
            verify_archive(Path(offline), manifest)
            return Path(offline)
        if not target.exists():
            pending = target.with_suffix(".download")
            pending.unlink(missing_ok=True)
            try:
                tag = manifest["version"]
                fetch(f"{DOWNLOADS}/{tag}/{archive_name(tag)}", min(MAX_ARCHIVE, manifest["archive"]["size"]), pending)
                verify_archive(pending, manifest)
                pending.replace(target)
            finally:
                pending.unlink(missing_ok=True)
        verify_archive(target, manifest)
        return target
