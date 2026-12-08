import json
import os
from flask import current_app
from sqlalchemy import text
from banira import create_app
from banira.models import db
with create_app().app_context():
    size = 0
    for directory, _, files in os.walk(current_app.config["DATA_DIR"], followlinks=False):
        for name in files:
            path = os.path.join(directory, name)
            try:
                size += os.stat(path, follow_symlinks=False).st_size
            except FileNotFoundError:
                pass
    if current_app.config["DATABASE_KIND"] == "postgresql":
        size += db.session.scalar(text("SELECT pg_database_size(current_database())"))
    print(json.dumps(dict(bytes=size)))
