import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

from conftest import account
from sqlalchemy import select

from banira.common import begin_write
from banira.jobs import LEASE_DURATION, Handler, JobError, claim, enqueue, finish, heartbeat_path, run_job
from banira.models import BackgroundJob, User, db, identifier


def test_job_lease_and_deduplication_inside_business_transaction(app):
    timestamp = datetime(2026, 1, 12, 8)
    target = {"recordId": identifier()}
    with app.app_context():
        begin_write()
        enqueue("publish", target["recordId"], target, available_at=timestamp)
        db.session.rollback()
        assert db.session.scalar(select(BackgroundJob)) is None

        begin_write()
        job_id = enqueue("publish", target["recordId"], target, available_at=timestamp, max_attempts=2)
        assert enqueue("publish", target["recordId"], target) == job_id
        db.session.commit()
        assert claim(("publish",), clock=lambda: timestamp - timedelta(seconds=1)) is None

    barrier = Barrier(2)

    def compete():
        with app.app_context():
            barrier.wait(timeout=10)
            return claim(("publish",), clock=lambda: timestamp)

    with ThreadPoolExecutor(2) as pool:
        leases = [lease for lease in pool.map(lambda _: compete(), range(2)) if lease is not None]
    assert len(leases) == 1
    first = leases[0]
    effects = []
    handler = Handler(lambda payload: lambda: effects.append(payload))
    with app.app_context():
        timestamp += LEASE_DURATION
        second = claim(("publish",), clock=lambda: timestamp)
        assert second.job_id == first.job_id and second.token != first.token
        assert finish(first, handler, lambda: effects.append("stale"), clock=lambda: timestamp) is False
        assert run_job(second, handler, clock=lambda: timestamp) is True
        assert effects == [target]
        assert db.session.get(BackgroundJob, job_id).state == "SUCCEEDED"
        assert claim(("publish",), clock=lambda: timestamp) is None


def test_job_retries_back_off_and_terminal_recovery_reports_failure(app):
    timestamp = datetime(2026, 1, 12, 8)
    target = {"submissionId": identifier()}
    failures = []

    def unavailable(_payload):
        raise JobError("RUNTIME_UNAVAILABLE")

    handler = Handler(unavailable, lambda payload, code: failures.append((payload, code)))
    with app.app_context():
        begin_write()
        job_id = enqueue("judge", target["submissionId"], target, available_at=timestamp, max_attempts=2)
        db.session.commit()
        assert run_job(claim(("judge",), clock=lambda: timestamp), handler, clock=lambda: timestamp)
        job = db.session.get(BackgroundJob, job_id)
        assert (job.state, job.last_error_code, job.attempts) == ("QUEUED", "RUNTIME_UNAVAILABLE", 1)
        assert claim(("judge",), clock=lambda: timestamp) is None
        timestamp += timedelta(seconds=2)
        claim(("judge",), clock=lambda: timestamp)
        timestamp += LEASE_DURATION
        final = claim(("judge",), clock=lambda: timestamp)
        assert final.exhausted
        assert run_job(final, handler, clock=lambda: timestamp)
        assert failures == [(target, "LEASE_EXPIRED")]
        job = db.session.get(BackgroundJob, job_id)
        assert (job.state, job.last_error_code, job.attempts) == ("FAILED", "LEASE_EXPIRED", 2)


def test_result_callback_failure_rolls_back_and_respects_the_lease(app):
    timestamp = datetime(2026, 1, 12, 8)
    owner = account(app, "job-result-owner", "teacher")

    def broken_result():
        db.session.get(User, owner).display_name = "Incomplete result"
        db.session.flush()
        raise RuntimeError("Synthetic result failure")

    def broken_failure(_payload, _code):
        db.session.get(User, owner).display_name = "Incomplete failure"
        db.session.flush()
        raise RuntimeError("Synthetic terminal callback failure")

    broken = Handler(lambda _: broken_result, broken_failure)
    with app.app_context():
        begin_write()
        job_id = enqueue("example", "result-transaction", {}, available_at=timestamp, max_attempts=2)
        db.session.commit()
        lease = claim(("example",), clock=lambda: timestamp)
        assert run_job(lease, broken, clock=lambda: timestamp)
        job = db.session.get(BackgroundJob, job_id)
        assert (job.state, job.last_error_code, job.attempts) == ("QUEUED", "RESULT_COMMIT_FAILED", 1)
        assert db.session.get(User, owner).display_name == "job-result-owner"
        assert claim(("example",), clock=lambda: timestamp) is None

        timestamp += timedelta(seconds=2)
        retry = claim(("example",), clock=lambda: timestamp)
        assert finish(lease, broken, broken_result, clock=lambda: timestamp) is False
        assert run_job(retry, broken, clock=lambda: timestamp)
        job = db.session.get(BackgroundJob, job_id)
        assert (job.state, job.last_error_code, job.attempts) == ("FAILED", "FAILURE_HANDLER_FAILED", 2)
        assert db.session.get(User, owner).display_name == "job-result-owner"


def test_previous_schema_migrates_without_changing_users(app):
    runner = app.test_cli_runner()
    result = runner.invoke(args=["db", "downgrade", "9c3f6b8a1d24"])
    assert result.exit_code == 0, result.output
    teacher_id = account(app, "original-teacher", "teacher")
    result = runner.invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(args=["worker", "status"])
    assert result.exit_code == 0 and '"states": {}' in result.output, result.output
    with app.app_context():
        assert db.session.get(User, teacher_id).username == "original-teacher"


def test_worker_health_requires_a_recent_heartbeat(app):
    runner = app.test_cli_runner()
    with app.app_context():
        path = heartbeat_path()
        path.parent.mkdir(parents=True, exist_ok=True)
    assert runner.invoke(args=["worker", "status"]).exit_code == 0
    assert runner.invoke(args=["worker", "health"]).exit_code != 0
    path.touch()
    assert runner.invoke(args=["worker", "health"]).exit_code == 0
    for offset in (-60, 30):
        stamp = time.time() + offset
        os.utime(path, (stamp, stamp))
        failed = runner.invoke(args=["worker", "health"])
        assert failed.exit_code != 0 and "heartbeat" in failed.output
