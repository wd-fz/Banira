"""Bundle the checked-out source with the production builds and pinned grading runtime."""

import argparse
import gzip
import hashlib
import io
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?")


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def permissions(member, epoch):
    member.uid = member.gid = 0
    member.uname = member.gname = "root"
    member.mode = 0o755 if member.isdir() or member.mode & 0o111 else 0o644
    member.mtime = epoch
    return member


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Version tag such as v0.1.0 or v0.1.0-rc.1")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not VERSION.fullmatch(args.version):
        parser.error("Use a version tag such as v0.1.0 or v0.1.0-rc.1.")

    for name in ("frontend/dist/index.html", "frontend/dist/lite.html", "frontend/dist/python-runner.html",
                 "frontend/dist-ops/index.html", "sdk/dist/banira.js",
                 "examples/conditional-branches.zip"):
        if not (ROOT / name).is_file():
            parser.error(f"Missing {name}. Build the production frontend, SDK and sample ZIP first.")

    sys.path.insert(0, str(ROOT / "backend"))
    from banira.sandbox import RUNTIME_SHA256, RUNTIME_URL, install

    runtime = ROOT / "runtime" / "python-3.12.0.wasm"
    if not runtime.is_file():
        install(runtime)
    if digest(runtime) != RUNTIME_SHA256:
        parser.error("The packaged Python runtime does not match the pinned SHA-256.")

    notices = {}
    tag = RUNTIME_URL.split("/releases/download/", 1)[1].split("/", 1)[0]
    license_root = f"https://raw.githubusercontent.com/vmware-labs/webassembly-language-runtimes/refs/tags/{tag}"
    for name, url in {
        "wasm-runtime-LICENSE": f"{license_root}/LICENSE",
        "wasm-runtime-NOTICE": f"{license_root}/NOTICE",
        "cpython-LICENSE": "https://raw.githubusercontent.com/python/cpython/v3.12.0/LICENSE",
    }.items():
        with urlopen(url, timeout=30) as response:
            notices[name] = response.read()

    tracked = subprocess.check_output(["git", "ls-files", "-z", "--cached"], cwd=ROOT).split(b"\0")
    files = [Path(os.fsdecode(path)) for path in tracked if path]
    builds = [Path("frontend/dist"), Path("frontend/dist-ops"), Path("sdk/dist"), Path("examples/conditional-branches.zip"),
              runtime.relative_to(ROOT)]
    parents = {parent for path in files + builds for parent in path.parents}
    name = f"banira-{args.version}"
    epoch = int(subprocess.check_output(["git", "log", "-1", "--format=%ct"], cwd=ROOT))

    def metadata(member):
        return permissions(member, epoch)

    args.output.mkdir(parents=True, exist_ok=True)
    bundle = args.output / f"{name}.tar.gz"
    with (bundle.open("wb") as compressed, gzip.GzipFile(filename="", fileobj=compressed, mode="wb", mtime=epoch) as stream,
          tarfile.open(fileobj=stream, mode="w") as archive):
        for path in sorted(parents) + files:
            archive.add(ROOT / path, (Path(name) / path).as_posix(), recursive=False, filter=metadata)
        for path in builds:
            archive.add(ROOT / path, f"{name}/{path}", filter=metadata)
        content = (args.version + "\n").encode("ascii")
        version_file = tarfile.TarInfo(f"{name}/release-version")
        version_file.size = len(content)
        archive.addfile(metadata(version_file), io.BytesIO(content))
        for filename, content in notices.items():
            item = tarfile.TarInfo(f"{name}/runtime/{filename}")
            item.size = len(content)
            archive.addfile(metadata(item), io.BytesIO(content))
    bundle.with_suffix(".gz.sha256").write_text(f"{digest(bundle)}  {bundle.name}\n", encoding="ascii")
    print(bundle)


if __name__ == "__main__":
    main()
