import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from lifecycle.host import Instance, OperationError, atomic_json, hostname
from lifecycle.operations import backup_verify, prune_backups, release_identity
from lifecycle.source import baseline


class HostTests(unittest.TestCase):
    def test_instance_pointer_and_private_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            instance = Instance(Path(tmp) / "school")
            instance.initialize()
            deployment = instance.releases / "v0.2.0/deploy"
            deployment.mkdir(parents=True)
            (deployment / "compose.yaml").touch()
            release = {"version": "v0.2.0", "mode": "archive"}
            instance.record(release)
            instance.switch(release["version"])
            self.assertEqual(instance.release(), release)
            self.assertEqual((instance.state / "v0.2.0.json").stat().st_mode & 0o777, 0o600)
            atomic_json(instance.state / "phase.json", {"phase": "STAGED"})
            self.assertEqual(json.loads((instance.state / "phase.json").read_text())["phase"], "STAGED")

    def test_supported_database_images(self):
        manifest = baseline()
        self.assertEqual(release_identity(manifest, "amd64", "sqlite", local=True)["mode"], "archive")
        with self.assertRaises(OperationError):
            release_identity(manifest, "amd64", "sqlite")
        self.assertEqual(hostname("CLASS.EXAMPLE.NET"), "class.example.net")
        for bad in ("a", "https://school.example.net", "127.0.0.1", "school.example.net/a", "school.example.net:443"):
            with self.subTest(bad=bad), self.assertRaises(OperationError):
                hostname(bad)

    def test_backup_inner_manifest_is_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "backup.zip")
            content = b"synthetic snapshot"
            with ZipFile(path, "w") as backup:
                backup.writestr("db.sqlite3", content)
                backup.writestr("manifest.json", json.dumps({"format": 1, "files": [
                    {"path": "db.sqlite3", "size": len(content), "sha256": hashlib.sha256(content).hexdigest()},
                ]}))
            backup_verify(path, "sqlite")
            with self.assertRaises(OperationError):
                backup_verify(path, "postgresql")

    def test_retention_protects_current_previous_and_active_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            instance = Instance(Path(tmp))
            instance.initialize()
            current = {"version": "v0.3.0"}
            atomic_json(instance.history / ("a" * 32 + ".json"), {
                "phase": "SUCCEEDED", "oldVersion": "v0.2.1", "updatedAt": "2020-01-03T00:00:00Z",
            })
            content = b"existing verified archive"
            groups = [
                ("v0.2.0", "2020-01-01T00:00:00Z"),
                ("v0.2.1", "2020-01-02T00:00:00Z"),
                ("v0.3.0", "2020-01-03T00:00:00Z"),
            ]
            for index, (tag, stamp) in enumerate(groups, start=1):
                identity = f"2020010{index}T000000Z-" + "a" * 12
                (instance.backups / (identity + ".zip")).write_bytes(content)
                atomic_json(instance.backups / (identity + ".json"), {
                    "id": identity, "version": tag, "createdAt": stamp, "database": "sqlite",
                    "size": len(content), "sha256": hashlib.sha256(content).hexdigest(),
                })
            preview = prune_backups(instance, current, {"database": "sqlite"}, 1, apply=False)
            self.assertEqual(preview["eligible"], ["20200101T000000Z-" + "a" * 12])
            self.assertEqual(len(list(instance.backups.glob("*.zip"))), 3)
            prune_backups(instance, current, {"database": "sqlite"}, 1, apply=True)
            self.assertEqual(len(list(instance.backups.glob("*.zip"))), 2)
