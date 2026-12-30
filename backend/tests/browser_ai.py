"""Isolated first-run school for Playwright. Bind ephemeral sockets before announcing them."""

import base64
import json
import os
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread

from flask import Flask, request
from sqlalchemy import select
from werkzeug.serving import make_server

from banira import create_app
from banira.jobs import claim, run_job
from banira.models import Preference, User, db

# Share the same fictional records and HTTP helpers as the API tests.
sys.path.insert(0, str(Path(__file__).parent))
from ai_network import Proxy, loopback_certificate, service  # noqa: E402
from conftest import account  # noqa: E402
from test_ai_reports import papers  # noqa: E402

upstream = Flask("fixture")


@upstream.post("/v1/chat/completions")
def completion():
    body = request.get_json()
    assert request.headers["Authorization"] == "Bearer synthetic-model-key"
    assert body["reasoning_effort"] == "high" and "max_tokens" not in body
    document = json.loads(body["messages"][1]["content"])
    assert body["max_completion_tokens"] == (1024 if "message" in document else 2500)
    if "papers" in document:
        content = json.dumps({"comments": [
            {"index": item["index"], "comment": "请用具体例子练习 K1。"} for item in document["papers"]
        ]})
    elif "step" in document:
        content = json.dumps({"hint": "先观察最小输入。", "question": "哪个变量发生了变化？"})
    elif "graded" in document:
        content = "从 K1 的两个不同实例开始讲评。"
    else:
        content = "OK"
    return {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 100, "completion_tokens": 50}}


@upstream.post("/v1/moderations")
def moderation():
    assert request.get_json()["model"] == "school-review"
    assert "reasoning_effort" not in request.get_json()
    return {"results": [{"flagged": False}]}


def serve():
    with TemporaryDirectory(prefix="banira-ai-web-") as directory:
        serve_school(Path(directory))


def serve_school(directory):
    proxied = sys.argv[1] in {"md3e", "html"}
    tls, os.environ["SSL_CERT_FILE"] = loopback_certificate(directory)
    with (
        make_server("127.0.0.1", 0, upstream, threaded=True, ssl_context=tls if proxied else None) as model,
        make_server("127.0.0.1", 0, None, threaded=True) as server,
        service(Proxy) as proxy,
    ):
        proxy.expected = f"127.0.0.1:{model.server_port}"
        proxy.require_auth = "Basic " + base64.b64encode(b"school:synthetic-proxy-password").decode()
        origin = f"http://localhost:{server.server_port}"
        app = create_app({
            "SECRET_KEY": secrets.token_urlsafe(48), "DATA_DIR": Path(directory),
            "DATABASE": Path(directory, "test.sqlite3"), "APP_ORIGIN": origin,
            "RESOURCE_ORIGIN": f"http://127.0.0.1:{server.server_port}", "WEBDAV_URL": None,
        })
        server.app = app
        upgrade = app.test_cli_runner().invoke(args=["db", "upgrade"])
        if upgrade.exit_code:
            raise RuntimeError(upgrade.output) from upgrade.exception
        account(app, "web-admin", "admin")
        _, _, _, _, path = papers(app)
        with app.app_context():
            for key in db.session.scalars(select(User.id)):
                db.session.add(Preference(user_id=key, ui_engine=sys.argv[1], animations=False))
            db.session.commit()
        stop = Event()

        def worker():
            while not stop.wait(0.1):
                with app.app_context():
                    if task := claim(("ai_request",)):
                        run_job(task, app.extensions["banira_job_handlers"]["ai_request"])

        for run in (server.serve_forever, model.serve_forever, worker):
            Thread(target=run, daemon=True).start()
        endpoint = ("https" if proxied else "http") + f"://127.0.0.1:{model.server_port}/v1"
        print(json.dumps({"url": origin, "api": endpoint, "proxy": proxy.url if proxied else "", "path": path}), flush=True)
        sys.stdin.readline()
        stop.set()
        server.shutdown()
        model.shutdown()


if __name__ == "__main__":
    serve()
