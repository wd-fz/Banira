"""Measure authenticated backup and restore into a second disposable database."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic

MANAGE = [sys.executable, "/opt/banira/scripts/manage.py"]


def snapshot(env):
    with open("/tmp/fingerprint.py", "rb") as fixture:
        return json.loads(subprocess.check_output([sys.executable, "-", "snapshot"], stdin=fixture, env=env))


def timed(*args, env=None):
    started = monotonic()
    subprocess.run([*MANAGE, *args], env=env, check=True, stdout=sys.stderr)
    return monotonic() - started


def rehearse():
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        key = root / "key"
        key.touch(mode=0o600)
        key.write_bytes(os.urandom(32))
        original = snapshot(os.environ)
        target = os.environ.copy()
        target.update(BANIRA_DATA_DIR=scratch, BANIRA_DATABASE=str(root / "restore.sqlite3"))
        if target.get("BANIRA_DATABASE_URL"):
            target["BANIRA_DATABASE_URL"] = target["BANIRA_DATABASE_URL"].rsplit("/", 1)[0] + "/banira_encrypted"
        backup, restore = [], []
        for i in range(3):
            archive = root / f"backup-{i}.enc"
            backup.append(timed("backup", archive, "--key-file", key))
            restore.append(timed("restore", "--yes", archive, "--key-file", key, env=target))
            timed("check-data", env=target)
            if snapshot(target) != original:
                raise ValueError("Restored class fingerprint differs")
        print(json.dumps(dict(backup_seconds=backup, restore_seconds=restore,
                              encrypted_bytes=archive.stat().st_size, fingerprint_verified=True)))


if __name__ == "__main__":
    rehearse()
