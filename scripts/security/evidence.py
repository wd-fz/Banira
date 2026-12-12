"""Bind native candidates to the scanned config, raw Trivy evidence and SPDX inventory."""

import argparse
import hashlib
import json
import os
import re
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gate import LEVELS, evaluate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bundle_ci_candidate import blob_name, checksum, descriptor_bytes, load_platform  # noqa: E402


def digest(path):
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Missing evidence {path.name}")
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def require_digest(value):
    if not re.fullmatch("sha256:[a-f0-9]{64}", value):
        raise ValueError("Invalid digest")
    return value


def platform(oci, arch):
    with tarfile.open(oci) as archive:
        descriptor, data = load_platform(archive, arch)
        manifest = json.loads(data)
        config = json.loads(descriptor_bytes(archive, manifest["config"]))
        layers = manifest["layers"]
        if not layers:
            raise ValueError("Missing layers")
        for layer in layers:
            entry = archive.getmember(blob_name(layer))
            if not entry.isfile() or entry.size != layer["size"]:
                raise ValueError("Incomplete layer")
            with archive.extractfile(entry) as stream:
                if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != layer["digest"]:
                    raise ValueError("Changed layer")
    return {"manifest": descriptor["digest"], "config": manifest["config"]["digest"],
            "diff_ids": config["rootfs"]["diff_ids"], "compressed_bytes": sum(x["size"] for x in layers)}


def validate_database(info, now):
    require_digest(info["sha256"])
    if info["version"] != 2 or not re.fullmatch(r"\d+\.\d+\.\d+", info["scanner"]):
        raise ValueError("Missing scanner or database version")
    timestamp = datetime.fromisoformat(info["updated"])
    if not timedelta(0) <= now - timestamp <= timedelta(days=2):
        raise ValueError("Stale or future vulnerability database")


def record(folder, variant, arch, revision, identity, database):
    if arch not in ("amd64", "arm64") or variant not in ("base", "pg18", "dns"):
        raise ValueError("Unexpected platform")
    if not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", revision):
        raise ValueError("Invalid source revision")
    require_digest(identity["manifest"])
    require_digest(identity["config"])
    validate_database(database, datetime.now(timezone.utc))
    dns = variant == "dns"
    raw = folder / ("dns.vulnerabilities.json" if dns else "vulnerabilities.json")
    sbom = folder / ("dns.spdx.json" if dns else "sbom.spdx.json")
    image = folder / ("dns-image.tar.gz" if dns else "image.tar.gz")
    binding = {file.name: digest(file) for file in (raw, sbom, image)}
    if not dns:
        binding["runtime.json"] = digest(folder / "runtime.json")
    report = json.loads(raw.read_bytes())
    counts, blocked = evaluate(report, True, image=True)
    metadata = report["Metadata"]
    cfg = metadata["ImageConfig"]
    if (cfg["architecture"] != arch or cfg["os"] != "linux" or metadata["ImageID"] != identity["config"]
            or cfg["config"]["Labels"]["org.opencontainers.image.revision"] != revision
            or not identity["diff_ids"] or cfg["rootfs"]["diff_ids"] != identity["diff_ids"]
            or identity["compressed_bytes"] <= 0):
        raise ValueError("Scanned platform, layers, revision or config mismatch")
    bill = json.loads(sbom.read_bytes())
    if not bill["spdxVersion"].startswith("SPDX-2.") or not bill["packages"] or not bill["documentNamespace"]:
        raise ValueError("Missing SPDX inventory")
    packages = {p["name"] for p in bill["packages"]}
    if not dns and ("libsqlite3-0" not in packages or ("postgresql-client-18" in packages) != (variant == "pg18")):
        raise ValueError("Incorrect database inventory")
    if dns and metadata["OS"]["Family"] != "alpine":
        raise ValueError("Incorrect DNS runtime")
    findings = []
    for section in report["Results"]:
        for row in section.get("Vulnerabilities", []):
            findings.append({"advisory": row["VulnerabilityID"], "component": row["PkgName"],
                             "target": section["Target"], "version": row["InstalledVersion"],
                             "severity": row["Severity"], "fix": row.get("FixedVersion", ""),
                             "status": row.get("Status", "unknown"),
                             "row": checksum(json.dumps(row, sort_keys=True).encode())})
    return {"schema": 1, "variant": variant, "arch": arch, "revision": revision, "oci": identity,
            "files": binding, "database": database, "inventory_packages": len(bill["packages"]),
            "counts": {k: counts[k] for k in LEVELS}, "strict_blocks": blocked,
            "unrated": counts["UNKNOWN"], "findings": findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("variant")
    parser.add_argument("arch")
    parser.add_argument("--oci", type=Path, help="Create after secret scan and native smoke checks")
    args = parser.parse_args()
    path = args.folder / "evidence.json"
    if args.oci:
        identity = platform(args.oci, args.arch)
        database = json.loads((args.folder / "database.json").read_bytes())
    else:
        saved = json.loads(path.read_bytes())
        identity = saved["oci"]
        database = saved["database"]
    result = record(args.folder, args.variant, args.arch, os.environ["GITHUB_SHA"], identity, database)
    if args.oci:
        path.write_text(json.dumps(result, indent=2) + "\n")
    elif saved != result:
        raise ValueError("Candidate evidence changed")
    print(args.variant, args.arch, identity["manifest"], result["counts"], "strict blocks", result["strict_blocks"])


if __name__ == "__main__":
    main()
