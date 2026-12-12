"""Run the production Ops WSGI application with isolated browser-test storage."""

import argparse
import json
import subprocess
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from argon2 import PasswordHasher
from werkzeug.serving import run_simple

from banira_ops import create_app

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, required=True)
options = parser.parse_args()
origin = f"https://localhost:{options.port}"
with TemporaryDirectory(prefix="banira-ops-browser-") as work:
    path = Path(work)
    key, cert = path / "key.pem", path / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
         "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost", "-keyout", key, "-out", cert],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    instance = token_hex(16)
    identity = {
        "id": token_hex(16), "username": "ops-browser", "role": "owner", "active": True,
        "passwordHash": PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1).hash("browser-fixture-ops-only"),
        "generation": token_hex(16), "mfaGeneration": token_hex(16),
    }
    control = path / "control.json"
    request_directory = path / "requests"
    request_directory.mkdir()
    control.write_text(json.dumps({
        "schemaVersion": 1, "instanceId": instance, "enabled": True,
        "origin": origin, "users": {identity["username"]: identity},
    }))
    app = create_app({
        "OPS_ORIGIN": origin, "OPS_INSTANCE": instance, "OPS_CONTROL": control,
        "OPS_DATABASE": path / "identity.sqlite3", "OPS_STATUS": path, "OPS_REQUESTS": request_directory,
    })
    run_simple("127.0.0.1", options.port, app, ssl_context=(str(cert), str(key)), threaded=True)
