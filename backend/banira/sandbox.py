"""Run a student's Python program in isolation, to grade programming questions.

The program runs in CPython compiled to WebAssembly (WASI) under wasmtime.
Nothing on the server is reachable from inside: no directory is mounted, the
network does not exist for it, its memory is capped, and an epoch deadline
stops it after a time limit. Its input is a temporary file holding only the
test's stdin; its output is collected in memory, and anything past the cap
is dropped rather than written anywhere.

The runtime is a single pinned file, installed with `manage.py python install`.
Its compiled form is cached next to it, so a run starts in tens of milliseconds.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request
from dataclasses import asdict, dataclass
from math import ceil
from pathlib import Path
from time import monotonic

RUNTIME_URL = (
    "https://github.com/vmware-labs/webassembly-language-runtimes/releases/download/"
    "python%2F3.12.0%2B20231211-040d5a6/python-3.12.0.wasm"
)
RUNTIME_SHA256 = "e5dc5a398b07b54ea8fdb503bf68fb583d533f10ec3f930963e02b9505f7a763"
TICK = 0.05

_lock = threading.Lock()
_loaded: dict = {}


@dataclass
class Result:
    status: str  # "ok", "error", "timeout", "output_limit", "unavailable"
    stdout: str = ""
    stderr: str = ""


def runtime_path():
    from flask import current_app

    return Path(current_app.config["PYTHON_WASM"])


def install(path=None, url=RUNTIME_URL):
    """Downloads the pinned runtime and checks it byte for byte."""
    path = Path(path or runtime_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=120) as response, partial.open("wb") as output:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
            output.write(chunk)
    if digest.hexdigest() != RUNTIME_SHA256:
        partial.unlink(missing_ok=True)
        raise RuntimeError("Python 运行时校验失败，文件可能不完整或被篡改。")
    partial.replace(path)
    return path


def _engine(path):
    import wasmtime

    key = str(path)
    with _lock:
        if key in _loaded:
            return _loaded[key]
        if not path.is_file():
            return None
        config = wasmtime.Config()
        config.epoch_interruption = True
        engine = wasmtime.Engine(config)
        cache = path.with_name(path.name + "." + RUNTIME_SHA256[:12] + ".cwasm")
        module = None
        if cache.is_file():
            try:
                module = wasmtime.Module.deserialize_file(engine, str(cache))
            except Exception:
                module = None
        if module is None:
            if hashlib.sha256(path.read_bytes()).hexdigest() != RUNTIME_SHA256:
                raise RuntimeError("Python 运行时文件与固定版本不符。")
            module = wasmtime.Module.from_file(engine, str(path))
            try:
                with tempfile.NamedTemporaryFile(dir=cache.parent, delete=False) as staged:
                    temporary = Path(staged.name)
                    try:
                        staged.write(module.serialize())
                        staged.close()
                        temporary.replace(cache)
                    finally:
                        temporary.unlink(missing_ok=True)
            except OSError:
                pass
        # One clock for every run: each store's deadline counts these ticks.
        ticker = threading.Event()

        def tick():
            while not ticker.wait(TICK):
                engine.increment_epoch()

        threading.Thread(target=tick, name="banira-python-epoch", daemon=True).start()
        _loaded[key] = (engine, module)
        return _loaded[key]


def available():
    try:
        return _engine(runtime_path()) is not None
    except Exception:
        return False


def run(code, stdin="", *, seconds=None, memory_mb=None, output_limit=None):
    from flask import current_app

    config = current_app.config
    return execute(runtime_path(), code, stdin, seconds or config["PYTHON_TIMEOUT"],
                   memory_mb or config["PYTHON_MEMORY_MB"], output_limit or config["PYTHON_OUTPUT_LIMIT"])


def execute(path, code, stdin, seconds, memory_mb, output_limit):
    import wasmtime

    try:
        loaded = _engine(path)
    except RuntimeError:
        loaded = None
    if loaded is None:
        return Result("unavailable")
    engine, module = loaded
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    exceeded = False

    def collect(name):
        def write(data):
            nonlocal exceeded
            room = output_limit - len(buffers[name])
            if len(data) > room:
                exceeded = True
            if room > 0:
                buffers[name] += data[:room]
            return len(data)

        return write

    with tempfile.TemporaryDirectory(prefix="banira-run-") as folder:
        source = Path(folder) / "stdin"
        source.write_text(stdin, encoding="utf-8")
        wasi = wasmtime.WasiConfig()
        wasi.argv = ["python", "-I", "-S", "-X", "utf8", "-c", code]
        wasi.env = [("PYTHONHASHSEED", "0"), ("PYTHONIOENCODING", "utf-8")]
        wasi.stdin_file = str(source)
        wasi.stdout_custom = collect("stdout")
        wasi.stderr_custom = collect("stderr")
        with wasmtime.Store(engine) as store, wasmtime.Linker(engine) as linker:
            store.set_limits(memory_size=memory_mb * 1024 * 1024)
            store.set_epoch_deadline(max(1, round(seconds / TICK)))
            store.set_wasi(wasi)
            linker.define_wasi()
            status = "ok"
            try:
                linker.instantiate(store, module).exports(store)["_start"](store)
            except wasmtime.ExitTrap as exit:
                status = "ok" if exit.code == 0 else "error"
            except wasmtime.Trap as trap:
                status = "timeout" if trap.trap_code == wasmtime.TrapCode.INTERRUPT else "error"
            except wasmtime.WasmtimeError:
                status = "error"
    text = {name: bytes(value).decode("utf-8", "replace") for name, value in buffers.items()}
    return Result("output_limit" if exceeded else status, text["stdout"], text["stderr"])


def isolated_batch(code, inputs, deadline):
    from flask import current_app

    config = current_app.config
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    request = json.dumps({
        "code": code, "inputs": inputs, "seconds": config["PYTHON_TIMEOUT"],
        "memory": config["PYTHON_MEMORY_MB"], "output": config["PYTHON_OUTPUT_LIMIT"],
        "cpuSeconds": ceil(remaining),
    }).encode()
    # No application settings, database connection or expected test output go to the runner.
    environment = {name: os.environ[name] for name in ("SystemRoot", "WINDIR") if name in os.environ}
    environment["RAYON_NUM_THREADS"] = "1"
    with tempfile.TemporaryDirectory(prefix="banira-judge-") as folder:
        environment.update(TMPDIR=folder, TEMP=folder, TMP=folder)
        result = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve()), str(runtime_path().resolve())],
            input=request, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=environment, cwd=folder, timeout=remaining, check=False,
        )
    if result.returncode != 0:
        current_app.logger.warning("Judge sandbox child exited with status %s", result.returncode)
        return [Result("unavailable")] * len(inputs)
    try:
        output = [Result(**item) for item in json.loads(result.stdout)]
    except (ValueError, TypeError):
        return [Result("unavailable")] * len(inputs)
    return output if len(output) == len(inputs) else [Result("unavailable")] * len(inputs)


def same_output(actual, expected):
    """Compares program output as a judge does: line by line, ignoring trailing spaces and blank lines at the end."""

    def lines(text):
        rows = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
        while rows and not rows[-1]:
            rows.pop()
        return rows

    return lines(actual) == lines(expected)


def limit_child_resources(cpu_seconds):
    try:
        import resource
    except ImportError:
        return
    for key, maximum in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 128), (resource.RLIMIT_CPU, cpu_seconds)):
        soft, hard = resource.getrlimit(key)
        bound = min(limit for limit in (maximum, soft, hard) if limit != resource.RLIM_INFINITY)
        resource.setrlimit(key, (bound, bound))


if __name__ == "__main__":
    config = json.load(sys.stdin.buffer)
    limit_child_resources(config["cpuSeconds"])
    runtime = Path(sys.argv[1])
    results = [
        asdict(execute(runtime, config["code"], data, config["seconds"], config["memory"], config["output"]))
        for data in config["inputs"]
    ]
    print(json.dumps(results), flush=True)
    # Wasmtime can finish dropping custom output callbacks on its runtime threads.
    # Keep the interpreter alive through process exit so those callbacks never
    # enter Python while it is being finalized.
    os._exit(0)
