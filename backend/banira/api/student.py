from datetime import datetime
from hashlib import sha256
from time import monotonic
from typing import Annotated, Any

from flask import Blueprint, current_app, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import case, func, select

from ..common import ApiError, Input, audit, iso, not_found, now, page_of, payload, role_required, write
from ..hwf import SUBJECTIVE, canonical
from ..jobs import Handler, enqueue
from ..judging import KIND as FULL_PYTHON
from ..judging import grade_tests
from ..judging import queue as queue_judge
from ..models import (
    Answer,
    AnswerKey,
    Assignment,
    AssignmentStudent,
    Draft,
    Grade,
    Question,
    ReviewNote,
    Submission,
    Version,
    db,
    identifier,
)
from ..publications import released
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
from .practice import due_count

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
        .where(
            AssignmentStudent.student_id == current_user.id, Assignment.visible(),
            ~Assignment.hide_unstarted | Draft.revision.is_not(None) | Submission.id.is_not(None),
        )
    )
    return query, state


def eligible(assignment_id):
    if not db.session.get(AssignmentStudent, (assignment_id, current_user.id)):
        not_found()
    assignment = db.session.get(Assignment, assignment_id)
    if assignment.deleted_at or assignment.withdrawn_at or (
        assignment.hide_unstarted and not db.session.get(Draft, (assignment_id, current_user.id))
        and not submitted(assignment_id)
    ):
        not_found()
    return assignment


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
    if assignment.stopped_at:
        raise ApiError(409, "PUBLICATION_CLOSED", "教师已停止收题。")
    if assignment.deadline_at and assignment.deadline_at <= (received_at or now()):
        raise ApiError(409, "DEADLINE_PASSED", "作业已超过截止时间。")


def review_item(question, value, rule, *, visible):
    item = {"question": public_question(question), "answer": value}
    if not visible:
        return {**item, "withheld": True}
    if (standard := solution(question, rule)) is not None:
        item["solution"] = standard
    if question.explanation:
        item["explanation"] = question.explanation
        item["explanationFormat"] = question.explanation_format or "plain"
    return item


def waiting_for_judge(draft):
    return bool(draft and any(item.get("pending") for item in (draft.first_attempts or {}).values()))


def enforce_locks(draft, answers):
    if waiting_for_judge(draft):
        raise ApiError(409, "RETRY_JUDGING", "正在检查首次作答，请稍后刷新。")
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
        item = review_item(question, value, rule, visible=released(assignment))
        if item.get("withheld"):
            reviews.append(item)
            continue
        if question.kind in {"programming", FULL_PYTHON}:
            units, detail = draft.confirmed[question.key].get("mark", [None, None])
            if not detail:
                item["judgeOnHandIn"] = True
        else:
            units, detail = mark(question, rule, value)
        if first := (draft.first_attempts or {}).get(question.key):
            item["firstScoreUnits"] = first.get("units")
        item.update(scoreUnits=units, **public_feedback(question, rule, value, detail))
        reviews.append(item)
    return reviews


