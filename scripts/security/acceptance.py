"""Reconcile a complete native run. This summary cannot grant release authorization."""

import argparse
import json
import math
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

from evidence import digest, require_digest, validate_database
from gate import LEVELS, evaluate

SERVERS = ("base", "pg18")
MATRIX = tuple((name, arch) for name in (*SERVERS, "dns") for arch in ("amd64", "arm64"))


def positive(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError("Expected a positive measurement")
    return value


def sample(values):
    if len(values) != 3:
        raise ValueError("Missing repetition")
    return median(positive(v) for v in values)


def metrics(data, report, recipe, variant):
    packages = data.get("apk") or data.get("deb")
    if (data["variant"] != variant or data["recipe"] != recipe or data["fingerprint_verified"] is not True
            or data["cases_per_batch"] != 3 or not packages or not data["python"]
            or (recipe == "release" and not data["elf"])):
        raise ValueError("Missing measurements or recovery mismatch")
    return {
        "compressed_bytes": positive(report["oci"]["compressed_bytes"]),
        "expanded_bytes": positive(report["expanded_bytes"]),
        "os_packages": len(packages), "python_distributions": len(data["python"]),
        "build_seconds": positive(data["build_ns"]) / 1e9,
        "startup_seconds": positive(data["startup_ns"]) / 1e9,
        "rss_kib": positive(data["rss_kib"]),
        "wasi_cases_per_second": 3 / sample(data["wasi_batch_seconds"]),
        "backup_seconds": sample(data["backup_seconds"]), "restore_seconds": sample(data["restore_seconds"]),
    }


def load(folder, revision, variant, arch, reference=False):
    receipt = json.loads((folder / "evidence.json").read_bytes())
    db = json.loads((folder / "database.json").read_bytes())
    validate_database(db, datetime.now(timezone.utc))
    if (receipt["schema"] != 1 or (receipt["variant"], receipt["arch"]) != (variant, arch)
            or receipt["revision"] != revision or db != receipt["database"]):
        raise ValueError("Mismatched platform, database or workflow")
    dns = variant == "dns"
    raw = "dns.vulnerabilities.json" if dns else "vulnerabilities.json"
    sbom = "dns.spdx.json" if dns else "sbom.spdx.json"
    for name in ([raw, sbom] if dns else [raw, sbom, "runtime.json"]):
        if digest(folder / name) != receipt["files"][name]:
            raise ValueError(f"Modified evidence {name}")
    require_digest(receipt["files"]["dns-image.tar.gz" if dns else "image.tar.gz"])
    report = json.loads((folder / raw).read_bytes())
    counts, blocked = evaluate(report, True, image=True)
    if ({k: counts[k] for k in LEVELS} != receipt["counts"] or blocked != receipt["strict_blocks"]
            or len(receipt["findings"]) != sum(counts.values())):
        raise ValueError("Raw scan and receipt differ")
    item = dict(manifest=require_digest(receipt["oci"]["manifest"]), config=require_digest(receipt["oci"]["config"]),
                files=receipt["files"], counts=receipt["counts"], strict_blocks=blocked,
                receipt=digest(folder / "evidence.json"), database=db)
    if not dns:
        data = json.loads((folder / "runtime.json").read_bytes())
        item["metrics"] = metrics(data, receipt, "reference" if reference else "release", variant)
    rows = [(row["VulnerabilityID"], row["Severity"])
            for result in report["Results"] for row in result.get("Vulnerabilities", [])]
    return item, rows


def unique(rows):
    maximum = {}
    for name, severity in rows:
        maximum[name] = min(maximum.get(name, severity), severity, key=LEVELS.index)
    counts = Counter(maximum.values())
    return {level: counts[level] for level in LEVELS}


def comparison(before, after):
    if before["database"] != after["database"]:
        raise ValueError("Comparison requires the same scanner and database")
    return {name: round((actual / positive(before["metrics"][name]) - 1) * 100, 2)
            for name, actual in after["metrics"].items()}


def reconcile(root, revision, paired):
    cases, references, changes, rows = {}, {}, {}, []
    for variant, arch in MATRIX:
        key = f"{variant}-{arch}"
        result, current = load(root / ("review-" + key), revision, variant, arch)
        cases[key] = result
        rows.extend(current)
        if paired and variant in SERVERS:
            old, _ = load(root / ("reference-" + key), revision, variant, arch, reference=True)
            references[key] = old
            changes[key] = comparison(old, result)
    if len({case["manifest"] for case in cases.values()}) != len(MATRIX):
        raise ValueError("Repeated platform manifest")
    counts = Counter(level for _, level in rows)
    return dict(revision=revision, images=cases, references=references, change_percent=changes,
                raw={level: counts[level] for level in LEVELS}, unique=unique(rows),
                strict_blocks=sum(case["strict_blocks"] for case in cases.values()),
                pending_unrated=counts["UNKNOWN"], approved_exceptions=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--paired", action="store_true")
    args = parser.parse_args()
    result = reconcile(args.directory, os.environ["GITHUB_SHA"], args.paired)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    status = "BLOCKED" if result["strict_blocks"] else "No critical/high records in these six images"
    lines = [f"### Strict image policy — {status}",
             f"Raw {result['raw']}, unique {result['unique']}",
             f"Blocking rows {result['strict_blocks']}, pending unrated {result['pending_unrated']}, exceptions 0",
             "The official proxy and CI-only database are tracked separately in Security.",
             "This review summary never authorizes publication."]
    for name, case in result["images"].items():
        lines.append(f"- {name} {case['manifest']} — {case['strict_blocks']} blocking rows")
        if name in result["change_percent"]:
            lines.append(f"  - Changes (%) {result['change_percent'][name]}")
    print("\n\n".join(lines))
    if target := os.getenv("GITHUB_STEP_SUMMARY"):
        with open(target, "a") as output:
            output.write("\n\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
