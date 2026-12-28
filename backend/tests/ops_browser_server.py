"""Run the production Ops WSGI application with isolated browser-test storage."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from argon2 import PasswordHasher

from banira import create_app as create_business_app
from banira.models import ClassMember, ClassRoom, User, db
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
    bridge_key, bridge_gate = path / "business-key", path / "business-gate"
    bridge_key.write_text(token_hex(32))
    bridge_gate.write_text(instance + "\nenabled\n")
    business_origin = "https://classroom.ops-fixture.test"
    teaching = create_business_app({
        "TESTING": True, "SECRET_KEY": token_hex(32), "DATA_DIR": path / "teaching",
        "DATABASE": path / "teaching.sqlite3", "APP_ORIGIN": business_origin,
        "RESOURCE_ORIGIN": "https://files.ops-fixture.test",
        "OPS_BUSINESS_KEY": bridge_key, "OPS_BUSINESS_GATE": bridge_gate,
    })
    upgraded = teaching.test_cli_runner().invoke(args=["db", "upgrade"])
    if upgraded.exit_code:
        raise RuntimeError(upgraded.output)
    with teaching.app_context():
        teacher_id = token_hex(16)
        db.session.add(User(
            id=teacher_id, username="teacher-browser", username_key="teacher-browser",
            display_name="合成教师", role="teacher", password_hash=token_hex(32),
        ))
        db.session.flush()
        room_id, student_id = token_hex(16), token_hex(16)
        db.session.add(ClassRoom(id=room_id, owner_id=teacher_id, name="运维验收班"))
        db.session.add(User(
            id=student_id, username="ops-pupil", username_key="ops-pupil", created_by=teacher_id,
            display_name="代管学生", role="student", password_hash=token_hex(32),
        ))
        db.session.flush()
        db.session.add(ClassMember(class_id=room_id, student_id=student_id))
        db.session.commit()

    def send(path, headers, body, method):
        assert headers["Host"] == "classroom.ops-fixture.test"
        return teaching.test_client(use_cookies=False).open(
            path, base_url=business_origin, headers=headers, data=body, method=method,
        )

    factor_key = path / "factor.key"
    factor_key.write_text(token_hex(32))
    app = create_app({
        "OPS_FACTOR_KEY": factor_key,
        "OPS_ORIGIN": origin, "OPS_INSTANCE": instance, "OPS_CONTROL": control,
        "OPS_DATABASE": path / "identity.sqlite3", "OPS_STATUS": path, "OPS_REQUESTS": request_directory,
        "OPS_BUSINESS_KEY": bridge_key, "OPS_BUSINESS_SENDER": send, "OPS_APP_ORIGIN": business_origin,
        "OPS_RESOURCE_ORIGIN": "https://files.ops-fixture.test",
    })
    if sys.platform == "win32":
        from werkzeug.serving import run_simple

        run_simple("127.0.0.1", options.port, app, ssl_context=(str(cert), str(key)), threaded=True)
    else:
        # Keep HTTPS connections alive across parallel chunk loads. Werkzeug
        # closes each response and Chromium can exhaust its connection retries.
        from gunicorn.app.base import BaseApplication

        class BrowserServer(BaseApplication):
            def load_config(self):
                self.cfg.set("bind", f"127.0.0.1:{options.port}")
                self.cfg.set("worker_class", "gthread")
                self.cfg.set("threads", 8)
                if "control_socket_disable" in self.cfg.settings:
                    self.cfg.set("control_socket_disable", True)
                self.cfg.set("certfile", str(cert))
                self.cfg.set("keyfile", str(key))

            def load(self):
                return app

        BrowserServer().run()
