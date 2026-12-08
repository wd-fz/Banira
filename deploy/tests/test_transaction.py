import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from lifecycle.host import Instance, OperationError
from lifecycle.operations import read_journal
from lifecycle.transaction import assert_idle, failed, new_journal, prepare_gate, resume, set_gate, transition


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
