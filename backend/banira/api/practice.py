"""Private review history and immutable practice snapshots."""

from hashlib import sha256
from random import SystemRandom
from time import monotonic
from typing import Annotated, Any, Literal

from flask import Blueprint, current_app, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import and_, case, exists, func, literal, select, true
from sqlalchemy.orm import aliased

from ..common import ApiError, Input, iso, not_found, now, page_of, payload, role_required, write
from ..hwf import PLACEHOLDER, SUBJECTIVE, canonical
from ..jobs import Handler, JobError, enqueue
from ..judging import KIND as FULL_PYTHON
from ..judging import grade_tests
from ..models import (
    Answer,
    AnswerKey,
    Assignment,
    AssignmentStudent,
    Draft,
    Grade,
    PracticeAttempt,
    PracticeSet,
    Question,
    ReviewNote,
    Submission,
    db,
    identifier,
)
from ..scoring import (
    grade_answer,
    grade_program,
    normalize_answers,
    public_feedback,
    public_question,
    question_from_public,
    solution,
)

bp = Blueprint("practice", __name__)
REVIEW = "/student/review-items"
SETS = "/student/practice/sets"
ATTEMPTS = "/student/practice/attempts"


class ReviewStatus(Input):
    state: Literal["SAVED", "REVIEWED", "MASTERED", "NEW"]


class PracticeInput(Input):
    topic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    count: Literal[1, 5, 10, 20] = 5
    reviewId: Annotated[str, StringConstraints(min_length=1, max_length=128)] | None = None


