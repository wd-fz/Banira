"""CI only. Time the real native CLI inside the disconnected acceptance namespace."""
import argparse
import json
import os
import resource
import subprocess
import tempfile
import time
from pathlib import Path


def disk(path):
    # Peak allocated file bytes in the dedicated scratch tree, excluding Docker's independent store.
    total = 0
    for directory, _, files in os.walk(path):
        for file in files:
            try:
                total += (Path(directory) / file).stat().st_blocks * 512
            except FileNotFoundError:
                pass  # Atomic promotion between sampling and stat.
    return total


def timed(command, directory):
    cpu = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.monotonic()
    initial = peak = disk(directory)
    # A file prevents pipe back-pressure from changing the time measurement.
    with tempfile.TemporaryFile() as log, subprocess.Popen(command, stdout=log) as proc:
        while proc.poll() is None:
            peak = max(peak, disk(directory))
            time.sleep(0.1)
        log.seek(0)
        data = json.load(log)
        if proc.returncode:
            raise RuntimeError(f"CLI acceptance failed: {data.get('errorCode', 'unknown')}")
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return data, {"wallSeconds": round(time.monotonic() - start, 3),
                  "cpuSeconds": round(usage.ru_utime + usage.ru_stime - cpu.ru_utime - cpu.ru_stime, 3),
                  "peakAddedBytes": max(peak, disk(directory)) - initial}


def layers(tree):
    layers = []
    for path in sorted(tree.glob("*/*/platform.json")):
        layers.extend(entry["digest"] for entry in json.loads(path.read_text())["layers"])
    if not layers:
        raise ValueError("No real OCI layers in candidate")
    return layers


def unpack(cli, archive, output):
    return [cli, "offline", "unpack", archive, "--checksum", str(archive) + ".sha256", "--output", output]


def compare(args):
    cli = args.cli.resolve()
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temporary:
        work = Path(temporary)
        original = work / "v1"
        first, full = timed(unpack(cli, args.archive, original), work)
        if not first.get("verified"):
            raise ValueError("Unverified original")
        metadata = json.loads((original / "offline-manifest.json").read_text())
        objects = layers(original)
        command = [cli, "offline", "compact", original, "--output", work]
        compact, build = timed(command, work)
        transport = work / compact["name"]
        # Directory names and timestamps must not enter the deterministic encoding.
        second = work / "again"
        second.mkdir()
        repeated, _ = timed([*command[:-1], second], work)
        if repeated["sha256"] != compact["sha256"]:
            raise ValueError("Packing the same input changed its identity")
        destination = work / "result"
        checked, restore = timed(unpack(cli, transport, destination), work)
        if checked != first or (destination / "offline-manifest.json").read_bytes() != (original / "offline-manifest.json").read_bytes():
            raise ValueError("The content-addressed roundtrip changed the accepted tree")
        if args.transport_dir:
            args.transport_dir.mkdir(mode=0o700)
            for file in (transport, Path(str(transport) + ".sha256")):
                file.rename(args.transport_dir / file.name)
        destination.rename(args.output)
        report = {"version": metadata["version"], "arch": metadata["arch"], "variant": metadata["variant"],
                  "v1": {**full, "size": args.archive.stat().st_size, "expandedBytes": compact["expandedBytes"]},
                  "v2": {**compact, "build": build, "restore": restore},
                  "layerReferences": len(objects), "uniqueLayers": len(set(objects))}
        args.report.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("cli", "archive", "output", "report"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--transport-dir", type=Path)
    compare(parser.parse_args())
