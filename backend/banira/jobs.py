"""Database-backed work. Domain services enqueue jobs inside their own write transactions."""

import json
import os
import re
from collections.abc import Callable
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from signal import SIGTERM, signal
from threading import Event

import click
from flask import current_app
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.exc import OperationalError

from .common import iso, now, write
from .models import BackgroundJob, db, identifier

LEASE_DURATION = timedelta(minutes=5)
JobPayload = dict[str, str]
ApplyResult = Callable[[], None]


class JobError(Exception):
    """An expected failure identified by a short, non-sensitive error code."""

    def __init__(self, code: str, *, retryable: bool = True):
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,39}", code):
            raise ValueError("Invalid job error code")
        super().__init__(code)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class Handler:
    # Run slow operations before applying writes. Close any read transaction before doing slow work.
    run: Callable[[JobPayload], ApplyResult | None]
    on_failure: Callable[[JobPayload, str], None] | None = None


@dataclass(frozen=True)
class Lease:
    job_id: str
    kind: str
    token: str
    payload: JobPayload
    exhausted: bool


def enqueue(kind: str, dedupe_key: str, payload: JobPayload, *, available_at=None, max_attempts=3):
    """Call under Banira's write lock. Reusing a key with the same payload returns the existing job."""
    if (
        not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", kind)
        or not re.fullmatch(r"[a-zA-Z0-9:_-]{1,120}", dedupe_key)
        or not 1 <= max_attempts <= 10
        or len(payload) > 8
        or any(
            not re.fullmatch(r"[a-z][a-zA-Z0-9_]{0,39}", key) or not re.fullmatch(r"[a-f0-9]{32}", value)
            for key, value in payload.items()
        )
    ):
        raise ValueError("A background job must contain only internal record IDs")
    existing = db.session.scalar(
        select(BackgroundJob).where(BackgroundJob.kind == kind, BackgroundJob.dedupe_key == dedupe_key)
    )
    if existing:
        if existing.payload != payload:
            raise ValueError("The job key belongs to a different payload")
        return existing.id
    timestamp = now()
    job = BackgroundJob(
        id=identifier(),
        kind=kind,
        dedupe_key=dedupe_key,
        payload=payload,
        available_at=available_at or timestamp,
        max_attempts=max_attempts,
        created_at=timestamp,
        updated_at=timestamp,
    )
    db.session.add(job)
    return job.id


@write
def claim(kinds: tuple[str, ...], *, clock=now):
    """A short transaction shared by SQLite and PostgreSQL workers."""
    if not kinds:
        return None
    timestamp = clock()
    job = db.session.scalar(
        select(BackgroundJob)
        .where(
            BackgroundJob.kind.in_(kinds),
            or_(
                and_(BackgroundJob.state == "QUEUED", BackgroundJob.available_at <= timestamp),
                and_(BackgroundJob.state == "RUNNING", BackgroundJob.lease_until <= timestamp),
            ),
        )
        .order_by(
            case({kind: index for index, kind in enumerate(kinds)}, value=BackgroundJob.kind),
            BackgroundJob.available_at,
            BackgroundJob.id,
        )
        .limit(1)
    )
    if job is None:
        return None
    exhausted = job.attempts >= job.max_attempts
    if not exhausted:
        job.attempts += 1
    job.state = "RUNNING"
    job.lease_token = identifier()
    job.lease_until = timestamp + LEASE_DURATION
    job.updated_at = timestamp
    return Lease(job.id, job.kind, job.lease_token, job.payload, exhausted)


@write
def finish(lease: Lease, handler: Handler, result=None, failure=None, *, clock=now):
    timestamp = clock()
    job = db.session.get(BackgroundJob, lease.job_id)
    if (
        job is None
        or job.state != "RUNNING"
        or job.lease_token != lease.token
        or job.lease_until <= timestamp
    ):
        return False
    if failure is None:
        if result is not None:
            result()
        job.state = "SUCCEEDED"
        job.last_error_code = None
    else:
        job.last_error_code = failure.code
        if failure.retryable and job.attempts < job.max_attempts:
            job.state = "QUEUED"
            job.available_at = timestamp + timedelta(seconds=min(60, 2**job.attempts))
        else:
            if handler.on_failure is not None:
                try:
                    with db.session.begin_nested():
                        handler.on_failure(lease.payload, failure.code)
                except OperationalError:
                    raise
                except Exception:
                    job.last_error_code = "FAILURE_HANDLER_FAILED"
                    current_app.logger.error("Job failure callback failed id=%s kind=%s", lease.job_id, lease.kind)
            job.state = "FAILED"
    job.updated_at = timestamp
    job.lease_token = None
    job.lease_until = None
    return True


