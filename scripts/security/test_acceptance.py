import tempfile
import unittest
from pathlib import Path

from acceptance import MATRIX, comparison, metrics, reconcile, unique


class Acceptance(unittest.TestCase):
    def test_full_matrix_and_deduplication(self):
        self.assertEqual(len(set(MATRIX)), 6)
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(FileNotFoundError):
            reconcile(Path(folder), "revision", True)
        result = unique([("one", "MEDIUM"), ("one", "HIGH"), ("two", "UNKNOWN")])
        self.assertEqual((result["HIGH"], result["MEDIUM"], result["UNKNOWN"]), (1, 0, 1))

    def test_metrics_reject_an_unverified_restore_or_unpaired_timing(self):
        report = {"oci": {"compressed_bytes": 500}, "expanded_bytes": 1000}
        data = dict(variant="pg18", recipe="release", fingerprint_verified=True, cases_per_batch=3,
                    deb=["x"], python=["y"], elf=["z"], build_ns=1, startup_ns=2, rss_kib=3,
                    wasi_batch_seconds=[1, 3, 2], backup_seconds=[2, 1, 9], restore_seconds=[4, 3, 6])
        measured = metrics(data, report, "release", "pg18")
        self.assertEqual(measured["wasi_cases_per_second"], 1.5)
        self.assertEqual(measured["restore_seconds"], 4)
        for changes in (dict(recipe="reference"), dict(fingerprint_verified=False), dict(variant="base"),
                        dict(backup_seconds=[2]), dict(restore_seconds=[1, float("nan"), 2]), dict(elf=[])):
            with self.assertRaises(ValueError):
                metrics(dict(data, **changes), report, "release", "pg18")
        data.pop("deb")
        with self.assertRaises(ValueError):
            metrics(data, report, "release", "pg18")
        data["apk"] = ["sqlite-libs", "postgresql18-client"]
        self.assertEqual(metrics(data, report, "release", "pg18")["os_packages"], 2)
        first = dict(database="one", metrics=measured)
        second = dict(database="one", metrics=dict(measured, expanded_bytes=800))
        self.assertEqual(comparison(first, second)["expanded_bytes"], -20)
        with self.assertRaises(ValueError):
            comparison(first, dict(second, database="two"))

    def test_registry_proof_binds_staged_content(self):
        import json
        from unittest.mock import patch

        from publish_images import verify_staged_image

        digest, sha = "sha256:" + "1" * 64, "2" * 64
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", GITHUB_SHA=sha):
            path = Path(folder)
            (path / "evidence.json").write_text(json.dumps(dict(arch="amd64", revision=sha, oci={"config": digest})))
            with patch("publish_images.docker") as inspect:
                inspect.return_value = json.dumps({"config": {"digest": digest}})
                verify_staged_image(path, "amd64", digest)
                with self.assertRaises(ValueError):
                    verify_staged_image(path, "arm64", digest)
                inspect.return_value = json.dumps({"config": {"digest": "sha256:" + sha}})
                with self.assertRaises(ValueError):
                    verify_staged_image(path, "amd64", digest)
