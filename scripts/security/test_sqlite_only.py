"""Prevent retired database support returning in code, shipping inputs or plans."""

import re
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RETIRED = re.compile(
    r"postgres|psycopg|asyncpg|libpq|pg18|\bpsql\b|\bpgloader\b|pg[-_]?(?:major|dump|restore|client|config|advisory)"
    r"|BANIRA_PG_|BANIRA_TEST_DATABASE_URL|双数据库", re.I
)
# Only historical signed descriptors, negative inventory checks and their tests
# contain the retired identifiers. Release readers may only discard old fields.
EVIDENCE = {
    "deploy/rust/tests/fixtures/v0.3.0-contract.json",
    "deploy/rust/tests/fixtures/v0.3.0-manifest.json",
    "deploy/rust/tests/fixtures/v0.4.0-manifest.json",
    "scripts/security/runtime_probe.py", "scripts/security/evidence.py",
    "scripts/security/test_evidence.py", "scripts/security/test_runtime.py",
    "scripts/security/test_sqlite_only.py",
}
DISCARD = {
    "deploy/rust/src/manifest.rs": {'images.remove("postgres");'},
    "deploy/rust/src/bundle.rs": {
        '&& object.get("pgMajor").is_some_and(Value::is_null)', 'object.remove("pgMajor");',
    },
    "deploy/lifecycle/manifest.py": {'images = {key: item for key, item in images.items() if key != "postgres"}'},
}


class SQLiteOnly(unittest.TestCase):
    def test_current_code_deployment_and_plans(self):
        paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
        failures = []
        for name in filter(None, paths):
            path = ROOT / name
            if name in EVIDENCE or not path.is_file() or path.is_symlink():
                continue
            if path.suffix == ".md" and not name.endswith(
                ("README.md", "-plan.md", "-roadmap.md", "-contract.md", "deployment.md",
                 "offline-install.md", "HARDENING.md", "AGENTS.md", "sqlite-only.md")
            ):
                continue
            data = path.read_bytes()
            if b"\0" in data[:8192]:
                continue
            for index, line in enumerate(data.decode(errors="replace").splitlines(), 1):
                if RETIRED.search(line) and line.strip() not in DISCARD.get(name, set()):
                    failures.append(f"{name}:{index}")
        self.assertEqual(failures, [], "Only SQLite may be used in Banira")