class PracticeAnswers(Input):
    requestId: Annotated[str, StringConstraints(min_length=8, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")]
    answers: dict[str, Any] = Field(max_length=20)


def eligible_rows(student_id, *, with_answers=False):
    """One paginated source for locked answers and graded submissions.

    Do not duplicate private grades in a second table. The reserved answer ID
    and any review note move to the submission together under the write lock.
    """
    final = (
        select(
            Answer.id.label("source_id"), Answer.question_id, Submission.assignment_id, Submission.student_id,
            Grade.units.label("units"), func.strftime("%Y-%m-%dT%H:%M:%fZ", Submission.submitted_at).label("sent"),
            func.coalesce(ReviewNote.state, "NEW").label("state"),
            func.coalesce(ReviewNote.review_count, 0).label("reviews"),
            func.strftime("%Y-%m-%dT%H:%M:%fZ", ReviewNote.updated_at).label("reviewed"),
            literal(False).label("provisional"),
        )
        .join(Submission, Submission.id == Answer.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .join(Grade, Grade.answer_id == Answer.id)
        .outerjoin(ReviewNote, and_(ReviewNote.answer_id == Answer.id, ReviewNote.student_id == student_id))
        .where(Submission.student_id == student_id, Grade.units.is_not(None),
               (Assignment.solution_policy != "deadline") | (Assignment.deadline_at <= now()))
    )
    locks = func.json_each(Draft.confirmed).table_valued("key", "value")
    field = func.json_extract
    partial = (
        select(
            field(locks.c.value, "$.answerId"), Question.id, Draft.assignment_id, Draft.student_id,
            field(locks.c.value, "$.mark[0]"), field(locks.c.value, "$.submittedAt"),
            func.coalesce(field(locks.c.value, "$.note.state"), "NEW"),
            func.coalesce(field(locks.c.value, "$.note.count"), 0), field(locks.c.value, "$.note.updatedAt"),
            literal(True),
        )
        .select_from(Draft)
        .join(Assignment, Assignment.id == Draft.assignment_id)
        .join(locks, true())
        .join(Question, and_(Question.version_id == Assignment.version_id, Question.key == locks.c.key))
        .where(Draft.student_id == student_id, Assignment.solution_policy == "question",
               field(locks.c.value, "$.answerId").is_not(None), field(locks.c.value, "$.mark[0]").is_not(None))
    )
    entries = final.union_all(partial).subquery()
    source = entries.c
    active_question = aliased(Question)
    active_assignment = aliased(Assignment)
    # A second publication can still protect the same task, even if a
    # submission already exists there but the deadline has not been reached.
    still_assigned = (
        select(active_question.id)
        .select_from(active_assignment)
        .join(active_question, active_question.version_id == active_assignment.version_id)
        .join(AssignmentStudent, AssignmentStudent.assignment_id == active_assignment.id)
        .where(
            AssignmentStudent.student_id == student_id, active_assignment.withdrawn_at.is_(None),
            active_assignment.id != source.assignment_id,
            (active_assignment.deadline_at.is_(None) | (active_assignment.deadline_at > now())),
            (active_assignment.solution_policy == "deadline") | (
                active_assignment.stopped_at.is_(None) & ~select(Submission.id).where(
                    Submission.assignment_id == active_assignment.id, Submission.student_id == student_id,
                ).correlate(active_assignment).exists()
            ),
            active_question.kind == Question.kind,
            active_question.public["content"].as_string() == Question.public["content"].as_string(),
        ).correlate(entries, Question).exists()
    )
    query = (
        select(entries, Question, Assignment, AnswerKey.rule)
        .select_from(entries).join(Question, Question.id == source.question_id)
        .join(Assignment, Assignment.id == source.assignment_id)
        .outerjoin(AnswerKey, AnswerKey.question_id == Question.id)
        .where(Assignment.withdrawn_at.is_(None), ~still_assigned)
    )
    if with_answers:
        query = (
            query.add_columns(Answer.value, Grade.detail, Draft)
            .outerjoin(Answer, Answer.id == source.source_id)
            .outerjoin(Grade, Grade.answer_id == source.source_id)
            .outerjoin(Draft, and_(source.provisional, Draft.assignment_id == source.assignment_id,
                                   Draft.student_id == student_id))
        )
    return source, query


def answer_values(row):
    if row.provisional:
        draft = row.Draft
        key = row.Question.key
        return draft.answers[key], draft.confirmed[key]["mark"][1]
    return row.value, row.detail


def due_for_review(source):
    days = case((source.reviews == 0, 1), (source.reviews == 1, 3), else_=7)
    last = case((source.reviews == 0, source.sent), else_=source.reviewed)
    return (source.state != "MASTERED") & (func.julianday(last) + days <= func.julianday(now()))


def due_count(student_id):
    source, query = eligible_rows(student_id)
    return db.session.scalar(query.with_only_columns(func.count()).where(
        source.units < Question.max_units, due_for_review(source),
    ))


def review_data(row):
    question = row.Question
    value, detail = answer_values(row)
    return {
        "id": row.source_id, "assignmentId": row.assignment_id, "assignmentTitle": row.Assignment.title,
        "submittedAt": row.sent, "question": public_question(question), "knowledge": question.knowledge or [],
        "answer": value, "scoreUnits": row.units, "solution": solution(question, row.rule),
        **public_feedback(question, row.rule, value, detail),
        "explanation": question.explanation, "explanationFormat": question.explanation_format or "plain",
        "state": row.state, "reviewCount": row.reviews, "reviewedAt": row.reviewed, "due": row.due,
    }


def with_topic(query, topic):
    labels = func.json_each(Question.knowledge).table_valued("value")
    return query.where(exists(select(labels.c.value).where(labels.c.value == topic)))


@bp.get(REVIEW)
@role_required("student")
def review_list():
    source, query = eligible_rows(current_user.id, with_answers=True)
    due = due_for_review(source)
    query = query.add_columns(due.label("due")).where(source.units < Question.max_units)
    if request.args.get("due") == "1":
        query = query.where(due)
    if value := request.args.get("knowledge", "").strip()[:40]:
        query = with_topic(query, value)
    if assignment := request.args.get("assignment"):
        query = query.where(Assignment.id == assignment)
    if kind := request.args.get("kind"):
        query = query.where(Question.kind == kind)
    if status := request.args.get("status"):
        query = query.where(source.state == status)
    return page_of(query.order_by(source.sent.desc(), Question.position, source.source_id), review_data, scalars=False)


@bp.patch(REVIEW + "/<answer_id>")
@write
@role_required("student")
def update_review(answer_id):
    body = payload(ReviewStatus)
    source, query = eligible_rows(current_user.id)
    row = db.session.execute(query.add_columns(due_for_review(source).label("due")).where(
        source.source_id == answer_id, source.units < Question.max_units,
    )).first()
    if row is None:
        not_found()
    if body.state == row.state and not (row.due and body.state == "REVIEWED"):
        return {"message": "复习状态未变。", "state": row.state, "reviewCount": row.reviews}
    count = row.reviews + int(body.state == "REVIEWED")
    stamp = now()
    if row.provisional:
        draft = db.session.get(Draft, (row.assignment_id, current_user.id))
        key = row.Question.key
        note = {"state": body.state, "count": count, "updatedAt": iso(stamp)}
        draft.confirmed = {**draft.confirmed, key: {**draft.confirmed[key], "note": note}}
    else:
        mark = db.session.get(ReviewNote, (current_user.id, answer_id))
        if mark is None:
            mark = ReviewNote(student_id=current_user.id, answer_id=answer_id)
            db.session.add(mark)
        mark.state, mark.review_count, mark.updated_at = body.state, count, stamp
    return {"message": "复习状态已保存。", "state": body.state, "reviewCount": count}


@bp.get("/student/practice/recommendations")
@role_required("student")
def recommendations():
    source, query = eligible_rows(current_user.id)
    rows = db.session.execute(query.where(Question.kind.not_in(SUBJECTIVE)).order_by(source.sent.desc()).limit(500))
    topics = {}
    for row in rows:
        for label in row.Question.knowledge or []:
            total, wrong = topics.get(label, (0, 0))
            unresolved = row.units < row.Question.max_units and row.state != "MASTERED"
            topics[label] = (total + 1, wrong + int(unresolved))
    # Add two observations to the denominator to temper one-off misses.
    rank = sorted(topics.items(), key=lambda entry: (
        -entry[1][1] / (entry[1][0] + 2), -entry[1][1], -entry[1][0], entry[0],
    ))
    return {"items": [
        {"topic": topic, "sampleSize": total, "missed": wrong}
        for topic, (total, wrong) in rank[:20] if wrong
    ]}


def set_dto(item, *, include=False):
    return {
        "id": item.id, "title": item.title, "createdAt": iso(item.created_at), "questionCount": len(item.snapshots),
        **({"questions": [snapshot["question"] for snapshot in item.snapshots]} if include else {}),
    }


@bp.get(SETS)
@role_required("student")
def sets():
    return page_of(select(PracticeSet).where(PracticeSet.student_id == current_user.id)
        .order_by(PracticeSet.created_at.desc(), PracticeSet.id), set_dto)


def practice_shape(question):
    """Compare the ordered, public task, independent of database and editor IDs."""
    visible = dict(question.public)
    if "options" in visible:
        visible["options"] = [
            {key: value for key, value in option.items() if key != "id"} for option in visible["options"]
        ]
    if "blanks" in visible:
        blanks = visible["blanks"]
        visible["blanks"] = [(blank.get("label") or "").strip() for blank in blanks]
        if question.kind == "programming":
            positions = {blank["id"]: i for i, blank in enumerate(blanks)}
            visible["code"] = PLACEHOLDER.sub(lambda match: "{{%d}}" % positions[match[1]], visible["code"])
    return sha256(canonical([question.kind, visible])).digest()


@bp.post(SETS)
@write
@role_required("student")
def create_set():
    body = payload(PracticeInput)
    source, query = eligible_rows(current_user.id)
    query = query.where(AnswerKey.rule.is_not(None), Question.kind.not_in(SUBJECTIVE))
    if body.reviewId:
        query = query.where(source.source_id == body.reviewId, source.units < Question.max_units)
        count = 1
    else:
        count = body.count
        if body.topic:
            query = with_topic(query, body.topic)
    rows = db.session.execute(query.order_by(source.sent.desc(), source.source_id).limit(500))
    candidates = {}
    for row in rows:
        candidates.setdefault(practice_shape(row.Question), row)

    title = body.topic + " · 专项练习" if body.topic else "错题练习"
    recent, previous = {}, None
    if not body.reviewId:
        last_attempt = (
            select(func.max(PracticeAttempt.submitted_at)).where(
                PracticeAttempt.student_id == current_user.id, PracticeAttempt.set_id == PracticeSet.id,
            ).scalar_subquery()
        )
        history = db.session.scalars(
            select(PracticeSet).where(PracticeSet.student_id == current_user.id)
            .order_by(func.coalesce(last_attempt, PracticeSet.created_at).desc(), PracticeSet.id).limit(12)
        )
        for index, prior in enumerate(history):
            shapes = [practice_shape(stored_question(item)) for item in prior.snapshots]
            if previous is None and prior.title == title:
                previous = shapes
            for shape in shapes:
                recent.setdefault(shape, index)
    random = SystemRandom()
    pool = list(candidates)
    random.shuffle(pool)
    # Rotate away from the previous set, and use mastered tasks only when
    # needed. Equal-ranked tasks are shuffled afresh on every request.
    pool.sort(key=lambda shape: (
        candidates[shape].state == "MASTERED", shape in (previous or ()), -recent.get(shape, 12),
        candidates[shape].units == candidates[shape].Question.max_units,
    ))
    chosen = pool[:count]
    random.shuffle(chosen)
    if len(chosen) > 1 and chosen == previous:
        chosen.append(chosen.pop(0))
    snapshots = []
    for shape in chosen:
        row = candidates[shape]
        question = row.Question
        snapshots.append({
            "sourceId": row.source_id, "question": {**public_question(question), "id": identifier()},
            "rule": row.rule, "explanation": question.explanation,
            "explanationFormat": question.explanation_format or "plain",
        })
    if not snapshots:
        raise ApiError(422, "NO_PRACTICE_QUESTIONS", "当前缺少可用于练习的已公开题目。")
    item = PracticeSet(id=identifier(), student_id=current_user.id, title=title, snapshots=snapshots, created_at=now())
    db.session.add(item)
    return set_dto(item, include=True), 201


def owned_set(set_id):
    item = db.session.get(PracticeSet, set_id)
    if item is None or item.student_id != current_user.id:
        not_found()
    sources = {snapshot["sourceId"] for snapshot in item.snapshots}
    source, query = eligible_rows(item.student_id)
    allowed = set(db.session.scalars(query.with_only_columns(source.source_id).where(source.source_id.in_(sources))))
    if allowed != sources:
        raise ApiError(409, "PRACTICE_CLOSED", "部分题目暂未公开，请重新生成练习。")
    return item


@bp.get(SETS + "/<set_id>")
@role_required("student")
def get_set(set_id):
    return set_dto(owned_set(set_id), include=True)


def stored_question(snapshot):
    return question_from_public(snapshot["question"])


def feedback(attempt, item, detail=False):
    marks = attempt.marks or {}
    report = {
        "id": attempt.id, "setId": attempt.set_id, "title": item.title, "state": attempt.state,
        "submittedAt": iso(attempt.submitted_at), "scoreUnits": sum(mark["scoreUnits"] for mark in marks.values()) if attempt.state == "GRADED" else None,
        "maxScoreUnits": sum(snapshot["question"]["maxScoreUnits"] for snapshot in item.snapshots),
    }
    if detail:
        report["answers"] = []
        for snapshot in item.snapshots:
            question = stored_question(snapshot)
            entry = {"question": snapshot["question"], "answer": attempt.answers.get(question.key)}
            if attempt.state == "GRADED":
                entry.update(
                    scoreUnits=marks[question.key]["scoreUnits"], solution=solution(question, snapshot["rule"]),
                    explanation=snapshot["explanation"], explanationFormat=snapshot["explanationFormat"],
                )
                entry.update(public_feedback(question, snapshot["rule"], entry["answer"], marks[question.key]))
            report["answers"].append(entry)
    return report


@bp.get(ATTEMPTS)
@role_required("student")
def attempts():
    return page_of(
        select(PracticeAttempt, PracticeSet)
        .join(PracticeSet, PracticeSet.id == PracticeAttempt.set_id)
        .where(PracticeAttempt.student_id == current_user.id)
        .order_by(PracticeAttempt.submitted_at.desc(), PracticeAttempt.id),
        lambda row: feedback(*row), scalars=False,
    )


@bp.get(ATTEMPTS + "/<attempt_id>")
@role_required("student")
def get_attempt(attempt_id):
    attempt = db.session.get(PracticeAttempt, attempt_id)
    if attempt is None or attempt.student_id != current_user.id:
        not_found()
    return feedback(attempt, owned_set(attempt.set_id), detail=True)


def mark_answers(snapshots, answers):
    marks = {}
    deadline = monotonic() + current_app.config["JUDGE_SECONDS"]
    for snapshot in snapshots:
        question = stored_question(snapshot)
        rule, answer = snapshot["rule"], answers.get(question.key)
        if question.kind == FULL_PYTHON:
            units, checks = grade_tests(answer, rule["tests"], deadline,
                                        ignore_prompts=question.public.get("ignoreInputPrompts", False))
            marks[question.key] = {"scoreUnits": units, "tests": checks}
        elif question.kind == "programming":
            units, detail = grade_program(question, rule, answer, practice=True)
            if units is None:
                raise JobError("PYTHON_UNAVAILABLE")
            marks[question.key] = {"scoreUnits": units, "tests": detail["tests"]}
        else:
            marks[question.key] = {"scoreUnits": grade_answer(question, rule, answer)}
    return marks


def has_content(value):
    if isinstance(value, dict):
        return any(part.strip() for part in value.values())
    if isinstance(value, str):
        return bool(value.strip())
    return isinstance(value, bool) or bool(value)


@bp.post(SETS + "/<set_id>/attempts")
@write
@role_required("student")
def submit_practice(set_id):
    item = owned_set(set_id)
    body = payload(PracticeAnswers)
    answers = normalize_answers([stored_question(source) for source in item.snapshots], body.answers)
    if not any(has_content(value) for value in answers.values()):
        raise ApiError(422, "PRACTICE_EMPTY", "请先填写至少一道题。")
    data = canonical(answers)
    if len(data) > current_app.config["MAX_JSON_BYTES"]:
        raise ApiError(413, "ANSWERS_TOO_LARGE", "答题内容超过大小限制。")
    fingerprint = sha256(data).hexdigest()
    existing = db.session.scalar(select(PracticeAttempt).where(
        PracticeAttempt.set_id == item.id, PracticeAttempt.request_id == body.requestId,
    ))
    if existing:
        if existing.payload_hash != fingerprint:
            raise ApiError(409, "PRACTICE_REQUEST_CHANGED", "重试的练习内容已变化。")
        return feedback(existing, item, detail=True)
    programs = any(snapshot["question"]["type"] in {FULL_PYTHON, "programming"} for snapshot in item.snapshots)
    if programs:
        waiting = db.session.scalar(select(PracticeAttempt.id).where(
            PracticeAttempt.state == "PENDING_JUDGE", PracticeAttempt.student_id == current_user.id,
        ).limit(1))
        if waiting:
            raise ApiError(429, "PRACTICE_QUEUE_LIMIT", "上一份编程练习仍在判分。")
    attempt = PracticeAttempt(
        id=identifier(), set_id=item.id, student_id=current_user.id,
        request_id=body.requestId, payload_hash=fingerprint, answers=answers, submitted_at=now(),
        state="PENDING_JUDGE" if programs else "GRADED", marks=None if programs else mark_answers(item.snapshots, answers),
    )
    db.session.add(attempt)
    if programs:
        enqueue("practice", attempt.id, {"practiceId": attempt.id})
    return feedback(attempt, item, detail=True), 202 if programs else 201


def save_marks(attempt_id, marks, error=None):
    attempt = db.session.get(PracticeAttempt, attempt_id)
    if attempt is not None and attempt.state == "PENDING_JUDGE":
        attempt.marks = marks
        attempt.state = "PENDING_REVIEW" if error else "GRADED"
        attempt.error_code = error


def process(content):
    attempt = db.session.get(PracticeAttempt, content["practiceId"])
    if attempt is None or attempt.state != "PENDING_JUDGE":
        return None
    item = db.session.get(PracticeSet, attempt.set_id)
    attempt_id, answers, snapshots = attempt.id, attempt.answers, item.snapshots
    db.session.remove()
    marks = mark_answers(snapshots, answers)
    return lambda: save_marks(attempt_id, marks)


handler = Handler(process, lambda content, error: save_marks(content["practiceId"], None, error))
