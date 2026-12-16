import io
import json
import tarfile
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from evidence import checksum, record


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
            cfg = report["Metadata"]["ImageConfig"]
            cfg["rootfs"]["diff_ids"] = identity["diff_ids"] = [checksum(b"layer")]
            identity["config"] = checksum(json.dumps(cfg).encode())
            (root / "vulnerabilities.json").write_text(json.dumps(report))

            def export(content):
                with tarfile.open(root / "image.tar.gz", "w:gz") as archive:
                    for name, data in (("config", json.dumps(cfg).encode()), ("layer", content),
                                       ("manifest.json", b'[{"Config":"config","Layers":["layer"]}]')):
                        info = tarfile.TarInfo(name)
                        info.size = len(data)
                        archive.addfile(info, io.BytesIO(data))

            export(b"layer")
            (root / "runtime.json").write_text("{}")
            bill = root / "sbom.spdx.json"
            bill.write_text(json.dumps(dict(spdxVersion="SPDX-2.3", documentNamespace="fixture",
                                            packages=[{"name": "libsqlite3-0"}])))
            args = root, "base", "amd64", rev, identity, db
            result = record(*args)
            self.assertEqual(result["strict_blocks"], 1)
            for i, value in [(1, "unsupported"), (2, "arm64"), (3, "2" * 64), (4, dict(identity, diff_ids=[]))]:
                with self.assertRaises(ValueError):
                    record(*args[:i], value, *args[i+1:])
            original = bill.read_text()
            for name in ("libpq5", "postgresql-client-18", "psycopg"):
                invalid = json.loads(original)
                invalid["packages"].append({"name": name})
                bill.write_text(json.dumps(invalid))
                with self.assertRaisesRegex(ValueError, "database inventory"):
                    record(*args)
            bill.write_text(original)
            report["Metadata"]["OS"]["Family"] = "alpine"
            (root / "vulnerabilities.json").write_text(json.dumps(report))
            with self.assertRaises(ValueError):
                record(*args)
            bill.write_text(bill.read_text().replace("libsqlite3-0", "sqlite-libs"))
            self.assertEqual(record(*args)["strict_blocks"], 1)
            with self.assertRaises(ValueError):
                record(root, "unsupported", *args[2:])
            export(b"modified")
            with self.assertRaises(ValueError):
                record(*args)
            export(b"layer")
            bill.unlink()
            with self.assertRaises(ValueError):
                record(*args)
