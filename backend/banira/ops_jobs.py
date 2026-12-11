"""Fixed database and task operations invoked only by the host CLI."""

import json
import re

import click
from sqlalchemy import select, text

from .common import begin_write, iso, now
from .maintenance import check_data
from .models import BackgroundJob, db

KINDS = ("backup", "judge", "publication", "spreadsheet_export")
ID = re.compile(r"[0-9a-f]{32}")


def register(app):
    @app.cli.command("ops-database")
    @click.argument("operation", type=click.Choice(("status", "check", "analyze")))
    def database(operation):
        engine = db.engine.dialect.name
        if operation == "analyze":
            begin_write()
            db.session.execute(text("ANALYZE"))
            db.session.commit()
            click.echo(json.dumps({"ok": True, "operation": operation, "engine": engine}))
            return
        if operation == "check":
            attachments = check_data()
            click.echo(json.dumps({"ok": True, "engine": engine, "attachmentsChecked": attachments}))
            return
        if engine == "sqlite":
            pages = db.session.execute(text("PRAGMA page_count")).scalar()
            size = db.session.execute(text("PRAGMA page_size")).scalar()
            result = {"sizeBytes": pages * size, "connections": None, "lockWaits": None}
        else:
            result = {
                "sizeBytes": db.session.execute(text("SELECT pg_database_size(current_database())")).scalar(),
                "connections": db.session.execute(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database()"
                )).scalar(),
                "lockWaits": db.session.execute(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND wait_event_type='Lock'"
                )).scalar(),
            }
        click.echo(json.dumps({"engine": engine, **result}))

    @app.cli.command("ops-jobs")
    @click.argument("operation", type=click.Choice(("list", "retry")))
    @click.argument("identity", required=False)
    def jobs(operation, identity):
        if operation == "retry":
            if not identity or not ID.fullmatch(identity):
                raise click.ClickException("OPS_INVALID_JOB_ID")
            begin_write()
            row = db.session.get(BackgroundJob, identity)
            if not row or row.kind not in KINDS or row.state != "FAILED":
                raise click.ClickException("OPS_JOB_NOT_RETRYABLE")
            # Each host approval grants one additional attempt, up to the total cap.
            boundary = min(20, row.attempts + 1)
            if boundary <= row.attempts:
                raise click.ClickException("OPS_JOB_RETRY_LIMIT")
            row.max_attempts = boundary
            row.state, row.last_error_code = "QUEUED", None
            row.available_at = now()
            row.updated_at = now()
            row.lease_token = row.lease_until = None
            db.session.commit()
            click.echo(json.dumps({"jobId": row.id, "state": row.state}))
            return
        results = db.session.scalars(select(BackgroundJob).where(
            BackgroundJob.kind.in_(KINDS),
        ).order_by(BackgroundJob.updated_at.desc()).limit(100))
        click.echo(json.dumps({"items": [
            {"id": row.id, "kind": row.kind, "state": row.state, "updatedAt": iso(row.updated_at),
             "attempts": row.attempts, "errorCode": row.last_error_code
             if re.fullmatch(r"[A-Z0-9_]{1,40}", row.last_error_code or "") else None}
            for row in results
        ]}))
