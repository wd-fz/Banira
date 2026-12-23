from hashlib import sha256
from typing import Annotated, Any

from flask import Blueprint, current_app, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import case, func, select

from ..common import ApiError, Input, audit, iso, not_found, now, page_of, payload, role_required, write
from ..hwf import SUBJECTIVE, canonical
from ..jobs import Handler, enqueue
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
    public_feedback,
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
    stats, labels = version_stats(), assignment_labels(current_user.id)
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
    if assignment.deadline_at and assignment.deadline_at <= (received_at or now()):
        raise ApiError(409, "DEADLINE_PASSED", "作业已超过截止时间。")


def review_item(question, value, rule):
    item = {"question": public_question(question), "answer": value}
    if (standard := solution(question, rule)) is not None:
        item["solution"] = standard
    if question.explanation:
        item["explanation"] = question.explanation
        item["explanationFormat"] = question.explanation_format or "plain"
    return item


def enforce_locks(draft, answers):
    if draft and any(answers.get(key) != draft.answers[key] for key in draft.confirmed):
        raise ApiError(409, "QUESTION_LOCKED", "已提交的题目不能修改或清空，请重新载入作业。")


def confirmed_reviews(draft):
    if not draft or not draft.confirmed:
        return []
    assignment = db.session.get(Assignment, draft.assignment_id)
    rows = db.session.execute(
        select(Question, AnswerKey.rule).outerjoin(AnswerKey, AnswerKey.question_id == Question.id)
        .where(Question.version_id == assignment.version_id, Question.key.in_(draft.confirmed.keys()))
        .order_by(Question.position)
    )
    reviews = []
    for question, rule in rows:
        value = draft.answers[question.key]
        item = review_item(question, value, rule)
        if question.kind in {"programming", FULL_PYTHON}:
            units, detail = draft.confirmed[question.key].get("mark", [None, None])
            if not detail:
                item["judgeOnHandIn"] = True
        else:
            units, detail = mark(question, rule, value)
        item.update(scoreUnits=units, **public_feedback(question, rule, value, detail))
        reviews.append(item)
    return reviews


