"""Publish the exact native DNS image candidates and write the release sidecar."""

import json
import os
import re
import sys
from pathlib import Path

from publish_images import ARCHITECTURES, IMAGE, docker, index, remote_digest, verify_staged_image, version_key


def main():
    version, candidates, destination = sys.argv[1:]
    version_key(version)
    commit = os.environ["GITHUB_SHA"]
    run = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", commit) or not run.isdecimal() or not attempt.isdecimal():
        raise ValueError("Invalid workflow identity")
    staging = f"candidate-{run}-{attempt}-caddy-dns"
    refs = []
    platforms = {}
    for arch in ARCHITECTURES:
        artifact = Path(candidates) / f"dns-image-{arch}" / "dns-image.tar.gz"
        docker("load", "-i", str(artifact))
        label = docker("image", "inspect", "--format",
                       '{{.Os}} {{.Architecture}} {{index .Config.Labels "org.opencontainers.image.revision"}}',
                       "banira-caddy-dns:ci").strip()
        if label != f"linux {arch} {commit}":
            raise ValueError("Tested DNS image architecture or commit mismatch")
        reference = f"{IMAGE}:{staging}-{arch}"
        docker("tag", "banira-caddy-dns:ci", reference)
        pushed = re.search(r"digest: (sha256:[a-f0-9]{64})", docker("push", reference))
        if pushed is None:
            raise ValueError("Missing pushed DNS image digest")
        verified = verify_staged_image(artifact.parent, arch, pushed[1])
        platforms[arch] = verified
        refs.append(f"{IMAGE}@{verified}")
        docker("image", "rm", "banira-caddy-dns:ci")
    candidate = f"{IMAGE}:{staging}"
    docker("buildx", "imagetools", "create", "-t", candidate, *refs)
    identity = index(candidate)
    if identity["platforms"] != platforms:
        raise ValueError("Registry index changed staged DNS platforms")
    target = f"{IMAGE}:{version}-caddy-dns"
    prior = remote_digest(target)
    if prior and prior != identity["digest"]:
        raise ValueError(f"Refusing to replace {target} with different content")
    if not prior:
        docker("buildx", "imagetools", "create", "-t", target, f"{IMAGE}@{identity['digest']}")
    if index(target) != identity:
        raise ValueError("Published DNS image index changed")
    sources = json.loads(Path("deploy/caddy-dns/sources.json").read_text())
    manifest = {
        "schemaVersion": 1,
        "version": version,
        "sourceCommit": commit,
        "repository": IMAGE,
        **identity,
        "caddy": sources["caddy"]["version"],
        "go": sources["go"],
        "providers": {name: item["version"] for name, item in sources["providers"].items()},
    }
    Path(destination).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
