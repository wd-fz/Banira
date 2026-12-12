"""Publish the tested image archives as immutable OCI indexes."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))

from lifecycle.manifest import ARCHITECTURES, DIGEST, IMAGE, matches, validate_image, version_key  # noqa: E402


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True)


def index(reference):
    summary = docker("buildx", "imagetools", "inspect", reference)
    digest = re.search(r"^Digest:\s+(sha256:[a-f0-9]{64})$", summary, re.MULTILINE)[1]
    data = json.loads(docker("buildx", "imagetools", "inspect", "--raw", reference))
    platforms = {}
    for descriptor in data["manifests"]:
        platform = descriptor["platform"]
        if platform["os"] == "linux" and platform["architecture"] in ARCHITECTURES:
            if platform["architecture"] in platforms:
                raise ValueError("Duplicate platform in published index")
            platforms[platform["architecture"]] = descriptor["digest"]
    result = {"digest": digest, "platforms": platforms}
    validate_image(result)
    return result


def verify_staged_image(directory, architecture, digest):
    receipt = json.loads((directory / "evidence.json").read_bytes())
    if not matches(digest, DIGEST) or receipt["arch"] != architecture or receipt["revision"] != os.environ["GITHUB_SHA"]:
        raise ValueError("Invalid staging identity")
    # Registry compression may differ. The raw config digest binds all runtime
    # settings and every uncompressed layer that was exercised by native CI.
    remote = json.loads(docker("buildx", "imagetools", "inspect", "--raw", f"{IMAGE}@{digest}"))
    expected = receipt["oci"]["config"]
    if not matches(expected, DIGEST) or remote["config"]["digest"] != expected:
        raise ValueError("Registry content differs from the tested native image")


def remote_digest(ref):
    result = subprocess.run(["docker", "buildx", "imagetools", "inspect", ref], text=True, capture_output=True)
    if result.returncode:
        if any(message in result.stderr.lower() for message in ("not found", "manifest unknown")):
            return None
        raise ValueError(f"Cannot inspect {ref}")
    return re.search(r"^Digest:\s+(sha256:[a-f0-9]{64})$", result.stdout, re.MULTILINE)[1]


def publish(version, staging, candidates, variant):
    suffix = "" if variant == "base" else "-" + variant
    target = f"{IMAGE}:{version}{suffix}"
    refs = []
    platforms = {}
    for architecture in ARCHITECTURES:
        artifact = candidates / f"image-{variant}-{architecture}" / "image.tar.gz"
        docker("load", "-i", str(artifact))
        label = docker("image", "inspect", "--format", "{{.Architecture}} {{index .Config.Labels \"org.opencontainers.image.version\"}}",
                       "banira-candidate:local").strip()
        if label != f"{architecture} {version}":
            raise ValueError("Tested image architecture or version mismatch")
        reference = f"{IMAGE}:{staging}-{variant}-{architecture}"
        docker("tag", "banira-candidate:local", reference)
        output = docker("push", reference)
        result = re.search(r"digest: (sha256:[a-f0-9]{64})", output)
        if not result or not matches(result[1], DIGEST):
            raise ValueError("Missing pushed image digest")
        verify_staged_image(artifact.parent, architecture, result[1])
        platforms[architecture] = result[1]
        refs.append(f"{IMAGE}@{result[1]}")
    candidate = f"{IMAGE}:{staging}-{variant}"
    docker("buildx", "imagetools", "create", "-t", candidate, *refs)
    descriptor = index(candidate)
    if descriptor["platforms"] != platforms:
        raise ValueError("Registry index changed staged platform identities")
    previous = remote_digest(target)
    if previous and previous != descriptor["digest"]:
        raise ValueError(f"Refusing to replace {target} with different content")
    if previous is None:
        docker("buildx", "imagetools", "create", "-t", target, f"{IMAGE}@{descriptor['digest']}")
    if index(target) != descriptor:
        raise ValueError("Published image index changed")
    return descriptor


def main():
    version, source, destination = sys.argv[1:]
    version_key(version)
    run = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    if not run.isdecimal() or not attempt.isdecimal():
        raise ValueError("Invalid workflow identity")
    staging = f"candidate-{run}-{attempt}"
    images = {"repository": IMAGE,
              "base": publish(version, staging, Path(source), "base"),
              "postgres": {"18": publish(version, staging, Path(source), "pg18")}}
    Path(destination).write_text(json.dumps(images, indent=2) + "\n")


if __name__ == "__main__":
    main()
