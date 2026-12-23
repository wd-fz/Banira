"""Run via stdin on the read-only candidate, after the synthetic class is graded."""

import gzip
import importlib.metadata
import json
import os
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import sysconfig
import unicodedata
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo


def inventory(variant, packages, commands):
    if variant != "base":
        raise ValueError("Unknown server variant")
    if packages & {"waitress", "pytest", "ruff", "pip", "psycopg-binary", "psycopg-c", "psycopg"}:
        raise ValueError("Development or duplicate package installed")
    if commands & {"pg_dump", "pg_restore", "gcc", "g++", "make", "uv", "curl", "postgres", "initdb", "sqlite3", "pip", "node"}:
        raise ValueError("Unexpected runtime utility")


def contract(variant, python):
    candidates = {"gcc", "g++", "make", "uv", "curl", "postgres", "initdb", "sqlite3", "pip", "node",
                  "pg_dump", "pg_restore"}
    inventory(variant, {name.lower() for name, _ in python}, {cmd for cmd in candidates if shutil.which(cmd)})
    base = Path("/opt/banira")
    for name in ("LICENSE", "release-version", "runtime/cpython-LICENSE", "runtime/wasm-runtime-LICENSE",
                 "runtime/wasm-runtime-NOTICE", "runtime/python-3.12.0.wasm", "backend/ops_wsgi.py",
                 "backend/migrations/env.py", "frontend/dist/sw.js", "frontend/dist-ops/index.html",
                 "sdk/dist/banira.js", "backend/banira/operations_capabilities.json"):
        if not (base / name).is_file() or not (base / name).stat().st_size:
            raise ValueError(f"Required asset missing: {name}")
    for path in base.rglob("*"):
        if (path.is_symlink() or path.name in {"tests", "node_modules", "uv.lock", "pyproject.toml",
                                             "__pycache__", ".git", ".env", ".venv"}
                or path.suffix in {".pem", ".key", ".pyc", ".map", ".sqlite3", ".pgdump"}):
            raise ValueError("Unexpected build or private asset")
    binaries = [Path(sys.executable), *Path("/opt/venv").rglob("*.so"),
                *Path(sysconfig.get_config_var("DESTSHARED")).glob("*.so")]
    dependencies = set()
    for binary in binaries:
        env = os.environ.copy()
        if binary.suffix == ".so":
            # musl resolves Python symbols eagerly even in ldd inspection mode.
            env["LD_PRELOAD"] = sysconfig.get_config_var("INSTSONAME")
        result = subprocess.run(["ldd", str(binary)], capture_output=True, text=True, check=True, env=env)
        for line in result.stdout.splitlines():
            if "not found" in line:
                raise ValueError(f"Unresolved library for {binary.name}")
            if " => " in line:
                dependencies.add(line.strip().split(" => ")[0])
    if not {"libsqlite3.so.0", "libssl.so.3", "libz.so.1"} <= dependencies:
        raise ValueError("Incomplete ABI inventory")
    if "libpq.so.5" in dependencies:
        raise ValueError("Unexpected external database library linkage")
    return sorted(dependencies)


def os_inventory():
    installed = Path("/lib/apk/db/installed")
    if installed.is_file():
        packages = []
        for record in installed.read_text().strip().split("\n\n"):
            fields = {line[0]: line[2:] for line in record.splitlines() if line.startswith(("P:", "V:", "o:"))}
            packages.append([fields["P"], fields.get("o", fields["P"]), fields["V"]])
        return {"apk": sorted(packages)}
    # Debian packages are still measured for the historical reference image.
    packages = subprocess.check_output(
        ["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${binary:Package}\t${source:Package}\t${Version}\n"],
        text=True).splitlines()
    return {"deb": [row.split("\t")[1:] for row in packages if row.startswith("ii ")]}



def probe_image_codecs():
    import pyvips

    source = pyvips.Image.black(16, 16, bands=3)
    png = gzip.decompress(gzip.compress(bytes(source.pngsave_buffer())))
    for image in (pyvips.Image.pngload_buffer(png), pyvips.Image.jpegload_buffer(source.jpegsave_buffer())):
        encoded = image.webpsave_buffer(Q=86, keep=pyvips.ForeignKeep.NONE)
        decoded = pyvips.Image.webpload_buffer(encoded)
        assert (decoded.width, decoded.height) == (16, 16)
        assert len(decoded.write_to_memory()) == 16 * 16 * 3


def probe():

    assert os.getuid() == 10001 and not Path("/var/run/docker.sock").exists()
    assert ssl.create_default_context().get_ca_certs() and socket.getaddrinfo("worker", 5000)
    assert ZoneInfo("Asia/Shanghai") and unicodedata.normalize("NFC", "中文") == "中文"
    probe_image_codecs()
    sqlite = sqlite3.connect(":memory:").execute("SELECT sqlite_version(), sqlite_source_id()").fetchone()
    lib = next(line.split()[-1] for line in Path("/proc/self/maps").read_text().splitlines() if "/libsqlite3.so" in line)
    system = os_inventory()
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
    assert rss and all(system.values()) and python and sqlite[0] == sqlite3.sqlite_version
    variant, recipe = sys.argv[2:]
    if recipe == "reference":
        assert {"waitress"} <= {name.lower() for name, _ in python}
        assert Path("/opt/banira/backend/uv.lock").is_file()
        libraries = []
    else:
        assert recipe == "release"
        libraries = contract(variant, python)
    print(json.dumps(dict(variant=variant, recipe=recipe, elf=libraries, rss_kib=sum(rss), gunicorn_processes=len(rss), python=python, **system,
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
