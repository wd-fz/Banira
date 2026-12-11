"""Authenticate the host reverse proxy before applying trusted forwarding headers."""

from hmac import compare_digest
from ipaddress import ip_address
from pathlib import Path
import os
import re
from urllib.parse import urlsplit

from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.wrappers import Response


def trust_proxy(app, origin, *, resource=False):
    if path := os.getenv("BANIRA_EXTERNAL_PROXY_TOKEN_FILE"):
        key = Path(path).read_bytes().rstrip(b"\n")
        if not re.fullmatch(rb"[a-f0-9]{64}", key):
            raise RuntimeError("Invalid external proxy token file")
        app.wsgi_app = ExternalProxy(app.wsgi_app, origin, key, resource=resource)
    elif hops := app.config["PROXY_HOPS"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0 if resource else hops, x_proto=hops, x_host=hops)


class ExternalProxy:
    def __init__(self, application, origin, key, *, resource):
        parsed = urlsplit(origin)
        self.authority = parsed.netloc
        self.port = str(parsed.port or 443)
        self.probe_path = "/sdk/banira.js" if resource else "/api/v1/health"
        self.key = key
        self.resource = resource
        self.application = ProxyFix(application, x_for=0 if resource else 1, x_proto=1, x_host=1)

    def __call__(self, environ, start_response):
        token = environ.pop("HTTP_X_BANIRA_PROXY_TOKEN", "").encode("latin-1")
        forwarded = environ.get("HTTP_X_FORWARDED_FOR", "")
        local_probe = (
            not token and not forwarded
            and environ.get("REMOTE_ADDR") in ("127.0.0.1", "::1")
            and environ["REQUEST_METHOD"] == "GET" and environ["PATH_INFO"] == self.probe_path
        )
        if not local_probe:
            try:
                ip_address(forwarded)
            except ValueError:
                return Response(status=403)(environ, start_response)
            if not (
                compare_digest(token, self.key)
                and environ.get("HTTP_HOST") == self.authority
                and environ.get("HTTP_X_FORWARDED_HOST") == self.authority
                and environ.get("HTTP_X_FORWARDED_PORT") == self.port
                and environ.get("HTTP_X_FORWARDED_PROTO") == "https"
                and "HTTP_FORWARDED" not in environ
            ):
                return Response(status=403)(environ, start_response)
        else:
            # Container-local Compose health checks do not use proxy credentials.
            for field in ("HTTP_X_FORWARDED_HOST", "HTTP_X_FORWARDED_PROTO", "HTTP_X_FORWARDED_PORT"):
                environ.pop(field, None)
        if self.resource:
            for field in ("HTTP_COOKIE", "HTTP_AUTHORIZATION", "HTTP_PROXY_AUTHORIZATION"):
                environ.pop(field, None)
        return self.application(environ, start_response)
