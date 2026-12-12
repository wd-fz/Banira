"""Asynchronous marking of immutable full-code answers."""

from subprocess import TimeoutExpired
from time import monotonic

from flask import current_app
from sqlalchemy import func, select

from .common import now
from .jobs import Handler, JobError, enqueue
from .models import Answer, AnswerKey, Grade, JudgeRun, Question, Submission, db, identifier
from .sandbox import isolated_batch, same_output

KIND = "programming_full"


def queue(submission):
    generation = db.session.scalar(
        select(func.max(JudgeRun.generation)).where(JudgeRun.submission_id == submission.id)
    ) or 0
    task = JudgeRun(
        id=identifier(), submission_id=submission.id, generation=generation + 1, state="QUEUED", created_at=now(),
    )
    db.session.add(task)
    submission.judge_pending = True
    enqueue("judge", task.id, {"runId": task.id})


def update_totals(submission):
    units = list(db.session.scalars(
        select(Grade.units).select_from(Answer)
        .join(Grade, Grade.answer_id == Answer.id).where(Answer.submission_id == submission.id)
    ))
    pending = any(value is None for value in units)
    submission.status = "PENDING_REVIEW" if pending else "GRADED"
    submission.total_units = None if pending else sum(units)
    submission.revision += 1


def apply_grades(run_id, results, error=None):
    task = db.session.get(JudgeRun, run_id)
    if task is None or task.state != "QUEUED":
        return
    task.state = "FAILED" if error else "SUCCEEDED"
    task.results = {"error": error} if error else results
    submission = db.session.get(Submission, task.submission_id)
    latest = db.session.scalar(select(func.max(JudgeRun.generation)).where(JudgeRun.submission_id == submission.id))
    if not submission.judge_pending or task.generation != latest:
        return
    for answer_id, result in results.items():
        grade = db.session.get(Grade, answer_id)
        if grade.revision != result["revision"] or grade.grader_id is not None or grade.ops_grader_id is not None:
            continue
        submission.objective_units += result["scoreUnits"] - ((grade.detail or {}).get("autoScoreUnits") or 0)
        grade.units = result["scoreUnits"]
        grade.detail = {"tests": result["tests"], "autoScoreUnits": result["scoreUnits"]}
        grade.graded_at = now()
        grade.revision += 1
    if error:
        grades = db.session.scalars(
            select(Grade).join(Answer, Answer.id == Grade.answer_id).join(Question, Question.id == Answer.question_id)
            .where(Answer.submission_id == submission.id, Question.kind == KIND, Grade.grader_id.is_(None), Grade.ops_grader_id.is_(None))
        )
        for grade in grades:
            if grade.units is None:
                grade.detail = {"tests": [], "unavailable": True, "error": error}
    submission.judge_pending = False
    update_totals(submission)


def grade_tests(code, tests, deadline):
    units, checks = 0, []
    if not code or not code.strip():
        return units, [{"passed": False, "status": "skipped", "verdict": "WA"} for _ in tests]
    try:
        results = isolated_batch(code, [test["input"] for test in tests], deadline)
    except (TimeoutError, TimeoutExpired):
        raise JobError("JUDGE_BUDGET", retryable=False) from None
    except OSError:
        raise JobError("PYTHON_UNAVAILABLE") from None
    for test, result in zip(tests, results, strict=True):
        passed = result.status == "ok" and same_output(result.stdout, test["output"])
        if result.status == "unavailable":
            raise JobError("PYTHON_UNAVAILABLE")
        if result.status == "ok":
            verdict = "AC" if passed else "WA"
        elif result.status == "timeout":
            verdict = "TLE"
        elif result.status == "output_limit":
            verdict = "OLE"
        else:
            exception = result.stderr.rstrip().split("\n")[-1]
            verdict = "CE" if exception.startswith(("SyntaxError:", "IndentationError:")) else "RE"
        if passed:
            units += test["scoreUnits"]
        checks.append({"passed": passed, "status": result.status, "verdict": verdict})
    return units, checks


def process(payload):
    run_id = payload["runId"]
    task = db.session.get(JudgeRun, run_id)
    if task is None or task.state != "QUEUED":
        return None
    rows = db.session.execute(
        select(Answer.id, Answer.value, Grade.revision, AnswerKey.rule)
        .join(Question, Question.id == Answer.question_id)
        .join(Grade, Grade.answer_id == Answer.id)
        .join(AnswerKey, AnswerKey.question_id == Question.id)
        .where(Answer.submission_id == task.submission_id, Question.kind == KIND, Grade.grader_id.is_(None), Grade.ops_grader_id.is_(None))
        .order_by(Question.position)
    ).all()
    db.session.remove()
    deadline = monotonic() + current_app.config["JUDGE_SECONDS"]
    results = {}
    for answer_id, code, revision, rule in rows:
        units, checks = grade_tests(code, rule["tests"], deadline)
        results[answer_id] = {"scoreUnits": units, "tests": checks, "revision": revision}
    return lambda: apply_grades(run_id, results)


handler = Handler(process, lambda payload, error: apply_grades(payload["runId"], {}, error))
