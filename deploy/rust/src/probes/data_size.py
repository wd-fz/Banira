import json
import os
from flask import current_app
from banira import create_app
with create_app().app_context():
    size = 0
    for directory, _, files in os.walk(current_app.config["DATA_DIR"], followlinks=False):
        for name in files:
            path = os.path.join(directory, name)
            try:
                size += os.stat(path, follow_symlinks=False).st_size
            except FileNotFoundError:
                pass
    print(json.dumps(dict(bytes=size)))
