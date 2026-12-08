#!/usr/bin/env python3
"""Run the v0.3.0 host entry point in deployment compatibility tests."""
from pathlib import Path
import sys

if sys.version_info < (3, 12):
    raise SystemExit("Banira maintenance requires Python 3.12 or newer.")

entry = Path(__file__).resolve()
if entry.parent.name == "fixtures":
    repo = entry.parents[3]
    sys.path[:0] = [str(repo / "deploy"), str(repo / "backend")]
runtime = entry.parent / "runtime"
if runtime.is_dir():
    sys.path.insert(0, str(runtime.resolve()))
source = entry.parent.parent / "backend"
if source.is_dir():
    sys.path.append(str(source))

from lifecycle.cli import main

raise SystemExit(main(default_root=Path(__file__).resolve().parent.parent if Path(__file__).parent.name == "bin" else None))
