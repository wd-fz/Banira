"""Review-only policy proposal. No release gate imports decisions or trusts a key from this tree."""

import base64
import binascii
import hashlib
import json
import re
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

POLICY = "banira-review-v1"
IDENTITY = re.compile(r"[a-z0-9][a-z0-9-]{0,38}")
PROOF = re.compile(r"sha256:[0-9a-f]{64}")


def canonical(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True, sort_keys=True, allow_nan=False).encode()


def fingerprint(obj):
    return "sha256:" + hashlib.sha256(canonical(obj)).hexdigest()


def verify(message, signature, public_key):
    # The caller must supply an independently provisioned identity -> Ed25519
    # registry. A proposed exception cannot supply its own trust anchor.
    try:
        raw = base64.b64decode(signature, validate=True)
    except binascii.Error as exc:
        raise ValueError("Malformed signature") from exc
    if len(raw) != 64 or len(public_key) != 32:
        raise ValueError("Invalid Ed25519 data")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "key").write_bytes(bytes.fromhex("302a300506032b6570032100") + public_key)
        (root / "signature").write_bytes(raw)
        (root / "decision").write_bytes(canonical(message))
        result = subprocess.run(["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-keyform", "DER",
                                 "-inkey", "key", "-sigfile", "signature", "-in", "decision"],
                                cwd=tmp, capture_output=True, timeout=10)
        if result.returncode:
            raise ValueError("Approval signature failed")


def assess(evidence, finding, envelope, *, reviewers, applicant, exposure, proofs, today=None):
    """Validate one disposition after evidence.py verification. Never returns a release authorization."""
    decision = envelope["decision"]
    subject = {"policy": POLICY, "evidence": fingerprint(evidence), "arch": evidence["arch"],
               "manifest": evidence["oci"]["manifest"], "exposure": exposure, "finding": finding}
    if (finding not in evidence["findings"] or subject != decision["subject"]
            or not PROOF.fullmatch(exposure) or not PROOF.fullmatch(subject["manifest"])):
        raise ValueError("Scope changed")
    owner, approver = decision["owner"], decision["approver"]
    if (not all(IDENTITY.fullmatch(i) for i in (owner, approver, applicant)) or owner != applicant
            or approver == owner or approver not in reviewers or reviewers.get(owner) == reviewers[approver]):
        raise ValueError("Independent approval required")
    current = today or date.today()
    approved, expires = (date.fromisoformat(decision[key]) for key in ("approved", "expires"))
    if not approved <= current < expires <= approved + timedelta(days=30):
        raise ValueError("Approval outside its review window")
    for name in ("vendor", "impact", "mitigation"):
        reference = decision[name]
        if (not PROOF.fullmatch(reference) or not proofs.get(reference)
                or "sha256:" + hashlib.sha256(proofs[reference]).hexdigest() != reference):
            raise ValueError(f"Missing or changed {name} evidence")
    for name in ("rationale", "controls", "recheck"):
        if not decision[name].strip() or "*" in decision[name]:
            raise ValueError("Missing risk evidence or review condition")
    resolution = decision["resolution"]
    if (decision["exploitable"] is not False or decision["applicable_patch"] is not False
            or decision["application_defect"] is not False or finding["severity"] not in ("CRITICAL", "HIGH")):
        raise ValueError("Hard block or unassessed severity")
    if resolution == "mitigated":
        if finding["severity"] != "HIGH" or finding["fix"] or decision["upstream"] != "no-fix":
            raise ValueError("No exception for an actual critical defect or available fix")
    elif resolution not in ("version-mismatch", "not-affected", "false-positive") or decision["upstream"] != "not-affected":
        raise ValueError("Unknown disposition")
    verify(decision, envelope["signature"], reviewers[approver])
    return resolution
