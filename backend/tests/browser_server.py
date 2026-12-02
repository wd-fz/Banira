"""Launch two real WSGI services against a migrated, temporary SQLite database."""

import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from werkzeug.serving import make_server

from banira import create_app
from banira.auth import hash_password
from banira.models import User, db
from banira.resources import create_resource_app

main_port = int(os.getenv("BANIRA_TEST_APP_PORT", "4361"))
resource_port = int(os.getenv("BANIRA_TEST_RESOURCE_PORT", "4362"))

with TemporaryDirectory(prefix="banira-browser-") as directory:
    settings = {
        "SECRET_KEY": secrets.token_urlsafe(48),
        "DATA_DIR": Path(directory),
        "DATABASE": Path(directory, "test.sqlite3"),
        "APP_ORIGIN": f"http://localhost:{main_port}",
        "RESOURCE_ORIGIN": f"http://127.0.0.1:{resource_port}",
        "WEBDAV_URL": None,
    }
    app = create_app(settings)
    upgrade = app.test_cli_runner().invoke(args=["db", "upgrade"])
    if upgrade.exit_code != 0:
        raise RuntimeError(upgrade.output) from upgrade.exception
    with app.app_context():
        username = "sample-teacher"
        db.session.add(
            User(
                username=username,
                username_key=username,
                role="teacher",
                display_name="林老师",
                password_hash=hash_password("classroom-initial-2026"),
                must_change_password=True,
            )
        )
        # A second fictional teacher, already past the first sign-in, for the engine-switching test.
        db.session.add(
            User(
                username="engine-teacher",
                username_key="engine-teacher",
                role="teacher",
                display_name="周老师",
                password_hash=hash_password("classroom-engine-2026"),
                must_change_password=False,
            )
        )
        db.session.commit()
    resources = make_server("127.0.0.1", resource_port, create_resource_app(settings), threaded=True)
    Thread(target=resources.serve_forever, daemon=True).start()
    main = make_server("127.0.0.1", main_port, app, threaded=True)
    try:
        main.serve_forever()
    finally:
        resources.shutdown()
