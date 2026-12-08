import json
from sqlalchemy import text
from banira import create_app
from banira.maintenance import pg_matching
from banira.models import db
with create_app().app_context():
    pg_matching("pg_restore")
    exists = db.session.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n"
        " ON c.relnamespace=n.oid WHERE left(n.nspname, 3) <> 'pg_' AND n.nspname <> 'information_schema')"))
    print(json.dumps(dict(empty=not exists)))
