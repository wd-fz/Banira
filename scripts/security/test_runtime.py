import unittest
from pathlib import Path

# Avoid importing any production dependency on the CI host.
from runtime_probe import inventory


class Runtime(unittest.TestCase):
    def test_variants(self):
        inventory("base", {"flask"}, set())
        inventory("pg18", {"flask", "psycopg"}, {"pg_dump", "pg_restore"})
        for args in [("pg18", {"psycopg"}, {"pg_dump"}), ("base", {"psycopg"}, set()),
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
