import json
import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

from flask import abort, current_app, g, request, send_from_directory
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import safe_join

from .config import origin, resource_settings
from .html_policy import inline_sources
from .http_security import PrivateFlask, transport_headers
from .ingress_proxy import trust_proxy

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
    app = PrivateFlask("banira_resources", static_folder=None)
    app.config.update(resource_settings(overrides))
    app.config["TRUSTED_HOSTS"] = [urlsplit(app.config["RESOURCE_ORIGIN"]).hostname]
    management = (overrides or {}).get("OPS_MANAGEMENT_ORIGIN") or os.getenv("BANIRA_OPS_MANAGEMENT_ORIGIN")
    if management:
        management = origin(management, "BANIRA_OPS_MANAGEMENT_ORIGIN")
        target = urlsplit(management)
        if target.scheme != "https" or target.hostname in {
            urlsplit(app.config[key]).hostname for key in ("RESOURCE_ORIGIN", "APP_ORIGIN")
        }:
            raise RuntimeError("Operations requires a separate trusted HTTPS hostname")
    trust_proxy(app, app.config["RESOURCE_ORIGIN"], resource=True)

    @app.after_request
    def security_headers(response):
        resource = app.config["RESOURCE_ORIGIN"]
        main = " ".join(filter(None, (app.config["APP_ORIGIN"], management)))
        content_policy = (
            f"sandbox allow-scripts; default-src 'none'; script-src {resource}{getattr(g, 'inline_sources', '')}; "
            f"style-src {resource} 'unsafe-inline'; img-src {resource} data:; font-src {resource}; "
            "connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; "
            f"form-action 'none'; frame-ancestors {main}"
        )
        if getattr(g, "python_runner", False):
            sources = f"{resource}/assets/ {resource}/pyodide/"
            content_policy = (
                f"sandbox allow-scripts allow-same-origin; default-src 'none'; "
                f"script-src {sources} 'wasm-unsafe-eval'; worker-src {resource}/assets/; "
                f"connect-src {sources}; frame-ancestors {main}; form-action 'none'; base-uri 'none'"
            )
        response.headers["Content-Security-Policy"] = content_policy
        response.headers["Cache-Control"] = getattr(g, "asset_cache", "no-store")
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        return transport_headers(response, resource)

    @app.get("/python-runner.html", defaults={"folder": "", "name": "python-runner.html"})
    @app.get("/assets/<path:name>", defaults={"folder": "assets"})
    @app.get("/pyodide/<path:name>", defaults={"folder": "pyodide"})
    def python_runner(folder, name):
        if not folder:
            # Fetch metadata is a navigation safeguard. Authorization of the
            # execution channel still checks the exact parent origin and window.
            if request.headers.get("Sec-Fetch-Dest", "iframe") != "iframe":
                abort(404)
            index = Path(app.config["UI_DIR"], "python-runner.html")
            if not index.is_file():
                abort(404)
            g.python_runner = True
            parents = " ".join(filter(None, (app.config["APP_ORIGIN"], management)))
            from markupsafe import escape

            html = index.read_text(encoding="utf-8").replace(
                "<head>", f'<head><meta name="banira-parents" content="{escape(parents)}">', 1,
            )
            return app.response_class(html, mimetype="text/html")
        if folder and Path(name).suffix.lower() not in {".js", ".mjs", ".wasm", ".json", ".zip"}:
            abort(404)
        g.python_runner = True
        if folder == "assets":
            g.asset_cache = "public, max-age=31536000, immutable"
        elif folder == "pyodide":
            g.asset_cache = "public, max-age=86400"
        return send_from_directory(Path(app.config["UI_DIR"], folder), name)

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
        if management:
            source += f"globalThis.__BANIRA_OPS_PARENT_ORIGIN__={json.dumps(management)};\n"
        return app.response_class(source.encode() + path.read_bytes(), mimetype="text/javascript")

    return app
