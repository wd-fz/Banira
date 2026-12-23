"""Select Banira CI jobs. The release and security workflows have their own triggers."""

import os
import re
import subprocess
import sys

SUITES = ("core", "deployment", "operations", "mcp")


def changed_paths(event, base, head):
    # Compare both sides of renames, including paths with spaces or newlines.
    if not all(re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", sha) for sha in (base, head)):
        return None
    revision = base + ("..." if event == "pull_request" else "..") + head
    try:
        result = subprocess.check_output(["git", "diff", "--name-only", "--no-renames", "-z", revision, "--"])
    except subprocess.CalledProcessError:
        return None
    return [os.fsdecode(path) for path in result.split(b"\0") if path]


def select(event, paths, suite=""):
    if suite:
        if suite == "all":
            return set(SUITES)
        if suite not in SUITES:
            raise ValueError(f"Unknown CI suite: {suite}")
        return {suite}
    if not paths:
        # A force-push, missing merge base or empty diff must not hide checks.
        return set(SUITES)

    selected = set()
    for path in paths:
        if path in (".github/workflows/ci.yml", ".github/workflow_plan.py", ".github/test_workflow_plan.py"):
            selected.update(SUITES)
        if not (path.endswith(".md") and (path.startswith("docs/") or "/" not in path)):
            selected.add("core")
        if path.startswith(("backend/", "specifications/")) or path == "examples/native-hwf.json":
            selected.add("mcp")
        if event != "pull_request":
            continue
        if path.startswith(("deploy/", "scripts/", "backend/", ".github/workflows/",
                            "docs/deployment", "docs/network-ingress")):
            selected.add("deployment")
        if path.startswith(("deploy/rust/", "backend/banira_ops/", "backend/banira/ops", "backend/tests/test_ops",
                            "backend/ops_wsgi.py", "frontend/src/ops/", "frontend/playwright.ops",
                            "specifications/ops-", "specifications/operations-", "docs/operations-console")):
            selected.add("operations")

    # release.yml checks operations in the candidate's own run. GitHub only
    # considers 300 files for path triggers, so keep both checks for large PRs.
    if event == "pull_request" and len(paths) <= 300 and any(
        path.startswith(("deploy/rust/", "deploy/caddy-dns/", "scripts/security/"))
        or path in (".github/workflows/release.yml", ".github/workflows/security.yml")
        for path in paths
    ):
        selected.discard("operations")
    return selected


if __name__ == "__main__":
    event = os.environ["GITHUB_EVENT_NAME"]
    suite = os.environ["SUITE"]
    paths = None if suite else changed_paths(event, os.environ["BASE"], os.environ["HEAD_SHA"])
    if not suite and not paths:
        print("::warning::No reliable change list. Running all CI checks.", file=sys.stderr)
    selected = select(event, paths, suite)
    for name in SUITES:
        print(f"{name}={str(name in selected).lower()}")
