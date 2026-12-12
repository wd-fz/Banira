import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from evidence import record


class Binding(unittest.TestCase):
    def test_image_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rev = "1" * 64
            config = "sha256:" + "2" * 64
            identity = dict(manifest="sha256:" + rev, config=config, compressed_bytes=42, diff_ids=[config])
            db = dict(version=2, updated=datetime.now(timezone.utc).isoformat(), scanner="0.77.0", sha256=config)
            report = dict(SchemaVersion=2, ArtifactType="container_image", Metadata={
                "OS": {"Family": "debian"}, "ImageID": config, "ImageConfig": {
                    "architecture": "amd64", "os": "linux", "rootfs": {"diff_ids": [config]},
                    "config": {"Labels": {"org.opencontainers.image.revision": rev}}}},
                Results=[{"Class": "os-pkgs", "Target": "fixture", "Vulnerabilities": [
                    {"VulnerabilityID": "fixture", "PkgName": "x", "Severity": "HIGH", "InstalledVersion": "1"}]}])
            (root / "vulnerabilities.json").write_text(json.dumps(report))
            (root / "image.tar.gz").write_bytes(b"archive")
            (root / "runtime.json").write_text("{}")
            bill = root / "sbom.spdx.json"
            bill.write_text(json.dumps(dict(spdxVersion="SPDX-2.3", documentNamespace="fixture",
                                            packages=[{"name": "libsqlite3-0"}])))
            args = root, "base", "amd64", rev, identity, db
            result = record(*args)
            self.assertEqual(result["strict_blocks"], 1)
            for i, value in [(1, "pg18"), (2, "arm64"), (3, "2" * 64), (4, dict(identity, diff_ids=[]))]:
                with self.assertRaises(ValueError):
                    record(*args[:i], value, *args[i+1:])
            (root / "image.tar.gz").write_bytes(b"modified")
            self.assertNotEqual(record(*args), result)
            bill.unlink()
            with self.assertRaises(ValueError):
                record(*args)
