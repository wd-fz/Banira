"""Run via stdin on the read-only candidate, after the synthetic class is graded."""

import gzip
import importlib.metadata
import io
import json
import os
import socket
import sqlite3
import ssl
import subprocess
import sys
import unicodedata
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

from PIL import Image


def probe():
    assert os.getuid() == 10001 and not Path("/var/run/docker.sock").exists()
    assert ssl.create_default_context().get_ca_certs() and socket.getaddrinfo("worker", 5000)
    assert ZoneInfo("Asia/Shanghai") and unicodedata.normalize("NFC", "中文") == "中文"
    data = io.BytesIO()
    Image.new("RGB", (16, 16)).save(data, "PNG")
    assert Image.open(io.BytesIO(gzip.decompress(gzip.compress(data.getvalue())))).size == (16, 16)
    sqlite = sqlite3.connect(":memory:").execute("SELECT sqlite_version(), sqlite_source_id()").fetchone()
    lib = next(line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines() if "/libsqlite3.so" in line)
    packages = subprocess.check_output(
        ["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${binary:Package}\t${source:Package}\t${Version}\n"],
        text=True).splitlines()
    deb = [row.split("\t")[1:] for row in packages if row.startswith("ii ")]
    python = sorted((pkg.name, pkg.version) for pkg in importlib.metadata.distributions())
    # Read the Gunicorn processes, excluding the measurement process itself.
    rss = []
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if b"gunicorn" in (proc / "cmdline").read_bytes():
                rss.append(next(int(line.split()[1]) for line in (proc / "status").read_text().splitlines()
                                if line.startswith("VmRSS:")))
        except (FileNotFoundError, ProcessLookupError):
            continue
    assert rss and deb and python and sqlite[0] == sqlite3.sqlite_version
    print(json.dumps(dict(rss_kib=sum(rss), gunicorn_processes=len(rss), deb=deb, python=python,
                          sqlite_version=sqlite[0], sqlite_source=sqlite[1], sqlite_library=lib,
                          tls=ssl.OPENSSL_VERSION, interpreter=sys.version)))


def benchmark():
    from banira import create_app
    from banira.sandbox import isolated_batch

    samples = []
    with create_app().app_context():
        for _ in range(3):
            started = monotonic()
            results = isolated_batch("print(int(input()) * 2)", ["3\n", "4\n", "5\n"], started + 45)
            samples.append(monotonic() - started)
            assert [(x.status, x.stdout.strip()) for x in results] == [("ok", str(i)) for i in (6, 8, 10)]
    print(json.dumps({"wasi_batch_seconds": samples, "cases_per_batch": 3}))


if __name__ == "__main__":
    {"probe": probe, "benchmark": benchmark}[sys.argv[1]]()
