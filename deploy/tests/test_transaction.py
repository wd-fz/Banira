import os
import secrets
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from lifecycle.host import Instance, OperationError
from lifecycle.operations import read_journal
from lifecycle.transaction import assert_idle, failed, new_journal, prepare_gate, resume, set_gate, transition, update


class TransactionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.instance = Instance(Path(temporary.name))
        self.instance.initialize()
        self.docker = Mock(instance=self.instance)
        self.release = {"version": "v0.2.0", "digest": None, "mode": "legacy", "schema": "92530ab46fa1"}
        self.instance.record(self.release)
        self.settings = {"origins": {}, "database": "sqlite", "postgresMajor": None}
        self.journal = new_journal(self.instance, self.release)
        prepare_gate(self.instance)

    def test_resume_before_cutover_never_starts_compose(self):
        for phase in ("CHECKING", "PREFLIGHT", "STAGED"):
            transition(self.instance, self.journal, phase)
            result, code = resume(self.instance, self.docker, self.settings)
            self.assertEqual((result["phase"], code), ("FAILED_SAFE", 0))
        self.assertEqual(self.docker.mock_calls, [])

    def test_unknown_schema_stays_in_maintenance(self):
        for phase in ("MAINTENANCE", "BACKING_UP", "BACKUP_VERIFIED", "SWITCHING", "MIGRATING", "VERIFYING"):
            set_gate(self.instance, True)
            transition(self.instance, self.journal, phase, targetVersion="v0.3.0")
            self.docker.app.return_value = {"schema": "unknown"}
            result, code = resume(self.instance, self.docker, self.settings)
            self.assertEqual((result["phase"], code), ("RECOVERY_REQUIRED", 5))
            self.assertTrue((self.instance.config / "maintenance" / "enabled").is_file())
            self.docker.compose.assert_not_called()
            with self.assertRaisesRegex(OperationError, "Inspect banira status"):
                assert_idle(self.instance)

    @patch("lifecycle.transaction.verify")
    @patch("lifecycle.transaction.start")
    def test_backup_failure_with_unchanged_schema_recovers_old_service(self, start, verify):
        target = self.instance.releases / "v0.2.0" / "deploy"
        target.mkdir(parents=True)
        (target / "compose.yaml").touch()
        set_gate(self.instance, True)
        transition(self.instance, self.journal, "BACKING_UP")
        self.docker.app.return_value = {"schema": self.release["schema"]}
        failed(self.instance, self.docker, self.release, self.settings, self.journal, "BACKUP_HASH")
        self.assertEqual(read_journal(self.instance)["phase"], "FAILED_SAFE")
        self.assertFalse((self.instance.config / "maintenance" / "enabled").exists())
        verify.assert_called_once()
        start.assert_called_once_with(self.docker, self.release, staged=True)

    def test_disk_and_download_fail_before_cutover(self):
        from types import SimpleNamespace
        from urllib.error import URLError

        options = SimpleNamespace(version="v0.3.0", channel="stable", manifest=None, proof=None,
                                  dry_run=False, require_attestation=False, local_build=True)
        self.docker.app.return_value = {"bytes": 1234}
        with patch("lifecycle.transaction.source") as source:
            source.return_value.manifest.side_effect = URLError("offline")
            result, code = update(self.instance, self.docker, self.release, self.settings, options)
            self.assertEqual((result["phase"], result["errorCode"], code), ("FAILED_SAFE", "UPDATE_SOURCE_UNAVAILABLE", 4))
            source.return_value.manifest.side_effect = None
            source.return_value.manifest.return_value = {
                "version": "v0.3.0", "schemaRevision": "fe51b93d2c40", "images": None,
                "archive": {"size": 10, "sha256": "a" * 64},
                "upgrade": {"minimumVersion": "v0.2.0", "manualMigration": False},
            }
            self.docker.doctor_space.side_effect = OperationError("DISK_SPACE", exit_code=3)
            result, code = update(self.instance, self.docker, self.release, self.settings, options)
            self.assertEqual((result["phase"], result["errorCode"], code), ("FAILED_SAFE", "DISK_SPACE", 3))
        self.docker.compose.assert_not_called()
        self.assertFalse((self.instance.config / "maintenance" / "enabled").exists())

    def test_killed_process_releases_lock_and_preserves_phase(self):
        child_code = """
import sys
from lifecycle.host import Instance
from lifecycle.transaction import new_journal, transition
instance = Instance(sys.argv[1])
with instance.locked(sys.argv[2]):
    release = instance.release("v0.2.0")
    transition(instance, new_journal(instance, release), sys.argv[3])
    print("ready", flush=True)
    sys.stdin.read()
"""
        project = "banira-test-" + secrets.token_hex(8)
        for phase in ("CHECKING", "PREFLIGHT", "STAGED", "MAINTENANCE", "BACKING_UP", "BACKUP_VERIFIED",
                      "SWITCHING", "MIGRATING", "VERIFYING"):
            with self.subTest(phase=phase), subprocess.Popen(
                [sys.executable, "-c", child_code, str(self.instance.root), project, phase],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=os.environ,
            ) as process:
                self.assertEqual(process.stdout.readline(), "ready\n")
                try:
                    with self.assertRaises(OperationError), self.instance.locked(project):
                        self.fail("Second process acquired the deployment project")
                finally:
                    process.kill()
                    process.wait(timeout=10)
                with self.instance.locked(project):
                    self.assertEqual(read_journal(self.instance)["phase"], phase)
        Path("/tmp", f"banira-compose-{project}.lock").unlink()
