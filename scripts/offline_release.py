"""Assemble a prebuilt release from frozen bytes. CI tooling only, no network."""
import argparse
import gzip
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

from bundle_ci_candidate import (
    ARCHITECTURES, VARIANTS, blob_name, checksum, copy_platform, file_identity, load_platform, raw,
)

ROOT = Path(__file__).resolve().parents[1]
MODES = ("managed", "dns", "external")
MAX_ATTACHMENT = 2 ** 31 - 1


def read(path):
    return json.loads(path.read_bytes())


def candidate_index(directory, variant):
    entries = []
    for arch in ARCHITECTURES:
        entry = read(directory / f"{variant}-{arch}.json")
        blob_name(entry)
        if entry["platform"] != {"os": "linux", "architecture": arch}:
            raise ValueError("Unexpected candidate platform")
        entries.append(entry)
    index = raw({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": entries})
    return index, {"digest": checksum(index), "platforms": {
        item["platform"]["architecture"]: item["digest"] for item in entries}}


def candidate_inputs():
    """PRs use local OCI layouts, without production registry writes or signing."""
    release = read(Path("release/release-manifest.json"))
    if "-ci." not in release["version"]:
        raise ValueError("Unsigned packages are restricted to CI")
    images = {"repository": "ghcr.io/wd-fz/banira", "base": candidate_index(Path("indexes"), "base")[1],
              "postgres": {"18": candidate_index(Path("indexes"), "pg18")[1]}}
    sources = read(ROOT / "deploy/caddy-dns/sources.json")
    dns = {"schemaVersion": 1, "version": release["version"], "sourceCommit": release["sourceCommit"],
           "repository": images["repository"], **candidate_index(Path("indexes"), "dns")[1],
           "caddy": sources["caddy"]["version"], "go": sources["go"],
           "providers": {k: v["version"] for k, v in sources["providers"].items()}}
    Path("images.json").write_bytes(raw(images))
    Path("ingress-manifest.json").write_bytes(raw(dns))


def candidate_oci(archive_path, variant, arch, target):
    index, identity = candidate_index(Path("indexes"), variant)
    with tarfile.open(archive_path) as archive:
        descriptor, manifest = load_platform(archive, arch)
        if descriptor["digest"] != identity["platforms"][arch]:
            raise ValueError("Unexpected local candidate")
        copy_platform(archive, manifest, target)
    (target / "index.json").write_bytes(index)


def inventory(folder):
    entries = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Non-regular package input")
        if path.is_file():
            entries[path.relative_to(folder).as_posix()] = file_identity(path)
    return entries


def image_receipt(folder):
    return {"indexDigest": checksum((folder / "index.json").read_bytes()),
            "platformDigest": checksum((folder / "platform.json").read_bytes()),
            "imageId": read(folder / "platform.json")["config"]["digest"]}


def copy_files(source, dest, names):
    for name in names:
        path = source / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"Missing release input {name}")
        shutil.copyfile(path, dest / name)


def build_tree(folder, args):
    release = Path("release")
    manifest = read(release / "release-manifest.json")
    version, arch, variant = manifest["version"], args.arch, args.variant
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[a-zA-Z0-9.-]+)?", version) or len(version) > 80:
        raise ValueError("Invalid tag")
    archive = f"banira-{version}.tar.gz"
    cli = f"banira-linux-{arch}"
    candidate = "-ci." in version and not (release / "release-provenance.jsonl").exists()
    common = [cli, archive, archive + ".sha256", "release-manifest.json"]
    if not candidate:
        common.append("release-provenance.jsonl")
    evidence = read(release / "native-evidence.json")
    images = {key: image_receipt(Path(path)) for key, path in
              (("application", "application"), ("managed", "managed-proxy"), ("dns", "dns-proxy"))}
    if (evidence["revision"] != manifest["sourceCommit"] or evidence["strict_blocks"] != 0
            or images["application"]["imageId"] != evidence["images"][f"{variant}-{arch}"]["config"]
            or images["dns"]["imageId"] != evidence["images"][f"dns-{arch}"]["config"]
            or images["managed"]["imageId"] != read(release / "verification.json")["standardProxy"][arch]["config"]):
        raise ValueError("OCI configuration does not match reviewed images")
    for mode in MODES:
        target = folder / mode
        target.mkdir()
        copy_files(release, target, common)
        shutil.copytree("application", target / "application", symlinks=True)
        if mode != "external":
            shutil.copytree(f"{mode}-proxy", target / "caddy", symlinks=True)
        if mode == "dns":
            copy_files(release, target, ["ingress-manifest.json"] + ([] if candidate else ["ingress-provenance.jsonl"]))
        (target / "README.txt").write_text(f"Banira {version} / {arch} / {variant} / {mode}\n请从上级目录运行 bash install.sh。\n")
        stock = {"schemaVersion": 1 if mode == "managed" else 2, "version": version, "arch": arch,
                 "pgMajor": None if variant == "base" else 18, "files": inventory(target)}
        if mode != "managed":
            stock["ingressMode"] = mode
        (target / "files.json").write_bytes(raw(stock))
    reports = [f"banira-{image}-{arch}.{kind}.json" for image in (variant, "caddy", "caddy-dns")
               for kind in ("spdx", "vulnerabilities")]
    copy_files(release, folder, ["cli-manifest.json", cli + ".sha256", cli + ".spdx.json",
                                 "native-evidence.json", "verification.json", *reports])
    digest = file_identity(release / cli)["sha256"]
    script = args.installer.read_text()
    marker = "packaged=false"
    if script.count(marker) != 1:
        raise ValueError("Installer metadata slot missing")
    (folder / "install.sh").write_text(script.replace(marker,
        f"packaged=true pack_arch={arch} pack_variant={variant} pack_version={version} pack_sha256={digest}"))
    shutil.copyfile(args.readme, folder / "README.md")
    outer = {"schemaVersion": 1, "version": version, "arch": arch, "variant": variant,
             "sourceCommit": manifest["sourceCommit"], "modes": MODES, "images": images, "files": inventory(folder)}
    (folder / "offline-manifest.json").write_bytes(raw(outer))
    return outer


