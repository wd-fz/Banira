import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from banira_update_protocol import REQUEST_BYTES, read_file, request_name, timestamp, write_file
from lifecycle.agent import Agent
from lifecycle.host import Instance, OperationError


class AgentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        instance = Instance(Path(temp.name))
        instance.initialize()
        self.clock = datetime(2026, 12, 8, 12, tzinfo=UTC)
        self.settings = {"instanceId": "f" * 32}
        self.release = {"version": "v0.2.0", "mode": "archive", "digest": None, "variant": "base"}
        target = instance.releases / "v0.2.0" / "deploy"
        target.mkdir(parents=True)
        (target / "compose.yaml").touch()
        instance.record(self.release)
        instance.switch(self.release["version"])
        self.agent = Agent(instance, Mock(), self.settings, clock=lambda: self.clock, web_uid=os.getuid())
        self.agent.provision(False)
        self.identity = "d" * 32
        self.request = {"schemaVersion": 1, "requestId": self.identity, "instanceId": self.settings["instanceId"],
                        "action": "update", "actorId": "a" * 32, "expectedCurrentVersion": "v0.2.0",
                        "expectedCurrentDigest": None, "targetVersion": "v0.3.0", "reason": "合成维护窗口",
                        "expectedRevision": None, "notBefore": timestamp(self.clock),
                        "expiresAt": timestamp(self.clock + timedelta(hours=1))}

    def send(self, **changes):
        message = {**self.request, **changes}
        write_file(self.agent.inbox, request_name(message["requestId"], message["action"]), message,
                   replace=False, limit=REQUEST_BYTES)
        records = self.agent.records()
        self.agent.consume(self.release, records)
        return records

    @patch("lifecycle.agent.update")
    def test_approval_pins_digest_and_replay_cannot_change_it(self, update):
        record, = self.send()
        self.assertEqual(record["state"], "PENDING_APPROVAL")
        self.agent.release_candidate = Mock(return_value={"digest": "sha256:" + "e" * 64})
        self.agent.approve(self.identity, self.release)
        approved, = self.send(targetVersion="v9.0.0")
        self.assertEqual(approved["targetVersion"], "v0.3.0")
        self.assertEqual(approved["revision"], 2)
        update.return_value = ({"phase": "SUCCEEDED"}, 0)
        self.agent.execute(self.release, approved)
        self.assertEqual(update.call_args.kwargs["approved_digest"], "sha256:" + "e" * 64)
        self.assertEqual(self.send()[0]["state"], "SUCCEEDED")
        update.assert_called_once()

    def test_absent_invalid_and_expired_requests(self):
        path = self.agent.inbox / request_name(self.identity, "update")
        path.symlink_to(self.agent.policy)
        self.agent.consume(self.release, [])
        self.assertFalse(path.is_symlink())
        self.assertEqual(self.send(command="bad"), [])
        record, = self.send(notBefore=timestamp(self.clock - timedelta(hours=1)), expiresAt=timestamp(self.clock))
        self.assertEqual(record["state"], "EXPIRED")
        with self.assertRaises(OperationError):
            self.agent.approve(self.identity, self.release)

    def test_cancellation_obeys_revision_and_execution_boundary(self):
        self.send()
        record, = self.send(action="cancel", targetVersion=None, expectedRevision=2)
        self.assertEqual(record["state"], "PENDING_APPROVAL")
        record, = self.send(action="cancel", targetVersion=None, expectedRevision=1)
        self.assertEqual(record["state"], "CANCELLED")
        public = read_file(self.agent.outbox / (self.identity + ".json"), REQUEST_BYTES)
        self.assertNotIn("reason", public)
        self.assertNotIn("actorId", public)

    def test_one_pending_and_current_version_conflict(self):
        self.send()
        records = self.send(requestId="c" * 32)
        self.assertEqual(records[-1]["errorCode"], "UPDATE_ALREADY_QUEUED")
        wrong = self.send(requestId="b" * 32, expectedCurrentVersion="v0.1.0")
        self.assertEqual(wrong[-1]["errorCode"], "CURRENT_VERSION_CONFLICT")
