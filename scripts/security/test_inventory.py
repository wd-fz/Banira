import json
import tempfile
import unittest
from pathlib import Path

from inventory import IMAGES, compare


class ImageInventory(unittest.TestCase):
    def test_duplicates_and_incomplete_snapshots(self):
        with tempfile.TemporaryDirectory() as root:
            before, after = (Path(root) / name for name in ("before", "after"))
            with self.assertRaises(FileNotFoundError):
                compare(before, after)
            for directory in (before, after):
                for name in IMAGES:
                    arch = name.split("-")[-1]
                    rows = [{"Severity": severity, "VulnerabilityID": "synthetic",
                             "PkgName": "fixture", "InstalledVersion": "1"}
                            for severity in ("MEDIUM", "HIGH")]
                    report = {"SchemaVersion": 2, "ArtifactType": "container_image", "Metadata": {
                        "OS": {"Family": "alpine"}, "ImageID": "fixture", "ImageConfig": {"architecture": arch}},
                        "Results": [{"Class": "os-pkgs", "Vulnerabilities": rows if directory == before else []}]}
                    (directory / name).mkdir(parents=True)
                    (directory / name / "current.json").write_text(json.dumps(report))
            result = compare(before, after)
            self.assertEqual(result["before"]["unique"]["HIGH"], 1)
            self.assertEqual(result["before"]["unique"]["MEDIUM"], 0)
            self.assertEqual(set(IMAGES), {"image-base-amd64", "image-base-arm64", "dns-image-amd64", "dns-image-arm64"})
            self.assertEqual(len(result["advisories"]["synthetic"]["before"]), 2 * len(IMAGES))
            self.assertEqual(result["advisories"]["synthetic"]["state"], "gone")
            self.assertEqual(result["after"]["unique"]["HIGH"], 0)
