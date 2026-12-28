"""Loopback-only model and CONNECT proxy fixtures for API and browser tests."""

import select
import socket
import ssl
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from threading import Thread

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


class Proxy(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_CONNECT(self):
        self.server.seen.append((self.path, dict(self.headers)))
        if self.path != self.server.expected or (
            getattr(self.server, "require_auth", None)
            and self.headers.get("Proxy-Authorization") != self.server.require_auth
        ):
            self.send_error(403)
            return
        # A rejected TLS certificate can reset the tunnel before either side sends HTTP.
        with (
            socket.create_connection(("127.0.0.1", int(self.path.split(":")[1])), timeout=3) as peer,
            suppress(ConnectionResetError, BrokenPipeError),
        ):
            self.send_response(200)
            self.end_headers()
            while True:
                ready, _, _ = select.select([self.connection, peer], [], [], 3)
                if not ready:
                    return
                for source in ready:
                    data = source.recv(16384)
                    if not data:
                        return
                    (peer if source == self.connection else self.connection).sendall(data)


@contextmanager
def service(handler, tls=None):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as httpd:
        if tls:
            httpd.socket = tls.wrap_socket(httpd.socket, server_side=True)
        httpd.url = f"{'https' if tls else 'http'}://127.0.0.1:{httpd.server_port}"
        httpd.seen = []
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join()


def loopback_certificate(tmp_path):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().issuer_name(name).subject_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=1))
            .not_valid_after(now + timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1")),
                                                        x509.DNSName("localhost")]), False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
            .sign(key, hashes.SHA256()))
    certfile, keyfile = tmp_path / "test.crt", tmp_path / "test.key"
    certfile.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    keyfile.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certfile, keyfile)
    return context, str(certfile)
