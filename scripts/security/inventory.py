"""Reconcile two six-image Trivy snapshots. JSON output contains no secrets or exploit details."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from gate import LEVELS, evaluate

IMAGES = tuple(prefix + arch for prefix in ("image-base-", "image-pg18-", "dns-image-")
               for arch in ("amd64", "arm64"))


def snapshot(directory):
    occurrences = {}
    reports = {}
    for name in IMAGES:
        source = directory / name / "current.json"
        raw = source.read_bytes()
        report = json.loads(raw)
        counts, blocked = evaluate(report, True, image=True)
        if not name.endswith("-" + report["Metadata"]["ImageConfig"]["architecture"]):
            raise ValueError(f"architecture mismatch for {name}")
        reports[name] = {
            "report_sha256": hashlib.sha256(raw).hexdigest(),
            "image_id": report["Metadata"]["ImageID"],
            "totals": {severity: counts[severity] for severity in LEVELS},
            "release_blocks": blocked,
        }
        for section in report["Results"]:
            for row in section.get("Vulnerabilities", []):
                identity = row["VulnerabilityID"]
                occurrences.setdefault(identity, []).append({
                    "image": name,
                    "package": row["PkgName"],
                    "version": row["InstalledVersion"],
                    "severity": row["Severity"],
                    "status": row.get("Status"),
                    "fix": row.get("FixedVersion"),
                })
    unique = Counter(min((row["severity"] for row in group), key=LEVELS.index)
                     for group in occurrences.values())
    return {"reports": reports, "unique": {level: unique[level] for level in LEVELS}}, occurrences


def compare(before, after):
    start, old = snapshot(before)
    end, new = snapshot(after)
    tracking = {}
    for identity in sorted(old.keys() | new.keys()):
        state = "retained" if identity in old and identity in new else "gone" if identity in old else "added"
        tracking[identity] = {"state": state, "before": old.get(identity, []), "after": new.get(identity, [])}
    return {"before": start, "after": end, "advisories": tracking}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.before, args.after), indent=2, sort_keys=True))
