"""Generate and validate release-manifest.json from the packaged release."""

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy"))

from lifecycle.manifest import MANIFEST, archive_name, make_manifest  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--images", type=Path)
    args = parser.parse_args()
    config = Config()
    config.set_main_option("script_location", str(ROOT / "backend/migrations"))
    revision = ScriptDirectory.from_config(config).get_current_head()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    timestamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    images = json.loads(args.images.read_text()) if args.images else None
    manifest = make_manifest(args.version, commit, timestamp, revision,
                             args.directory / archive_name(args.version), images)
    (args.directory / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