def draft_data(draft):
    return {
        "confirmed": confirmed_reviews(draft),
        "retries": [
            {"questionId": key, "pending": bool(item.get("pending")), "unavailable": bool(item.get("unavailable")),
             **({"hint": item["hint"]} if item.get("hint") and not item.get("pending") and not item.get("unavailable") else {})}
            for key, item in (draft.first_attempts or {}).items() if key not in draft.confirmed
        ] if draft else [],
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
        "dueReviewCount": due_count(current_user.id),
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


def student_scores(assignment, submission, questions):
    scores = score_summary(submission, questions)
    scores["scoresWithheld"] = not released(assignment, submitted=True)
    if scores["scoresWithheld"]:
        scores.update(totalScoreUnits=None, objectiveScoreUnits=None)
    return scores


def receipt(submission, questions):
    return {
        "id": submission.id,
        "submittedAt": iso(submission.submitted_at),
        "status": receipt_status(submission),
        **student_scores(db.session.get(Assignment, submission.assignment_id), submission, questions),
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
        # Reuse the verdict already shown for an immutable confirmed answer.
        saved = (confirmed or {}).get(question.key, {}).get("mark")
        if saved and not (saved[1] or {}).get("unavailable"):
            marks.append(saved)
        elif question.kind == FULL_PYTHON:
            marks.append((None, None))
        else:
            marks.append(mark(question, keys.get(question.id), answers.get(question.key)))
    return marks


def schedule_close(assignment_id, student_id, deadline):
    if deadline:
        enqueue("close_attempt", identifier(), {"assignmentId": assignment_id, "studentId": student_id},
                available_at=deadline)


def collection_time(assignment):
    return min((time for time in (assignment.stopped_at, assignment.deadline_at) if time), default=None)


def close_partial(payload):
    """Collect only explicit submissions, never a student's subsequent unsent edits."""
    pair = (payload["assignmentId"], payload["studentId"])
    assignment = db.session.get(Assignment, pair[0])
    draft = db.session.get(Draft, pair)
    deadline = collection_time(assignment)
    if not draft or not (draft.confirmed or draft.first_attempts) or not deadline or deadline > now():
        return None
    questions = questions_for(assignment.version_id)
    answers = {key: first["value"] for key, first in draft.first_attempts.items()}
    answers.update({key: draft.answers[key] for key in draft.confirmed})
    revision = draft.revision
    db.session.expunge_all()
    db.session.rollback()
    marks = evaluate(questions, answers, draft.confirmed)

    def apply():
        current = db.session.get(Assignment, pair[0])
        pending = db.session.get(Draft, pair)
        if pending and pending.revision == revision and collection_time(current) == deadline:
            finish_attempt(current, pair[1], pending, identifier(), sha256(canonical(answers)).hexdigest(),
                           questions, answers, marks, deadline, automatic=True)

    return apply


close_handler = Handler(close_partial)


def queue_first_judge(draft, question):
    # A student may have only one initial Python check running at a time.
    values = func.json_each(Draft.first_attempts).table_valued("value")
    if db.session.scalar(select(Draft.assignment_id).where(
        Draft.student_id == draft.student_id,
        select(values.c.value).where(func.json_extract(values.c.value, "$.pending") == 1).exists(),
    ).limit(1)):
        raise ApiError(429, "JUDGE_QUEUE_LIMIT", "请等待上一道编程题判分。")
    enqueue("first_program", identifier(), {
        "assignmentId": draft.assignment_id, "studentId": draft.student_id, "questionId": question.id,
    })


def pending_program(payload):
    draft = db.session.get(Draft, (payload["assignmentId"], payload["studentId"]))
    question = db.session.get(Question, payload["questionId"])
    if draft and question and draft.first_attempts.get(question.key, {}).get("pending"):
        return draft, question
    return None, None


def check_first_program(payload):
    draft, question = pending_program(payload)
    if not draft:
        return None
    code = draft.first_attempts[question.key]["value"]
    tests = db.session.get(AnswerKey, question.id).rule["tests"]
    ignore_prompts = question.public.get("ignoreInputPrompts", False)
    db.session.remove()
    units, checks = grade_tests(code, tests, monotonic() + current_app.config["JUDGE_SECONDS"], capture=True,
                                ignore_prompts=ignore_prompts)
    return lambda: apply_first_program(payload, units, checks)


def apply_first_program(payload, units, checks):
    draft, question = pending_program(payload)
    if not draft:
        return
    assignment = db.session.get(Assignment, draft.assignment_id)
    first = {**draft.first_attempts[question.key], "pending": False, "units": units, "unavailable": units is None}
    draft.first_attempts = {**draft.first_attempts, question.key: first}
    draft.revision += 1
    if units == question.max_units:
        token = {key: first[key] for key in ("requestId", "digest", "submittedAt")}
        token["answerId"] = identifier()
        token["mark"] = [units, {"tests": checks, "autoScoreUnits": units}]
        draft.confirmed = {**draft.confirmed, question.key: token}
        questions = questions_for(assignment.version_id)
        if len(questions) == len(draft.confirmed):
            # Every question in this opt-in mode has a stored mark. Never run
            # code under the job's write lock. Unscored programs use the queue.
            marks = [draft.confirmed[item.key]["mark"] for item in questions]
            finish_attempt(assignment, draft.student_id, draft, first["requestId"], first["digest"],
                           questions, draft.answers, marks, draft.updated_at, automatic=True)
            return
    if (deadline := collection_time(assignment)) and deadline <= now():
        schedule_close(assignment.id, draft.student_id, deadline)


first_program_handler = Handler(check_first_program, lambda payload, _error: apply_first_program(payload, None, []))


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
    question = None
    if question_id is not None:
        question = next((q for q in questions if q.key == question_id), None)
        if not question:
            not_found()
        if draft and same_confirmation(draft.first_attempts.get(question_id), body.requestId, hashed):
            return draft_data(draft)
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
    offer = bool(question and assignment.allow_retry and question.kind not in SUBJECTIVE
                 and (not draft or question_id not in draft.first_attempts))
    checked = evaluate([question], answers)[0] if question else None
    retry = offer and (question.kind == FULL_PYTHON or (checked[0] is not None and checked[0] < question.max_units))
    marks = None
    if not (partial or retry):
        cache = {**confirmed, question_id: {"mark": checked}} if checked else confirmed
        marks = evaluate(questions, answers, cache)
    return store_submission(assignment_id, body, hashed, questions, answers, marks, received_at,
                            question_id, checked, retry)


def same_confirmation(token, request_id, digest):
    return token and token.get("requestId") == request_id and token.get("digest") == digest


@write
def store_submission(assignment_id, body, hashed, questions, answers, marks, received_at,
                     question_id, checked, retry):
    assignment = eligible(assignment_id)
    existing = submitted(assignment_id)
    if existing and existing.request_id == body.requestId:
        if existing.payload_hash != hashed:
            raise ApiError(409, "SUBMISSION_REQUEST_CHANGED", "重试的答卷内容已变化。")
        return receipt(existing, questions)
    ensure_open(assignment, existing, received_at)
    draft = db.session.get(Draft, (assignment_id, current_user.id))
    token = {"requestId": body.requestId, "digest": hashed, "submittedAt": iso(received_at)}
    if draft and any(same_confirmation(items.get(question_id), body.requestId, hashed)
                     for items in (draft.confirmed, draft.first_attempts)):
        return draft_data(draft)
    check_revision(draft, body.baseRevision)
    enforce_locks(draft, answers)
    if draft and any(v["requestId"] == body.requestId
                     for items in (draft.confirmed, draft.first_attempts) for v in items.values()):
        raise ApiError(409, "SUBMISSION_REQUEST_CHANGED", "提交编号已用于其他题目。")
    if marks is None:
        if not draft:
            draft = Draft(assignment_id=assignment_id, student_id=current_user.id, revision=0,
                          confirmed={}, first_attempts={})
        if not draft.confirmed and not draft.first_attempts:
            schedule_close(assignment_id, current_user.id, assignment.deadline_at)
        if retry:
            first = {**token, "value": answers[question_id], "units": checked[0]}
            question = next(q for q in questions if q.key == question_id)
            if hint := db.session.get(AnswerKey, question.id).rule.get("retryHint"):
                first["hint"] = hint
            if checked[0] is None:
                queue_first_judge(draft, question)
                first["pending"] = True
            draft.first_attempts = {**draft.first_attempts, question_id: first}
        else:
            token["answerId"] = identifier()
            token["mark"] = checked
            draft.confirmed = {**draft.confirmed, question_id: token}
        draft.answers = answers
        draft.answered_count = sum(answered(q, answers.get(q.key)) for q in questions)
        draft.revision += 1
        draft.updated_at = received_at
        db.session.add(draft)
        audit("first_attempt" if retry else "submit_question", "assignment", assignment_id,
              detail={"questionId": question_id})
        return draft_data(draft)
    record = finish_attempt(assignment, current_user.id, draft, body.requestId, hashed, questions,
                            answers, marks, received_at)
    return receipt(record, questions), 202 if record.judge_pending else 201


def finish_attempt(assignment, student_id, draft, request_id, hashed, questions, answers, marks,
                   received_at, *, automatic=False):
    queued = any(q.kind == FULL_PYTHON and mark[0] is None
                 for q, mark in zip(questions, marks, strict=True))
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
    # Keep links to released questions and student notes stable when a
    # confirmed answer moves from the draft to the final submission.
    locked = draft.confirmed if draft else {}
    entries = [
        Answer(
            id=locked.get(question.key, {}).get("answerId") or identifier(),
            submission_id=record.id,
            question_id=question.id,
            value=answers.get(question.key),
            first_units=draft.first_attempts.get(question.key, {}).get("units") if draft else None,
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
        for question, entry in zip(questions, entries, strict=True):
            if note := locked.get(question.key, {}).get("note"):
                db.session.add(ReviewNote(
                    student_id=student_id, answer_id=entry.id, state=note["state"], review_count=note["count"],
                    updated_at=datetime.fromisoformat(note["updatedAt"]).replace(tzinfo=None),
                ))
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
        select(Submission, Assignment, labels.c.label, stats.c.objective_max, stats.c.max_units)
        .join(
            Assignment,
            Assignment.id == Submission.assignment_id,
        )
        .join(stats, stats.c.version_id == Assignment.version_id)
        .outerjoin(
            labels,
            labels.c.assignment_id == Assignment.id,
        )
        .where(Submission.student_id == current_user.id, Assignment.deleted_at.is_(None))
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
                "title": row[1].title,
                "classLabel": row[2],
                "submittedAt": iso(row[0].submitted_at),
                "status": receipt_status(row[0]),
                "scoresWithheld": not released(row[1], submitted=True),
                "objectiveScoreUnits": row[0].objective_units if released(row[1], submitted=True) else None,
                "objectiveMaxUnits": row[3],
                "totalScoreUnits": row[0].total_units if released(row[1], submitted=True) else None,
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
        entry = review_item(question, answer.value, rule, visible=released(row[0], submitted=True))
        if entry.get("withheld"):
            review.append(entry)
            continue
        if answer.first_units is not None:
            entry["firstScoreUnits"] = answer.first_units
        entry.update({"scoreUnits": grade.units, "feedback": grade.feedback})
        entry.update(public_feedback(question, rule, answer.value, grade.detail))
        review.append(entry)
    return {
        "assignment": public_assignment(*row),
        "submittedAt": iso(record.submitted_at),
        "teacherComment": record.teacher_comment if released(row[0], submitted=True) else "",
        "answers": review,
        **student_scores(row[0], record, [item[0] for item in question_answers]),
    }
