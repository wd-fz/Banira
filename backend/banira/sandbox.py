"""Run a student's Python program in isolation, to grade programming questions.

The program runs in CPython compiled to WebAssembly (WASI) under wasmtime.
Nothing on the server is reachable from inside: no directory is mounted, the
network does not exist for it, its memory is capped, and an epoch deadline
stops it after a time limit. Its input is a temporary file holding only the
test's stdin; its output is collected in memory, and anything past the cap
is dropped rather than written anywhere.

The runtime is a single pinned file, installed with `manage.py python install`.
Only the verified module is cached, in process memory. Compiled cache files
are native code and must never be trusted as input.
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
from functools import lru_cache
from math import ceil, isfinite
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
    partial = None
    digest = hashlib.sha256()
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            partial = Path(output.name)
            with urllib.request.urlopen(url, timeout=120) as response:
                while chunk := response.read(1 << 20):
                    if output.tell() + len(chunk) > 32 << 20:
                        raise RuntimeError("Python 运行时文件过大。")
                    digest.update(chunk)
                    output.write(chunk)
        if digest.hexdigest() != RUNTIME_SHA256:
            raise RuntimeError("Python 运行时校验失败，文件可能不完整或被篡改。")
        partial.chmod(0o644)
        partial.replace(path)
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)
    return path


def _engine(path, *, trusted_module=None):
    import wasmtime

    key = str(path)
    with _lock:
        if key in _loaded:
            return _loaded[key]
        if not path.is_file():
            return None
        config = wasmtime.Config()
        config.epoch_interruption = True
        config.cranelift_opt_level = "none"
        engine = wasmtime.Engine(config)
        if trusted_module is not None:
            # Only read from the parent's anonymous stdin pipe, never from files or job input.
            module = wasmtime.Module.deserialize(engine, trusted_module)
        else:
            with path.open("rb") as source:
                wasm = source.read((32 << 20) + 1)
            if hashlib.sha256(wasm).hexdigest() != RUNTIME_SHA256:
                raise RuntimeError("Python 运行时文件与固定版本不符。")
            try:
                module = wasmtime.Module(engine, wasm)
            except wasmtime.WasmtimeError as exc:
                raise RuntimeError("Python 运行时不可用。") from exc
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


# Only the guest CPython runs this fixed entry point. Keep the source in a separate
# argument and compile it unchanged so syntax errors retain the student's line numbers.
_QUIET_INPUT = """import builtins, sys
builtins.input = (lambda read: lambda prompt='', /: read())(builtins.input)
exec(compile(sys.argv.pop(), '<string>', 'exec'), {'__name__': '__main__'})
"""


def run(code, stdin="", *, seconds=None, memory_mb=None, output_limit=None, ignore_prompts=False):
    from flask import current_app

    config = current_app.config
    return execute(runtime_path(), code, stdin, seconds or config["PYTHON_TIMEOUT"],
                   memory_mb or config["PYTHON_MEMORY_MB"], output_limit or config["PYTHON_OUTPUT_LIMIT"],
                   ignore_prompts=ignore_prompts)


def execute(path, code, stdin, seconds, memory_mb, output_limit, *, ignore_prompts=False):
    if (not isfinite(seconds) or not 0 < seconds <= 110
            or not 0 < memory_mb <= 1024 or not 0 < output_limit <= 1 << 20):
        return Result("unavailable")
    try:
        import wasmtime

        loaded = _engine(path)
    except (ImportError, OSError, RuntimeError, ValueError):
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
        args = [_QUIET_INPUT, code] if ignore_prompts else [code]
        wasi.argv = ["python", "-I", "-S", "-X", "utf8", "-c", *args]
        wasi.env = [("PYTHONHASHSEED", "0"), ("PYTHONIOENCODING", "utf-8")]
        wasi.stdin_file = str(source)
        wasi.stdout_custom = collect("stdout")
        wasi.stderr_custom = collect("stderr")
        with wasmtime.Store(engine) as store, wasmtime.Linker(engine) as linker:
            store.set_limits(memory_size=memory_mb * 1024 * 1024, memories=1, instances=1, tables=2)
            store.set_epoch_deadline(max(1, ceil(seconds / TICK)))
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


@lru_cache(maxsize=1)
def _compiled(path):
    loaded = _engine(path)
    if loaded is None:
        raise RuntimeError("Python 运行时不可用。")
    return bytes(loaded[1].serialize())


def isolated_batch(code, inputs, deadline, *, ignore_prompts=False):
    from flask import current_app

    config = current_app.config
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    runtime = runtime_path().resolve()
    try:
        artifact = _compiled(runtime)
    except (ImportError, OSError, ValueError, RuntimeError):
        return [Result("unavailable")] * len(inputs)
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    request = json.dumps({
        "code": code, "inputs": inputs, "seconds": config["PYTHON_TIMEOUT"],
        "memory": config["PYTHON_MEMORY_MB"], "output": config["PYTHON_OUTPUT_LIMIT"],
        "cpuSeconds": ceil(remaining), "ignorePrompts": ignore_prompts,
    }).encode() + b"\n" + artifact
    # No application settings, database connection or expected test output go to the runner.
    environment = {name: os.environ[name] for name in ("SystemRoot", "WINDIR") if name in os.environ}
    environment["RAYON_NUM_THREADS"] = "1"
    with tempfile.TemporaryDirectory(prefix="banira-judge-") as folder:
        environment.update(TMPDIR=folder, TEMP=folder, TMP=folder)
        result = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve()), str(runtime)],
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


def test_result(result, expected, *, capture=False):
    """Classify the sandbox output. Keep bounded diagnostics only for teacher reviews."""
    passed = result.status == "ok" and same_output(result.stdout, expected)
    if result.status == "ok":
        verdict = "AC" if passed else "WA"
    elif result.status == "timeout":
        verdict = "TLE"
    elif result.status == "output_limit":
        verdict = "OLE"
    else:
        exception = result.stderr.rstrip().split("\n")[-1]
        verdict = "CE" if exception.startswith(("SyntaxError:", "IndentationError:", "TabError:")) else "RE"
    check = {"passed": passed, "status": result.status, "verdict": verdict}
    if capture:
        limit = 1024
        check["stdout"] = result.stdout[:limit]
        check["stderr"] = result.stderr[-limit:]
        check["truncated"] = (result.status == "output_limit" or len(result.stdout) > limit
                              or len(result.stderr) > limit)
    return check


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
    config = json.loads(sys.stdin.buffer.readline())
    limit_child_resources(config["cpuSeconds"])
    runtime = Path(sys.argv[1])
    _engine(runtime, trusted_module=sys.stdin.buffer.read())
    results = [
        asdict(execute(runtime, config["code"], data, config["seconds"], config["memory"], config["output"],
                       ignore_prompts=config["ignorePrompts"]))
        for data in config["inputs"]
    ]
    print(json.dumps(results), flush=True)
    # Wasmtime can finish dropping custom output callbacks on its runtime threads.
    # Keep the interpreter alive through process exit so those callbacks never
    # enter Python while it is being finalized.
    os._exit(0)