def draft_data(draft):
    return {
        "confirmed": confirmed_reviews(draft),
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
    ordered = base.order_by(
        case(
            (state == "IN_PROGRESS", 0),
            (state == "NOT_STARTED", 1),
            (state.in_(("PENDING_JUDGE", "PENDING_REVIEW")), 2),
            (state == "GRADED", 3),
            else_=4,
        ),
        case((state.in_(("IN_PROGRESS", "NOT_STARTED")), Assignment.deadline_at)).asc().nulls_last(),
        Assignment.published_at.desc(),
        Assignment.id,
    )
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
    enforce_locks(draft, answers)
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
        return grade_program(question, rule, value, capture=True)
    return grade_answer(question, rule if question.kind not in SUBJECTIVE else None, value), None


def evaluate(questions, answers, confirmed=None):
    keys = dict(
        db.session.execute(
            select(AnswerKey.question_id, AnswerKey.rule).where(
                AnswerKey.question_id.in_([question.id for question in questions]),
            )
        ).all()
    )
    marks = []
    for question in questions:
        # An immutable answer was already run on confirmation. Preserve its
        # verdict, including a request for human review, across final hand-in.
        saved = (confirmed or {}).get(question.key, {}).get("mark")
        if question.kind == FULL_PYTHON:
            marks.append((None, None))
        elif saved and not saved[1].get("unavailable"):
            marks.append(saved)
        else:
            marks.append(mark(question, keys.get(question.id), answers.get(question.key)))
    return marks


def schedule_close(assignment_id, student_id, deadline):
    if deadline:
        enqueue("close_attempt", identifier(), {"assignmentId": assignment_id, "studentId": student_id},
                available_at=deadline)


def close_partial(payload):
    """At the deadline collect only confirmed answers. Never hand in unsent drafts."""
    pair = (payload["assignmentId"], payload["studentId"])
    assignment = db.session.get(Assignment, pair[0])
    draft = db.session.get(Draft, pair)
    if not draft or not draft.confirmed or not assignment.deadline_at or assignment.deadline_at > now():
        return None
    questions = questions_for(assignment.version_id)
    answers = {key: draft.answers[key] for key in draft.confirmed}
    revision, deadline = draft.revision, assignment.deadline_at
    db.session.expunge_all()
    db.session.rollback()
    marks = evaluate(questions, answers, draft.confirmed)

    def apply():
        current = db.session.get(Assignment, pair[0])
        pending = db.session.get(Draft, pair)
        if pending and pending.revision == revision and current.deadline_at == deadline:
            finish_attempt(current, pair[1], pending, identifier(), sha256(canonical(answers)).hexdigest(),
                           questions, answers, marks, deadline, automatic=True)

    return apply


close_handler = Handler(close_partial)


@bp.post(PREFIX + "/<assignment_id>/submit")
@bp.post(PREFIX + "/<assignment_id>/questions/<question_id>/submit")
@role_required("student")
def submit(assignment_id, question_id=None):
    received_at = now()
    assignment = eligible(assignment_id)
    body = validate_answer_body(SubmitInput)
    identity = {"revision": body.baseRevision, "answers": body.answers}
    if question_id is not None:
        identity["question"] = question_id
    hashed = sha256(canonical(identity)).hexdigest()
    existing = submitted(assignment_id)
    questions = questions_for(assignment.version_id)
    if existing and existing.request_id == body.requestId:
        if existing.payload_hash != hashed:
            raise ApiError(409, "SUBMISSION_REQUEST_CHANGED", "重试的答卷内容已变化。")
        return receipt(existing, questions)
    ensure_open(assignment, existing, received_at)
    answers = normalize_answers(questions, body.answers)
    draft = db.session.get(Draft, (assignment_id, current_user.id))
    confirmed = draft.confirmed if draft else {}
    if question_id is not None:
        question = next((q for q in questions if q.key == question_id), None)
        if not question:
            not_found()
        if question_id in confirmed:
            if same_confirmation(confirmed[question_id], body.requestId, hashed):
                return draft_data(draft)
            raise ApiError(409, "QUESTION_LOCKED", "这道题已提交，不能再修改。")
        if not answered(question, answers.get(question_id)):
            raise ApiError(422, "ANSWER_REQUIRED", "请完成本题的所有作答后再提交。")
    check_revision(draft, body.baseRevision)
    enforce_locks(draft, answers)
    # Keep Python execution outside the SQLite write transaction.
    partial = question_id is not None and len(confirmed) + 1 < len(questions)
    marks = None if partial else evaluate(questions, answers, confirmed)
    program_mark = evaluate([question], answers)[0] if partial and question.kind == "programming" else None
    return store_submission(assignment_id, body, hashed, questions, answers, marks, received_at, question_id, program_mark)


def same_confirmation(token, request_id, digest):
    return token and token.get("requestId") == request_id and token.get("digest") == digest


@write
def store_submission(assignment_id, body, hashed, questions, answers, marks, received_at, question_id, program_mark):
    assignment = eligible(assignment_id)
    existing = submitted(assignment_id)
    if existing and existing.request_id == body.requestId:
        if existing.payload_hash != hashed:
            raise ApiError(409, "SUBMISSION_REQUEST_CHANGED", "重试的答卷内容已变化。")
        return receipt(existing, questions)
    ensure_open(assignment, existing, received_at)
    draft = db.session.get(Draft, (assignment_id, current_user.id))
    token = {"requestId": body.requestId, "digest": hashed}
    if draft and same_confirmation(draft.confirmed.get(question_id), body.requestId, hashed):
        return draft_data(draft)
    check_revision(draft, body.baseRevision)
    enforce_locks(draft, answers)
    if draft and any(v["requestId"] == body.requestId for v in draft.confirmed.values()):
        raise ApiError(409, "SUBMISSION_REQUEST_CHANGED", "提交编号已用于其他题目。")
    if marks is None:
        if not draft:
            draft = Draft(assignment_id=assignment_id, student_id=current_user.id, revision=0, confirmed={})
        if not draft.confirmed:
            schedule_close(assignment_id, current_user.id, assignment.deadline_at)
        if program_mark:
            token["mark"] = program_mark
        draft.confirmed = {**draft.confirmed, question_id: token}
        draft.answers = answers
        draft.answered_count = sum(answered(q, answers.get(q.key)) for q in questions)
        draft.revision += 1
        draft.updated_at = received_at
        db.session.add(draft)
        audit("submit_question", "assignment", assignment_id, detail={"questionId": question_id})
        return draft_data(draft)
    record = finish_attempt(assignment, current_user.id, draft, body.requestId, hashed, questions,
                            answers, marks, received_at)
    return receipt(record, questions), 202 if record.judge_pending else 201


def finish_attempt(assignment, student_id, draft, request_id, hashed, questions, answers, marks,
                   received_at, *, automatic=False):
    queued = any(question.kind == FULL_PYTHON for question in questions)
    if queued and not automatic:
        waiting = db.session.scalar(
            select(func.count()).select_from(Submission)
            .where(Submission.student_id == student_id, Submission.judge_pending.is_(True))
        )
        if waiting >= current_app.config["JUDGE_PENDING_PER_STUDENT"]:
            raise ApiError(429, "JUDGE_QUEUE_LIMIT", "请等待已提交的编程作业判分后再试。")
    scores = [score for score, _ in marks]
    total = sum(score for score in scores if score is not None)
    state = "PENDING_REVIEW" if any(score is None for score in scores) else "GRADED"
    record = Submission(
        id=identifier(),
        assignment_id=assignment.id,
        student_id=student_id,
        submitted_at=received_at,
        status=state,
        request_id=request_id,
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
    audit("submit", "assignment", assignment.id, actor=student_id, detail={"automatic": automatic})
    return record


@bp.get("/student/grades")
@role_required("student")
def history():
    stats, labels = version_stats(), assignment_labels(current_user.id)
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
    review = []
    for question, answer, grade, rule in question_answers:
        entry = review_item(question, answer.value, rule)
        entry.update({"scoreUnits": grade.units, "feedback": grade.feedback})
        entry.update(public_feedback(question, rule, answer.value, grade.detail))
        review.append(entry)
    return {
        "assignment": public_assignment(*row),
        "submittedAt": iso(record.submitted_at),
        "answers": review,
        **score_summary(record, [item[0] for item in question_answers]),
    }
