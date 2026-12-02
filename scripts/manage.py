"""Run Banira maintenance commands from the repository root."""

import sys
from pathlib import Path

from flask.cli import FlaskGroup


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from banira import create_app

    FlaskGroup(create_app=create_app)()


if __name__ == "__main__":
    main()
