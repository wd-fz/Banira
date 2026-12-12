import base64
import copy
import hashlib
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from assessment import POLICY, assess, canonical, fingerprint
from evidence import validate_database


class IndependentReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", "key"], cwd=self.path, check=True)
        public = subprocess.check_output(["openssl", "pkey", "-in", "key", "-pubout", "-outform", "DER"], cwd=self.path)
        self.row = dict(advisory="synthetic", component="library", version="1", severity="HIGH", fix="")
        self.evidence = dict(arch="arm64", oci={"manifest": fingerprint("oci")}, findings=[self.row])
        self.context = dict(reviewers={"independent": public[-32:]}, applicant="owner",
                            exposure=fingerprint("exposure"), proofs={}, today=date(2026, 5, 3))
        self.decision = dict(
            owner="owner", approver="independent", approved="2026-05-01", expires="2026-05-18",
            rationale="synthetic risk", controls="isolated network", recheck="review on new advisory",
            application_defect=False, exploitable=False, applicable_patch=False, upstream="no-fix", resolution="mitigated")
        for key in ("vendor", "impact", "mitigation"):
            ref = "sha256:" + hashlib.sha256(key.encode()).hexdigest()
            self.context["proofs"][ref] = key.encode()
            self.decision[key] = ref

    def sign(self, **changes):
        decision = dict(self.decision, **changes)
        decision["subject"] = dict(policy=POLICY, evidence=fingerprint(self.evidence), arch="arm64",
                                   manifest=self.evidence["oci"]["manifest"], finding=copy.deepcopy(self.row),
                                   exposure=self.context["exposure"])
        (self.path / "decision").write_bytes(canonical(decision))
        signature = subprocess.check_output(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", "key",
                                             "-in", "decision"], cwd=self.path)
        return dict(decision=decision, signature=base64.b64encode(signature).decode())

    def review(self, envelope):
        return assess(self.evidence, self.row, envelope, **self.context)

    def test_proposal_only(self):
        self.assertEqual(self.review(self.sign()), "mitigated")
        self.assertEqual(self.review(self.sign(resolution="version-mismatch", upstream="not-affected")), "version-mismatch")
        for changes in (dict(approver="owner"), dict(owner="another"), dict(approver="stranger"),
                        dict(expires="2026-05-03"), dict(expires="2027-01-01"), dict(approved="2026-05-05"),
                        dict(exploitable=True), dict(applicable_patch=True), dict(application_defect=True),
                        dict(impact="*"), dict(controls=""), dict(resolution="unknown")):
            with self.subTest(changes), self.assertRaises(ValueError):
                self.review(self.sign(**changes))
        self.context["reviewers"] = {}
        with self.assertRaises(ValueError):
            self.review(self.sign())

    def test_tamper_and_hard_blocks(self):
        for field in ("arch", "exposure", "manifest", "evidence", "policy"):
            envelope = self.sign()
            envelope["decision"]["subject"][field] = "*"
            with self.assertRaises(ValueError):
                self.review(envelope)
        envelope = self.sign()
        envelope["decision"]["rationale"] = "altered"
        with self.assertRaises(ValueError):
            self.review(envelope)
        signed = self.sign()
        self.row["version"] = "2"
        with self.assertRaises(ValueError):
            self.review(signed)
        for changes in (dict(fix="2"), dict(fix="", severity="CRITICAL"), dict(severity="UNKNOWN")):
            self.row.update(changes)
            with self.assertRaises(ValueError):
                self.review(self.sign())
        self.row.update(severity="HIGH")
        self.context["proofs"].clear()
        with self.assertRaises(ValueError):
            self.review(self.sign())

    def test_freshness(self):
        now = datetime(2026, 5, 3, tzinfo=timezone.utc)
        db = dict(version=2, scanner="0.77.0", sha256=fingerprint("db"), updated=now.isoformat())
        validate_database(db, now)
        for changes in (dict(sha256=""), dict(version=1), dict(updated="2026-04-20T00:00:00Z")):
            with self.assertRaises(ValueError):
                validate_database(dict(db, **changes), now)
