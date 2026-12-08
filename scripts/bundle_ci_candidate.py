"""Assemble the disconnected test input from the exact native OCI exports in CI."""

import argparse
import hashlib
import json
import re
import shutil
import tarfile
from contextlib import ExitStack
from pathlib import Path


ARCHITECTURES = ("amd64", "arm64")
VARIANTS = ("base", "pg18")


def raw(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def checksum(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def read(archive, entry, size_limit):
    member = archive.getmember(entry)
    if not member.isfile() or not 0 < member.size <= size_limit:
        raise ValueError(f"Invalid OCI member {entry}")
    with archive.extractfile(member) as payload:
        return payload.read()


def blob_name(descriptor):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", descriptor["digest"]):
        raise ValueError("Invalid OCI digest")
    return "blobs/sha256/" + descriptor["digest"][7:]


def descriptor_bytes(archive, descriptor, size_limit=4 * 1024**2):
    data = read(archive, blob_name(descriptor), size_limit)
    if len(data) != descriptor["size"] or checksum(data) != descriptor["digest"]:
        raise ValueError("OCI object differs from its descriptor")
    return data


def load_platform(archive, architecture):
    index = json.loads(read(archive, "index.json", 4 * 1024**2))
    descriptor, = index["manifests"]
    manifest = descriptor_bytes(archive, descriptor)
    config = json.loads(descriptor_bytes(archive, json.loads(manifest)["config"]))
    if config["architecture"] != architecture or config["os"] != "linux":
        raise ValueError("OCI candidate has the wrong platform")
    platform = {key: descriptor[key] for key in ("mediaType", "digest", "size")}
    platform["platform"] = {"os": "linux", "architecture": architecture}
    return platform, manifest


def copy_platform(archive, manifest, app):
    app.mkdir()
    (app / "platform.json").write_bytes(manifest)
    (app / "blobs/sha256").mkdir(parents=True)
    document = json.loads(manifest)
    for descriptor in [document["config"], *document["layers"]]:
        path = app / blob_name(descriptor)
        member = archive.getmember(blob_name(descriptor))
        if not member.isfile() or member.size != descriptor["size"]:
            raise ValueError("Invalid OCI object length")
        with archive.extractfile(member) as payload, path.open("wb") as out:
            shutil.copyfileobj(payload, out)
        if file_identity(path)["sha256"] != descriptor["digest"][7:]:
            raise ValueError("OCI object differs from its descriptor")


def file_identity(path):
    with path.open("rb") as stream:
        return {"sha256": hashlib.file_digest(stream, "sha256").hexdigest(), "size": path.stat().st_size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("images", type=Path)
    parser.add_argument("old", type=Path, help="Verified v0.3.0 bundle with the pinned Caddy image")
    parser.add_argument("cli", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--arch", required=True, choices=ARCHITECTURES)
    parser.add_argument("--variant", required=True, choices=VARIANTS)
    args = parser.parse_args()

    release = json.loads((args.release / "release-manifest.json").read_bytes())
    args.output.mkdir()
    app = args.output / "application"
    indexes = {}
    with ExitStack() as resources:
        for variant in VARIANTS:
            descriptors = []
            for arch in ARCHITECTURES:
                archive = resources.enter_context(tarfile.open(args.images / f"image-{variant}-{arch}/oci.tar"))
                descriptor, manifest = load_platform(archive, arch)
                descriptors.append(descriptor)
                if (variant, arch) == (args.variant, args.arch):
                    copy_platform(archive, manifest, app)
            index = raw({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": descriptors})
            indexes[variant] = {
                "digest": checksum(index),
                "platforms": {item["platform"]["architecture"]: item["digest"] for item in descriptors},
            }
            if variant == args.variant:
                (app / "index.json").write_bytes(index)

    release["images"] = {"repository": "ghcr.io/wd-fz/banira", "base": indexes["base"], "postgres": {"18": indexes["pg18"]}}
    name = release["archive"]["name"]
    for asset in [name, f"{name}.sha256"]:
        shutil.copy2(args.release / asset, args.output / asset)
    shutil.copy2(args.cli, args.output / f"banira-linux-{args.arch}")
    shutil.copytree(args.old / "caddy", args.output / "caddy")
    (args.output / "release-manifest.json").write_bytes(raw(release))
    (args.output / "README.txt").write_text("CI deployment candidate for disconnected acceptance.\n", encoding="ascii")
    files = {item.relative_to(args.output).as_posix(): file_identity(item) for item in args.output.rglob("*") if item.is_file()}
    (args.output / "files.json").write_bytes(raw({
        "schemaVersion": 1,
        "version": release["version"],
        "arch": args.arch,
        "pgMajor": 18 if args.variant == "pg18" else None,
        "files": files,
    }))


if __name__ == "__main__":
    main()
