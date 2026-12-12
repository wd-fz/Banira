import ast
import unittest
from pathlib import Path

# Avoid importing any production dependency on the CI host.
from runtime_probe import inventory


class Runtime(unittest.TestCase):
    def test_variants(self):
        inventory("base", {"flask"}, set())
        inventory("pg18", {"flask", "psycopg", "psycopg-c"}, {"pg_dump", "pg_restore"})
        for args in [("pg18", {"psycopg"}, {"pg_dump", "pg_restore"}),
                     ("pg18", {"psycopg", "psycopg-c"}, {"pg_dump"}), ("base", {"psycopg"}, set()),
                     ("pg18", {"psycopg", "psycopg-binary"}, {"pg_dump", "pg_restore"}),
                     ("base", {"waitress"}, set()), ("base", set(), {"pg_restore"}),
                     ("base", set(), {"postgres"}), ("base", set(), {"uv"})]:
            with self.subTest(args), self.assertRaises(ValueError):
                inventory(*args)

    def test_copy_scope(self):
        root = Path(__file__).resolve().parents[2]
        dockerfile = (root / "deploy/Dockerfile").read_text()
        copies = [line.split()[1:-1] for line in dockerfile.splitlines() if line.startswith("COPY ")]
        self.assertTrue(copies)
        self.assertFalse(any(source in {".", "./", "*", "/"} for group in copies for source in group))
        self.assertNotIn("ADD ", dockerfile)
        self.assertIn("USER 10001:10001", dockerfile)
        self.assertIn("COPY --from=dependencies /opt/venv /opt/venv", dockerfile)
        self.assertIn("COPY --from=assets /opt/banira /opt/banira", dockerfile)

    def test_all_runtime_schema_references_shipped(self):
        root = Path(__file__).resolve().parents[2]
        docker = (root / "deploy/Dockerfile").read_text()
        scope = (root / "deploy/Dockerfile.dockerignore").read_text().splitlines()
        found = set()
        for package in ("banira", "banira_ops"):
            for path in (root / "backend" / package).rglob("*.py"):
                for node in ast.walk(ast.parse(path.read_bytes())):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.endswith(".schema.json"):
                        found.add("specifications/" + node.value)
        self.assertIn("specifications/hwf-v2.schema.json", found)
        for source in found:
            self.assertTrue((root / source).is_file())
            self.assertIn(source, docker.split())
            self.assertIn("!" + source, scope)

    def test_server_has_no_desktop_runtime_dependency(self):
        root = Path(__file__).resolve().parents[2]
        paths = [root / "scripts/manage.py", *(root / "backend").glob("*.py")]
        for directory in ("banira", "banira_ops", "migrations"):
            paths.extend((root / "backend" / directory).rglob("*.py"))
        for path in paths:
            for node in ast.walk(ast.parse(path.read_bytes())):
                if isinstance(node, ast.Import):
                    modules = [name.name for name in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                else:
                    continue
                for module in modules:
                    self.assertNotIn(module.split(".")[0], {"_tkinter", "tkinter", "turtle", "idlelib"}, path.name)
