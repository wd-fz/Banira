"""Assemble the disconnected test input from the exact native OCI exports in CI."""

import argparse
import hashlib
import json
import re
import shutil
import tarfile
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


def dns_image(args, release):
    if args.dns_oci is None or args.dns_indexes is None:
        raise ValueError("Native DNS image exports are required")
    caddy = args.output / "caddy"
    with tarfile.open(args.dns_oci) as archive:
        selected, manifest = load_platform(archive, args.arch)
        copy_platform(archive, manifest, caddy)
    descriptors = []
    for arch in ARCHITECTURES:
        descriptor = json.loads((args.dns_indexes / f"dns-{arch}.json").read_bytes())
        blob_name(descriptor)
        if descriptor["platform"] != {"os": "linux", "architecture": arch} or (arch == args.arch and descriptor != selected):
            raise ValueError("Native DNS OCI export differs from the tested descriptor")
        descriptors.append(descriptor)
    index = raw({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": descriptors})
    (caddy / "index.json").write_bytes(index)
    sources_file = Path(__file__).resolve().parents[1] / "deploy/caddy-dns/sources.json"
    sources = json.loads(sources_file.read_bytes())
    (args.output / "ingress-manifest.json").write_bytes(raw({
        "schemaVersion": 1,
        "version": release["version"],
        "sourceCommit": release["sourceCommit"],
        "repository": release["images"]["repository"],
        "digest": checksum(index),
        "platforms": {item["platform"]["architecture"]: item["digest"] for item in descriptors},
        "caddy": sources["caddy"]["version"],
        "go": sources["go"],
        "providers": {name: item["version"] for name, item in sources["providers"].items()},
    }))


def assemble(args):
    release = json.loads((args.release / "release-manifest.json").read_bytes())
    args.output.mkdir()
    app = args.output / "application"
    indexes = {}
    with tarfile.open(args.oci) as archive:
        selected, manifest = load_platform(archive, args.arch)
        copy_platform(archive, manifest, app)
    for variant in VARIANTS:
        descriptors = []
        for arch in ARCHITECTURES:
            descriptor = json.loads((args.indexes / f"{variant}-{arch}.json").read_bytes())
            expected = {"os": "linux", "architecture": arch}
            blob_name(descriptor)
            if descriptor["platform"] != expected:
                raise ValueError("Candidate index has an invalid platform")
            if (variant, arch) == (args.variant, args.arch) and descriptor != selected:
                raise ValueError("Native OCI export differs from the tested descriptor")
            descriptors.append(descriptor)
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
    if args.ingress_mode == "managed":
        if not args.managed_proxy:
            raise ValueError("Verified native managed proxy required")
        shutil.copytree(args.managed_proxy, args.output / "caddy")
    elif args.ingress_mode == "dns":
        dns_image(args, release)
    (args.output / "release-manifest.json").write_bytes(raw(release))
    (args.output / "README.txt").write_text("CI deployment candidate for disconnected acceptance.\n", encoding="ascii")
    files = {item.relative_to(args.output).as_posix(): file_identity(item) for item in args.output.rglob("*") if item.is_file()}
    inventory = {
        "schemaVersion": 1 if args.ingress_mode == "managed" else 2,
        "version": release["version"],
        "arch": args.arch,
        "pgMajor": 18 if args.variant == "pg18" else None,
        "files": files,
    }
    if args.ingress_mode != "managed":
        inventory["ingressMode"] = args.ingress_mode
    (args.output / "files.json").write_bytes(raw(inventory))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    describe = commands.add_parser("describe")
    describe.add_argument("oci", type=Path)
    describe.add_argument("arch", choices=ARCHITECTURES)
    build = commands.add_parser("assemble")
    build.add_argument("release", type=Path)
    build.add_argument("indexes", type=Path)
    build.add_argument("oci", type=Path)
    build.add_argument("--managed-proxy", type=Path)
    build.add_argument("cli", type=Path)
    build.add_argument("output", type=Path)
    build.add_argument("--arch", required=True, choices=ARCHITECTURES)
    build.add_argument("--variant", required=True, choices=VARIANTS)
    build.add_argument("--ingress-mode", choices=("managed", "external", "dns"), default="managed")
    build.add_argument("--dns-oci", type=Path)
    build.add_argument("--dns-indexes", type=Path)
    args = parser.parse_args()
    if args.command == "describe":
        with tarfile.open(args.oci) as archive:
            descriptor, _ = load_platform(archive, args.arch)
        print(json.dumps(descriptor, sort_keys=True))
    else:
        assemble(args)


if __name__ == "__main__":
    main()
