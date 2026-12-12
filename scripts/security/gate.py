"""Validate full Trivy evidence before publishing. No advisory or package is filtered out."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

LEVELS = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")


def evaluate(report, release, *, image=False):
    if report.get("SchemaVersion") != 2 or not report.get("Results"):
        raise ValueError("missing or incompatible Trivy evidence")
    if image and (report.get("ArtifactType") != "container_image"
                  or not report.get("Metadata", {}).get("OS", {}).get("Family")
                  or not any(item.get("Class") == "os-pkgs" for item in report["Results"])):
        raise ValueError("missing image OS evidence")
    counts, blocked = Counter(), 0
    for result in report["Results"]:
        for row in result.get("Vulnerabilities", []):
            level = row["Severity"]
            if level not in LEVELS or not all(row.get(k) for k in ("VulnerabilityID", "PkgName", "InstalledVersion")):
                raise ValueError("incomplete advisory")
            counts[level] += 1
            # The release gate is deliberately stricter. It includes all pending
            # vendor fixes and accepts no self-approved or permanent exceptions.
            if level in ("HIGH", "CRITICAL") and (release or row.get("FixedVersion")):
                blocked += 1
        if result.get("Secrets"):
            raise ValueError("secret finding requires private review")
    return counts, blocked


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("report", nargs="+", type=Path)
    parser.add_argument("--image", action="store_true")
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args()
    lines = []
    failures = 0
    for path in args.report:
        counts, blocked = evaluate(json.loads(path.read_bytes()), args.release, image=args.image)
        lines.append(f"{path.name} " + " ".join(f"{key}={counts[key]}" for key in LEVELS)
                     + f" blocked={blocked}")
        failures += blocked
    summary = "\n".join(lines) + "\n"
    print(summary)
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(target, "a") as stream:
            stream.write(summary)
    if failures:
        raise SystemExit("Security policy blocked one or more findings. Review the complete report.")


if __name__ == "__main__":
    main()
