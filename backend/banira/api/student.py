from hashlib import sha256
from typing import Annotated, Any

from flask import Blueprint, current_app, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import func, select

from ..common import ApiError, Input, audit, iso, not_found, now, page_of, payload, role_required, write
from ..hwf import SUBJECTIVE, canonical
from ..judging import KIND as FULL_PYTHON
from ..judging import queue as queue_judge
from ..models import (
    Answer,
    AnswerKey,
    Assignment,
    AssignmentStudent,
    Draft,
    Grade,
    Question,
    Submission,
    Version,
    db,
    identifier,
)
from ..queries import (
    assignment_labels,
    attempt_status,
    filter_status,
    public_assignment,
    receipt_status,
    version_stats,
)
from ..resources import resource_link
from ..scoring import (
    answered,
    grade_answer,
    grade_program,
    normalize_answers,
    public_question,
    questions_for,
    score_summary,
    solution,
)

bp = Blueprint("student", __name__)
PREFIX = "/student/assignments"


class DraftInput(Input):
    baseRevision: Annotated[int, Field(ge=0)]
    answers: dict[str, Any]


class SubmitInput(DraftInput):
    requestId: Annotated[str, StringConstraints(min_length=12, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")]


def validate_answer_body(schema):
    if request.content_length and request.content_length > current_app.config["MAX_JSON_BYTES"]:
        raise ApiError(413, "ANSWERS_TOO_LARGE", "答卷超过大小限制。")
    body = payload(schema)
    try:
        encoded = canonical(body.answers)
    except (ValueError, RecursionError):
        raise ApiError(422, "INVALID_ANSWER", "答卷格式无效。") from None
    if len(encoded) > current_app.config["MAX_JSON_BYTES"]:
        raise ApiError(413, "ANSWERS_TOO_LARGE", "答卷超过大小限制。")
    return body


def assignment_query():
    stats, labels = version_stats(), assignment_labels()
    state = attempt_status()
    query = (
        select(
            Assignment,
            Version,
            labels.c.label,
            stats.c.question_count,
            stats.c.max_units,
            state.label("status"),
            Draft.answered_count,
        )
        .join(AssignmentStudent, AssignmentStudent.assignment_id == Assignment.id)
        .join(
            Version,
            Version.id == Assignment.version_id,
        )
        .outerjoin(stats, stats.c.version_id == Version.id)
        .outerjoin(labels, labels.c.assignment_id == Assignment.id)
        .outerjoin(
            Submission,
            (Submission.assignment_id == Assignment.id)
            & (Submission.student_id == AssignmentStudent.student_id),
        )
        .outerjoin(
            Draft,
            (Draft.assignment_id == Assignment.id) & (Draft.student_id == AssignmentStudent.student_id),
        )
        .where(AssignmentStudent.student_id == current_user.id)
    )
    return query, state


def eligible(assignment_id):
    if not db.session.get(AssignmentStudent, (assignment_id, current_user.id)):
        not_found()
    return db.session.get(Assignment, assignment_id)


def submitted(assignment_id):
    return db.session.scalar(
        select(Submission).where(
            Submission.assignment_id == assignment_id,
            Submission.student_id == current_user.id,
        )
    )


def ensure_open(assignment, existing=None, received_at=None):
    if existing:
        raise ApiError(409, "ALREADY_SUBMITTED", "这份作业已正式提交。", {"submissionId": existing.id})
    if assignment.deadline_at <= (received_at or now()):
        raise ApiError(409, "DEADLINE_PASSED", "作业已超过截止时间。")


def draft_data(draft):
    return {
        "answers": draft.answers if draft else {},
        "revision": draft.revision if draft else 0,
        "updatedAt": iso(draft.updated_at) if draft else None,
    }


def check_revision(draft, revision):
    if revision != (draft.revision if draft else 0):
        raise ApiError(409, "DRAFT_CONFLICT", "另一设备已更新草稿，请选择要保留的内容。", draft_data(draft))


@bp.get(PREFIX)
@role_required("student")
def assignments():
    base, state = assignment_query()
    status = base.subquery()
    counts = dict(db.session.execute(select(status.c.status, func.count()).group_by(status.c.status)).all())
    ordered = base.order_by(Assignment.deadline_at, Assignment.id)
    candidate = db.session.execute(
        ordered.where(state.in_(("NOT_STARTED", "IN_PROGRESS"))).limit(1)
    ).first()
    results = filter_status(ordered, state, request.args.get("status"))
    term = request.args.get("q", "").strip()
    if term:
        results = results.where(Assignment.title.icontains(term, autoescape=True))
    return {
        "assignments": page_of(
            results,
            lambda row: public_assignment(*row),
            scalars=False,
        ),
        "counts": {
            "todo": counts.get("NOT_STARTED", 0) + counts.get("IN_PROGRESS", 0),
            "pending": counts.get("PENDING_REVIEW", 0) + counts.get("PENDING_JUDGE", 0),
            "graded": counts.get("GRADED", 0),
        },
        "nextAssignment": public_assignment(*candidate) if candidate else None,
    }


@bp.get(PREFIX + "/<assignment_id>")
@role_required("student")
def assignment(assignment_id):
    base, _ = assignment_query()
    row = db.session.execute(base.where(Assignment.id == assignment_id)).first()
    if not row:
        not_found()
    item = public_assignment(*row)
    editable = item["status"] in {"IN_PROGRESS", "NOT_STARTED"}
    version = row[1]
    return {
        "assignment": item,
        "questions": [public_question(question) for question in questions_for(version.id)],
        "editable": editable,
        "html": resource_link(version) if editable else None,
    }


@bp.get(PREFIX + "/<assignment_id>/draft")
@role_required("student")
def get_draft(assignment_id):
    eligible(assignment_id)
    return draft_data(db.session.get(Draft, (assignment_id, current_user.id)))


@bp.put(PREFIX + "/<assignment_id>/draft")
@write
@role_required("student")
def save_draft(assignment_id):
    assignment = eligible(assignment_id)
    ensure_open(assignment, submitted(assignment_id))
    body = validate_answer_body(DraftInput)
    questions = questions_for(assignment.version_id)
    answers = normalize_answers(questions, body.answers)
    draft = db.session.get(Draft, (assignment_id, current_user.id))
    if draft and draft.answers == answers:
        return draft_data(draft)
    check_revision(draft, body.baseRevision)
    if not draft:
        draft = Draft(assignment_id=assignment_id, student_id=current_user.id, revision=0)
        db.session.add(draft)
    draft.answers = answers
    draft.answered_count = sum(answered(question, answers.get(question.key)) for question in questions)
    draft.revision += 1
    draft.updated_at = now()
    return draft_data(draft)


def receipt(submission, questions):
    return {
        "id": submission.id,
        "submittedAt": iso(submission.submitted_at),
        "status": receipt_status(submission),
        **score_summary(submission, questions),
    }


def mark(question, rule, value):
    """A question's score (None until a teacher marks it) and, for programs, how it was earned."""
    if question.kind == "programming":
        return grade_program(question, rule, value)
    return grade_answer(question, rule if question.kind not in SUBJECTIVE else None, value), None


@bp.post(PREFIX + "/<assignment_id>/submit")
@role_required("student")
def submit(assignment_id):
    received_at = now()
    assignment = eligible(assignment_id)
    body = validate_answer_body(SubmitInput)
    hashed = sha256(canonical({"revision": body.baseRevision, "answers": body.answers})).hexdigest()
    existing = submitted(assignment_id)
    questions = questions_for(assignment.version_id)
    if existing and existing.request_id == body.requestId:
        if existing.payload_hash != hashed:
            raise ApiError(409, "SUBMISSION_REQUEST_CHANGED", "重试的答卷内容已变化。")
        return receipt(existing, questions)
    ensure_open(assignment, existing, received_at)
    answers = normalize_answers(questions, body.answers)
    keys = dict(
        db.session.execute(
            select(AnswerKey.question_id, AnswerKey.rule).where(
                AnswerKey.question_id.in_([question.id for question in questions]),
            )
        ).all()
    )
    marks = [
        (None, None) if question.kind == FULL_PYTHON else mark(question, keys.get(question.id), answers.get(question.key))
        for question in questions
    ]
    return store_submission(assignment_id, body, hashed, questions, answers, marks, received_at)


@write
def store_submission(assignment_id, body, hashed, questions, answers, marks, received_at):
    assignment = eligible(assignment_id)
    existing = submitted(assignment_id)
    if existing and existing.request_id == body.requestId:
        if existing.payload_hash != hashed:
            raise ApiError(409, "SUBMISSION_REQUEST_CHANGED", "重试的答卷内容已变化。")
        return receipt(existing, questions)
    ensure_open(assignment, existing, received_at)
    draft = db.session.get(Draft, (assignment_id, current_user.id))
    check_revision(draft, body.baseRevision)
    queued = any(question.kind == FULL_PYTHON for question in questions)
    if queued:
        waiting = db.session.scalar(
            select(func.count()).select_from(Submission)
            .where(Submission.student_id == current_user.id, Submission.judge_pending.is_(True))
        )
        if waiting >= current_app.config["JUDGE_PENDING_PER_STUDENT"]:
            raise ApiError(429, "JUDGE_QUEUE_LIMIT", "请等待已提交的编程作业判分后再试。")
    scores = [score for score, _ in marks]
    total = sum(score for score in scores if score is not None)
    state = "PENDING_REVIEW" if any(score is None for score in scores) else "GRADED"
    record = Submission(
        id=identifier(),
        assignment_id=assignment.id,
        student_id=current_user.id,
        submitted_at=received_at,
        status=state,
        request_id=body.requestId,
        payload_hash=hashed,
        objective_units=total,
        total_units=total if state == "GRADED" else None,
    )
    db.session.add(record)
    db.session.flush()
    entries = [
        Answer(
            id=identifier(),
            submission_id=record.id,
            question_id=question.id,
            value=answers.get(question.key),
        )
        for question in questions
    ]
    db.session.add_all(entries)
    db.session.flush()
    db.session.add_all(
        Grade(answer_id=entry.id, units=score, detail=detail)
        for entry, (score, detail) in zip(entries, marks, strict=True)
    )
    if draft:
        db.session.delete(draft)
    if queued:
        queue_judge(record)
    audit("submit", "assignment", assignment_id)
    return receipt(record, questions), 202 if record.judge_pending else 201


@bp.get("/student/grades")
@role_required("student")
def history():
    stats, labels = version_stats(), assignment_labels()
    query = (
        select(Submission, Assignment.title, labels.c.label, stats.c.objective_max, stats.c.max_units)
        .join(
            Assignment,
            Assignment.id == Submission.assignment_id,
        )
        .join(stats, stats.c.version_id == Assignment.version_id)
        .outerjoin(
            labels,
            labels.c.assignment_id == Assignment.id,
        )
        .where(Submission.student_id == current_user.id)
        .order_by(Submission.submitted_at.desc(), Submission.id)
    )
    from ..analytics import student_view

    metrics, _ = student_view(current_user.id)
    return {
        "metrics": metrics,
        **page_of(
            query,
            lambda row: {
                "id": row[0].assignment_id,
                "title": row[1],
                "classLabel": row[2],
                "submittedAt": iso(row[0].submitted_at),
                "status": receipt_status(row[0]),
                "objectiveScoreUnits": row[0].objective_units,
                "objectiveMaxUnits": row[3],
                "totalScoreUnits": row[0].total_units,
                "maxScoreUnits": row[4],
            },
            scalars=False,
        ),
    }


@bp.get(PREFIX + "/<assignment_id>/result")
@role_required("student")
def result(assignment_id):
    base, _ = assignment_query()
    row = db.session.execute(base.where(Assignment.id == assignment_id)).first()
    if not row or not (record := submitted(assignment_id)):
        not_found()
    question_answers = db.session.execute(
        select(Question, Answer, Grade, AnswerKey.rule)
        .join(
            Answer,
            Answer.question_id == Question.id,
        )
        .join(Grade, Grade.answer_id == Answer.id)
        .outerjoin(AnswerKey, AnswerKey.question_id == Question.id)
        .where(
            Answer.submission_id == record.id,
        )
        .order_by(Question.position)
    ).all()
    closed = row[0].deadline_at <= now()
    review = []
    for question, answer, grade, rule in question_answers:
        entry = {"question": public_question(question), "answer": answer.value}
        # Until the deadline a classmate could still pass answers on: show only what was submitted.
        if closed:
            entry.update({"scoreUnits": grade.units, "feedback": grade.feedback})
            if (standard := solution(question, rule)) is not None:
                entry["solution"] = standard
            if question.explanation:
                entry["explanation"] = question.explanation
                entry["explanationFormat"] = question.explanation_format or "plain"
            if question.kind in {"programming", FULL_PYTHON}:
                # The score and how many tests passed, never the hidden tests themselves.
                tests = (grade.detail or {}).get("tests", [])
                entry["tests"] = {"passed": sum(1 for test in tests if test.get("passed")), "total": len(tests)}
        review.append(entry)
    return {
        "assignment": public_assignment(*row),
        "submittedAt": iso(record.submitted_at),
        "answers": review,
        **score_summary(record, [item[0] for item in question_answers]),
    }
