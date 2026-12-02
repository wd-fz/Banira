import json
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

from flask import Flask, abort, current_app, g, send_from_directory
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import safe_join

from .config import resource_settings
from .html_policy import inline_sources

RESOURCE_TYPES = {
    ".html": "text/html",
    ".htm": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}


def signer():
    return URLSafeTimedSerializer(current_app.config["RESOURCE_KEY"], salt="banira-homework-resource-v1")


def resource_link(version, status="loading"):
    if not version.entry:
        return None
    capability = signer().dumps({"version": version.id, "scope": "public"})
    return {
        "url": f"{current_app.config['RESOURCE_ORIGIN']}/work/{version.id}/{capability}/{quote(version.entry)}",
        "status": status,
    }


def create_resource_app(overrides=None):
    app = Flask("banira_resources", static_folder=None)
    app.config.update(resource_settings(overrides))
    app.config["TRUSTED_HOSTS"] = [urlsplit(app.config["RESOURCE_ORIGIN"]).hostname]
    if hops := app.config["PROXY_HOPS"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=hops, x_host=hops)

    @app.after_request
    def security_headers(response):
        resource = app.config["RESOURCE_ORIGIN"]
        main = app.config["APP_ORIGIN"]
        response.headers["Content-Security-Policy"] = (
            f"sandbox allow-scripts; default-src 'none'; script-src {resource}{getattr(g, 'inline_sources', '')}; "
            f"style-src {resource} 'unsafe-inline'; img-src {resource} data:; font-src {resource}; "
            "connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; "
            f"form-action 'none'; frame-ancestors {main}"
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        return response

    @app.get("/work/<version>/<capability>/<path:name>")
    def homework(version, capability, name):
        kind = RESOURCE_TYPES.get(Path(name).suffix.lower())
        if not kind or len(capability) > 256 or not re.fullmatch(r"[a-f0-9]{32}", version):
            abort(404)
        try:
            allowed = signer().loads(capability, max_age=app.config["RESOURCE_TTL"])
        except BadSignature:
            abort(404)
        if allowed != {"version": version, "scope": "public"}:
            abort(404)
        folder = Path(app.config["PUBLIC_DIR"], version)
        response = send_from_directory(folder, name, mimetype=kind)
        if kind == "text/html":
            source = safe_join(str(folder), name)
            if source:
                g.inline_sources = inline_sources(Path(source))
        return response

    @app.get("/sdk/banira.js")
    def sdk():
        path = Path(app.config["SDK_FILE"])
        if not path.is_file():
            abort(404)
        source = f"globalThis.__BANIRA_PARENT_ORIGIN__={json.dumps(app.config['APP_ORIGIN'])};\n"
        return app.response_class(source.encode() + path.read_bytes(), mimetype="text/javascript")

    return app
