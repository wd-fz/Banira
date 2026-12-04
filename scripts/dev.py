"""Start Banira on localhost with its separate resource origin."""

import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UV = shutil.which("uv")
NPM = shutil.which("npm")
if not UV or not NPM:
    raise SystemExit("Install uv and Node.js first.")

environment = os.environ.copy()
environment.setdefault("BANIRA_SECRET_KEY", secrets.token_urlsafe(48))
environment.setdefault("BANIRA_APP_ORIGIN", "http://localhost:3000")
environment.setdefault("BANIRA_RESOURCE_ORIGIN", "http://127.0.0.1:5001")
options = {"cwd": ROOT, "env": environment}
backend = [UV, "run", "--directory", "backend"]
sdk = [NPM, "--prefix", "sdk"]
frontend = [NPM, "--prefix", "frontend"]

subprocess.run([*sdk, "run", "build"], check=True, **options)
subprocess.run([*frontend, "run", "build"], check=True, **options)
subprocess.run([*backend, "flask", "--app", "banira:create_app", "db", "upgrade"], check=True, **options)
processes = []
try:
    processes.append(subprocess.Popen([*backend, "waitress-serve", "--listen=127.0.0.1:5000", "wsgi:app"], **options))
    processes.append(subprocess.Popen([*backend, "waitress-serve", "--listen=127.0.0.1:5001", "resource_wsgi:app"], **options))
    processes.append(subprocess.Popen([*backend, "python", "../scripts/manage.py", "worker", "run"], **options))
    processes.append(subprocess.Popen([*frontend, "run", "dev", "--", "--port", "3000", "--strictPort"], **options))
    print("Banira http://localhost:3000", flush=True)
    while all(process.poll() is None for process in processes):
        try:
            processes[-1].wait(timeout=1)
        except subprocess.TimeoutExpired:
            continue
    sys.exit(next((process.returncode for process in processes if process.returncode), 0))
except KeyboardInterrupt:
    pass
finally:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