def compress(folder, name, output):
    # Only regular USTAR members. No owner names, links, extension records or
    # timestamps. Preserve the checked input bytes across CI jobs.
    with output.open("xb") as stream, gzip.GzipFile(filename="", fileobj=stream, mode="wb", compresslevel=1, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|", format=tarfile.USTAR_FORMAT) as archive:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    member = tarfile.TarInfo(f"{name}/{path.relative_to(folder).as_posix()}")
                    member.size = path.stat().st_size
                    member.mode = 0o700 if path.name == "install.sh" or path.name in {
                        "banira-linux-amd64", "banira-linux-arm64"} else 0o600
                    with path.open("rb") as source:
                        archive.addfile(member, source)
    if output.stat().st_size > MAX_ATTACHMENT:
        raise ValueError("Package exceeds GitHub Release attachment limit")


def assemble(args):
    start = time.monotonic()
    space = shutil.disk_usage(args.output.parent).free
    sizes = sum(item["size"] for root in ("application", "dns-proxy", "managed-proxy", "release")
                for item in inventory(Path(root)).values())
    if space < sizes * 6 or args.output.exists():
        raise ValueError("Insufficient space or output already exists")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as work:
        folder = Path(work) / "package"
        folder.mkdir()
        outer = build_tree(folder, args)
        subprocess.run([args.cli.resolve(), "--json", "offline", "verify", folder], check=True)
        suffix = "-pg18" if args.variant == "pg18" else ""
        name = f"banira-offline-{outer['version']}{suffix}-{args.arch}"
        out = Path(work) / "completed"
        out.mkdir()
        archive = out / f"{name}.tar.gz"
        compress(folder, name, archive)
        identity = file_identity(archive)
        (out / f"{archive.name}.sha256").write_text(f"{identity['sha256']}  {archive.name}\n")
        receipt = {key: outer[key] for key in ("version", "sourceCommit", "arch", "variant", "images")}
        receipt.update(identity, name=archive.name, manifest=file_identity(folder / "offline-manifest.json"),
                       expandedBytes=sum(item["size"] for item in outer["files"].values()) + (folder / "offline-manifest.json").stat().st_size,
                       buildSeconds=round(time.monotonic() - start, 2), freeBytesBefore=space,
                       buildSpaceBytes=space - shutil.disk_usage(args.output.parent).free)
        (out / f"{name}.json").write_bytes(raw(receipt))
        print(json.dumps(receipt, indent=2))
        out.rename(args.output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("candidate-inputs")
    build = commands.add_parser("assemble")
    build.add_argument("--arch", choices=ARCHITECTURES, required=True)
    build.add_argument("--variant", choices=VARIANTS, required=True)
    build.add_argument("--cli", type=Path, required=True)
    build.add_argument("--installer", type=Path, default=ROOT / "deploy/install.sh")
    build.add_argument("--readme", type=Path, default=ROOT / "docs/offline-install.md")
    build.add_argument("--output", type=Path, default=Path("dist-offline"))
    build.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    if args.command == "candidate-inputs":
        candidate_inputs()
    else:
        if args.candidate:
            candidate_oci("candidate/oci.tar", args.variant, args.arch, Path("application"))
            candidate_oci("dns-candidate/dns-oci.tar", "dns", args.arch, Path("dns-proxy"))
        assemble(args)