def run_job(lease: Lease, handler: Handler, *, clock=now):
    result = None
    failure = None
    try:
        if lease.exhausted:
            raise JobError("LEASE_EXPIRED", retryable=False)
        result = handler.run(lease.payload)
    except JobError as error:
        failure = error
    except Exception:
        failure = JobError("WORKER_ERROR")
        current_app.logger.error("Job execution failed id=%s kind=%s", lease.job_id, lease.kind)
    finally:
        db.session.remove()
    try:
        return finish(lease, handler, result, failure, clock=clock)
    except JobError as error:
        # Domain checks in the final write can detect conflicts after slow preparation.
        # The failed write has rolled back. Recheck the lease before recording failure.
        return finish(lease, handler, failure=error, clock=clock)
    except OperationalError:
        # The write can be recovered after the lease expires when the database is available.
        raise
    except Exception:
        current_app.logger.error("Job result transaction failed id=%s kind=%s", lease.job_id, lease.kind)
        # A separate transaction rechecks the lease token after the failed write rolled back.
        return finish(lease, handler, failure=JobError("RESULT_COMMIT_FAILED"), clock=clock)


def work(app, stop, handlers, poll_interval):
    kinds = tuple(handlers)
    maintenance = os.getenv("BANIRA_MAINTENANCE_FILE")
    while not stop.is_set():
        if maintenance and Path(maintenance).is_file():
            stop.wait(poll_interval)
            continue
        try:
            with app.app_context():
                lease = claim(kinds) if kinds else None
                if lease is not None:
                    run_job(lease, handlers[lease.kind])
                    offset = kinds.index(lease.kind) + 1
                    kinds = kinds[offset:] + kinds[:offset]
                    continue
        except OperationalError:
            app.logger.warning("Background worker database is temporarily unavailable")
        stop.wait(poll_interval)


def heartbeat_path():
    return current_app.config["DATA_DIR"] / "private" / "worker-heartbeat"


def latest_heartbeat():
    try:
        timestamp = heartbeat_path().stat().st_mtime
    except OSError:
        return None
    return datetime.fromtimestamp(timestamp, timezone.utc).replace(tzinfo=None)


def worker_online(heartbeat, stamp):
    return bool(heartbeat and stamp - timedelta(seconds=45) <= heartbeat <= stamp + timedelta(seconds=5))


def install_cli(app):
    @app.cli.group("worker")
    def worker():
        """Run and inspect durable background tasks."""

    @worker.command("health")
    def health():
        # Read from the actual queue using a bounded query, even when it is empty.
        db.session.execute(select(BackgroundJob.id).limit(1)).first()
        if not worker_online(latest_heartbeat(), now()):
            raise click.ClickException("Worker heartbeat is missing or outside the health window.")

    @worker.command("status")
    def status():
        states = dict(
            db.session.execute(
                select(BackgroundJob.state, func.count()).group_by(BackgroundJob.state)
            ).all()
        )
        overdue = db.session.scalar(
            select(func.min(BackgroundJob.available_at)).where(
                BackgroundJob.state == "QUEUED", BackgroundJob.available_at <= now()
            )
        )
        click.echo(json.dumps({"states": states, "oldestReadyAt": iso(overdue), "lastHeartbeatAt": iso(latest_heartbeat())}))

    @worker.command("run")
    @click.option("--concurrency", type=click.IntRange(1, 8), default=1, envvar="BANIRA_WORKER_CONCURRENCY")
    @click.option("--poll-interval", type=click.FloatRange(0.1, 30), default=1.0)
    def run(concurrency, poll_interval):
        stop = Event()
        previous = signal(SIGTERM, lambda *_: stop.set())
        handlers = app.extensions["banira_job_handlers"]
        try:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                workers = [
                    pool.submit(work, app, stop, handlers, poll_interval) for _ in range(concurrency)
                ]
                try:
                    while not stop.is_set():
                        try:
                            heartbeat = heartbeat_path()
                            heartbeat.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                            heartbeat.touch(mode=0o600)
                        except OSError:
                            app.logger.warning("Worker cannot update its heartbeat file")
                        done, _ = wait(workers, timeout=15, return_when=FIRST_EXCEPTION)
                        for future in done:
                            future.result()
                finally:
                    stop.set()
        finally:
            signal(SIGTERM, previous)
