"""A real, isolated Banira HTTP service for the stdio integration test."""

import ipaddress
import secrets
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from banira import create_app  # noqa: E402
from banira.auth import hash_password  # noqa: E402
from banira.jobs import claim, run_job  # noqa: E402
from banira.models import User, db  # noqa: E402


def test_certificate(directory):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Banira Test")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    cert = Path(sys.argv[1])
    cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    secret = Path(directory) / "key.pem"
    secret.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    return str(cert), str(secret)


def work():
    while True:
        time.sleep(0.1)
        with app.app_context():
            lease = claim(("spreadsheet_export",))
            if lease:
                run_job(lease, app.extensions["banira_job_handlers"][lease.kind])


with TemporaryDirectory() as directory:
    with make_server("127.0.0.1", 0, None, threaded=True, ssl_context=test_certificate(directory)) as server:
        site = f"https://127.0.0.1:{server.server_port}"
        app = create_app(
            {
                "SECRET_KEY": secrets.token_hex(32),
                "DATA_DIR": Path(directory),
                "DATABASE": Path(directory) / "class.sqlite3",
                "APP_ORIGIN": site,
                "RESOURCE_ORIGIN": "http://localhost:5001",
                "LOGIN_IP_ATTEMPTS": 500,
            }
        )
        migration = app.test_cli_runner().invoke(args=["db", "upgrade"])
        assert migration.exit_code == 0, migration.output
        with app.app_context():
            for account, role in (
                ("alice", "teacher"),
                ("bob", "teacher"),
                ("initial", "teacher"),
                ("admin", "admin"),
                ("student", "student"),
            ):
                db.session.add(
                    User(
                        username=account,
                        username_key=account,
                        display_name=account,
                        role=role,
                        must_change_password=account == "initial",
                        password_hash=hash_password("synthetic-test-password"),
                    )
                )
            db.session.commit()
        Thread(target=work, daemon=True).start()
        server.app = app
        print(site, flush=True)
        server.serve_forever()
