import os
from pathlib import Path
from uuid import uuid4

from flask import abort, g, jsonify, request, send_from_directory
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash

from .auth import login_manager
from .common import ApiError, error_response, handle_db_error, role_required
from .config import ROOT, config
from .http_security import PrivateFlask, RequestJSON, ambiguous_fields, transport_headers
from .ingress_proxy import trust_proxy
from .models import db
from .ops_permit import actor as ops_actor
from .ops_permit import admit as admit_operations
from .ops_permit import finish as finish_operations
from .ops_wire import HEADER as OPS_HEADER
from .storage import inspect_settings

csrf = CSRFProtect()
migrate = Migrate()


def create_app(overrides=None):
    app = PrivateFlask(__name__, static_folder=None)
    app.json = RequestJSON(app)
    app.config.update(config(overrides))
    inspect_settings(app.config)
    app.logger.setLevel(app.config["LOG_LEVEL"])
    business_wsgi = app.wsgi_app
    trust_proxy(app, app.config["APP_ORIGIN"])
    public_wsgi = app.wsgi_app
    bridge_configured = app.config.get("OPS_BUSINESS_KEY") or os.getenv("BANIRA_OPS_BUSINESS_KEY_FILE")
    if bridge_configured:
        def isolated_proxy(environ, start_response):
            # Operations traffic is admitted independently below. Invalid signed
            # requests cannot enter any public route or retrieve a business session.
            server = business_wsgi if "HTTP_" + OPS_HEADER.upper().replace("-", "_") in environ else public_wsgi
            return server(environ, start_response)
        app.wsgi_app = isolated_proxy
    app.extensions["banira_dummy_hash"] = generate_password_hash(uuid4().hex)
    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db, directory=str(ROOT / "backend" / "migrations"))
    with app.app_context():
        timeout = app.config["BUSY_TIMEOUT_MS"]

        @event.listens_for(db.engine, "connect")
        def sqlite_settings(connection, _record):
            cursor = connection.cursor()
            try:
                cursor.execute(f"PRAGMA busy_timeout={int(timeout)}")
                cursor.execute("PRAGMA trusted_schema=OFF")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode")
                if cursor.fetchone()[0] != "wal":
                    cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=FULL")
            finally:
                cursor.close()

    @app.before_request
    def request_context():
        g.request_id = uuid4().hex
        maintenance = os.getenv("BANIRA_MAINTENANCE_FILE")
        if maintenance and Path(maintenance).is_file() and request.path != "/api/v1/health":
            if request.path.startswith("/api/"):
                response = error_response(ApiError(503, "MAINTENANCE", "系统维护中，请稍后重新连接。"))
            else:
                response = app.response_class(
                    "<!doctype html><html lang=zh-CN><meta charset=utf-8>"
                    "<meta name=viewport content='width=device-width, initial-scale=1'>"
                    "<title>Banira 系统维护</title><h1>系统维护中</h1><p>请稍后重新连接。</p>",
                    status=503, mimetype="text/html",
                )
            response.headers["Retry-After"] = "60"
            response.headers["Cache-Control"] = "no-store"
            return response
        if request.path.startswith("/api/") and request.is_json:
            request.max_content_length = app.config["MAX_JSON_BYTES"]
        if bridge_configured:
            admit_operations()
        if not ops_actor() and request.path.startswith("/api/") and request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("Origin")
            if origin and origin != app.config["APP_ORIGIN"]:
                raise ApiError(403, "BAD_ORIGIN", "请求来源未获允许。")

        if request.path.startswith("/api/") and ambiguous_fields(form=True):
            raise ApiError(400, "BAD_REQUEST", "请求字段重复。")

    check_default_csrf = app.config.get("WTF_CSRF_CHECK_DEFAULT", True)
    app.config["WTF_CSRF_CHECK_DEFAULT"] = False
    csrf.init_app(app)

    @app.before_request
    def verify_csrf():
        if check_default_csrf and app.config["WTF_CSRF_ENABLED"] and not ops_actor():
            csrf.protect(apply_exemptions=True)

    @app.errorhandler(CSRFError)
    def csrf_failed(_error):
        return error_response(ApiError(403, "CSRF_FAILED", "表单验证已过期，请重试。"))

    @app.errorhandler(HTTPException)
    def http_error(error):
        if not request.path.startswith("/api/"):
            return error
        messages = {
            400: ("BAD_REQUEST", "请求格式无效。"),
            404: ("NOT_FOUND", "找不到该记录。"),
            405: ("METHOD_NOT_ALLOWED", "该请求方法不可用。"),
            413: ("FILE_TOO_LARGE", "上传内容超过大小限制。"),
            415: ("BAD_REQUEST", "请求格式不受支持。"),
        }
        code, message = messages.get(error.code, ("INTERNAL_ERROR", "服务暂时无法完成操作。"))
        return error_response(ApiError(error.code, code, message))

    app.register_error_handler(ApiError, error_response)
    app.register_error_handler(OperationalError, handle_db_error)

    @app.after_request
    def response_headers(response):
        finish_operations(response)
        if app.config["SESSION_COOKIE_NAME"].startswith("__Host-") and "banira_session" in request.cookies:
            # Never authenticate from the legacy name on HTTPS.
            response.delete_cookie("banira_session", path="/", secure=True, httponly=True, samesite="Lax")
        resource = app.config["RESOURCE_ORIGIN"]
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        # 'wasm-unsafe-eval' lets the in-browser Python (MicroPython, Pyodide) compile
        # its WebAssembly; it does not allow eval() or new Function() for JavaScript.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
            f"frame-src {resource}; form-action 'self'"
        )
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Request-Id"] = getattr(g, "request_id", uuid4().hex)
        return transport_headers(response, app.config["APP_ORIGIN"])

    @app.get("/api/v1/health")
    def health():
        try:
            revision = db.session.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
        except OperationalError:
            revision = None
        if not revision:
            raise ApiError(503, "DATABASE_NOT_READY", "作业数据库尚未完成迁移。")
        return jsonify(status="ok")

    @app.get("/api/v1/python-runner")
    @role_required()
    def python_runner():
        return {"url": f"{app.config['RESOURCE_ORIGIN']}/python-runner.html"}

    from .analytics import bp as analytics_bp
    from .api import (
        account,
        admin,
        admin_updates,
        ai,
        ai_admin,
        ai_reports,
        bank,
        classes,
        editor,
        exports,
        homework,
        live,
        practice,
        schedule,
        school,
        spreadsheet,
        student,
        teacher,
    )
    from .cli import register_cli
    from .jobs import install_cli
    from .judging import handler as judge_handler
    from .mcp import register as register_mcp
    from .ops_jobs import register as register_operations_cli

    for blueprint in (
        account.bp, admin.bp, ai_admin.bp, ai_reports.bp, ai.bp, bank.bp, classes.bp, editor.bp, homework.bp, live.bp, practice.bp,
        schedule.bp, spreadsheet.bp, exports.bp,
        teacher.bp, student.bp, analytics_bp, admin_updates.bp,
    ):
        app.register_blueprint(blueprint, url_prefix="/api/v1")
    register_mcp(app, csrf)
    register_cli(app)
    register_operations_cli(app)
    app.extensions["banira_job_handlers"] = {
        "close_attempt": student.close_handler, "judge": judge_handler, "publication": schedule.handler, "backup": admin.backup_handler,
        "practice": practice.handler, "first_program": student.first_program_handler,
        "ai_request": ai.handler, "ai_expiry": ai.expiry_handler,
        "school_import": school.handler,
        "spreadsheet_export": exports.handler, "spreadsheet_expiry": exports.expiry_handler,
    }
    install_cli(app)

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def ui(path):
        if path.startswith("api/"):
            abort(404)
        directory = Path(app.config["UI_DIR"])
        if path.startswith("assets/"):
            response = send_from_directory(directory, path)
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return response
        if path and "." in path.split("/")[-1]:
            return send_from_directory(directory, path)
        if not (directory / "index.html").exists():
            return "Banira frontend has not been built.", 503
        response = send_from_directory(directory, "index.html")
        response.headers["Cache-Control"] = "no-cache"
        return response

    return app
