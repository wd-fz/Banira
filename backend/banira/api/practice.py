"""Private review history and immutable practice snapshots."""

from hashlib import sha256
from time import monotonic
from typing import Annotated, Any, Literal

from flask import Blueprint, current_app, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import and_, exists, func, select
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


def eligible_rows(student_id):
    active_question = aliased(Question)
    active_assignment = aliased(Assignment)
    still_assigned = (
        select(active_question.id)
        .select_from(active_assignment)
        .join(active_question, active_question.version_id == active_assignment.version_id)
        .join(AssignmentStudent, AssignmentStudent.assignment_id == active_assignment.id)
        .where(
            AssignmentStudent.student_id == student_id, active_assignment.withdrawn_at.is_(None),
            (active_assignment.deadline_at.is_(None) | (active_assignment.deadline_at > now())),
            (active_assignment.solution_policy == "deadline") | (
                active_assignment.stopped_at.is_(None) & ~select(Submission.id).where(
                    Submission.assignment_id == active_assignment.id, Submission.student_id == student_id,
                ).correlate(active_assignment).exists()
            ),
            active_question.kind == Question.kind,
            active_question.public["content"].as_string() == Question.public["content"].as_string(),
        ).exists()
    )
    return (
        select(Answer, Question, Grade, Assignment, AnswerKey.rule, ReviewNote)
        .join(Question, Question.id == Answer.question_id)
        .join(Submission, Submission.id == Answer.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .join(Grade, Grade.answer_id == Answer.id)
        .outerjoin(AnswerKey, AnswerKey.question_id == Question.id)
        .outerjoin(ReviewNote, and_(ReviewNote.answer_id == Answer.id, ReviewNote.student_id == student_id))
        .where(
            Submission.student_id == student_id, Submission.status == "GRADED", ~Submission.judge_pending,
            (Assignment.deadline_at.is_(None) | (Assignment.deadline_at <= now())), Grade.units.is_not(None), ~still_assigned,
        )
    )


def review_data(row):
    answer, question, grade, assignment, rule, mark = row
    return {
        "id": answer.id, "assignmentId": assignment.id, "assignmentTitle": assignment.title,
        "question": public_question(question), "knowledge": question.knowledge or [],
        "answer": answer.value, "scoreUnits": grade.units, "solution": solution(question, rule),
        **public_feedback(question, rule, answer.value, grade.detail),
        "explanation": question.explanation, "explanationFormat": question.explanation_format or "plain",
        "state": mark.state if mark else "NEW", "reviewCount": mark.review_count if mark else 0,
        "reviewedAt": iso(mark.updated_at) if mark else None,
    }


def with_topic(query, topic):
    labels = func.json_each(Question.knowledge).table_valued("value")
    return query.where(exists(select(labels.c.value).where(labels.c.value == topic)))


@bp.get(REVIEW)
@role_required("student")
def review_list():
    query = eligible_rows(current_user.id).where(Grade.units < Question.max_units)
    if value := request.args.get("knowledge", "").strip()[:40]:
        query = with_topic(query, value)
    if assignment := request.args.get("assignment"):
        query = query.where(Assignment.id == assignment)
    if kind := request.args.get("kind"):
        query = query.where(Question.kind == kind)
    if status := request.args.get("status"):
        query = query.where(ReviewNote.state == status if status != "NEW" else ReviewNote.state.is_(None) | (ReviewNote.state == status))
    return page_of(query.order_by(Assignment.deadline_at.desc(), Answer.id), review_data, scalars=False)


@bp.patch(REVIEW + "/<answer_id>")
@write
@role_required("student")
def update_review(answer_id):
    body = payload(ReviewStatus)
    row = db.session.execute(
        eligible_rows(current_user.id).where(Answer.id == answer_id, Grade.units < Question.max_units)
    ).first()
    if row is None:
        not_found()
    mark = row[5]
    if mark is None:
        mark = ReviewNote(student_id=current_user.id, answer_id=answer_id, review_count=0)
        db.session.add(mark)
    mark.state = body.state
    mark.updated_at = now()
    if body.state == "REVIEWED":
        mark.review_count += 1
    return {"message": "复习状态已保存。", "state": mark.state, "reviewCount": mark.review_count}


@bp.get("/student/practice/recommendations")
@role_required("student")
def recommendations():
    rows = db.session.execute(eligible_rows(current_user.id).order_by(Assignment.deadline_at.desc()).limit(500))
    topics = {}
    for _, question, grade, _, _, _ in rows:
        if question.kind in SUBJECTIVE:
            continue
        for label in question.knowledge or []:
            total, wrong = topics.get(label, (0, 0))
            topics[label] = (total + 1, wrong + int(grade.units < question.max_units))
    return {"items": [
        {"topic": topic, "sampleSize": total, "missed": wrong} for topic, (total, wrong) in sorted(
            topics.items(), key=lambda entry: (-entry[1][1] / entry[1][0], -entry[1][0], entry[0])
        )[:20] if wrong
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
    query = eligible_rows(current_user.id).where(AnswerKey.rule.is_not(None), Question.kind.not_in(SUBJECTIVE))
    if body.reviewId:
        query = query.where(Answer.id == body.reviewId, Grade.units < Question.max_units)
        count = 1
    else:
        count = body.count
        if body.topic:
            query = with_topic(query, body.topic)
    rows = db.session.execute(query.order_by(
        (Grade.units < Question.max_units).desc(), Assignment.deadline_at.desc(), Answer.id,
    ).limit(500))
    snapshots, seen = [], set()
    for answer, question, _, _, rule, _ in rows:
        shape = practice_shape(question)
        if shape in seen:
            continue
        seen.add(shape)
        snapshots.append({
            "sourceId": answer.id, "question": {**public_question(question), "id": identifier()},
            "rule": rule, "explanation": question.explanation, "explanationFormat": question.explanation_format or "plain",
        })
        if len(snapshots) == count:
            break
    if not snapshots:
        raise ApiError(422, "NO_PRACTICE_QUESTIONS", "当前缺少可用于练习的已公开题目。")
    title = body.topic + " · 专项练习" if body.topic else "错题练习"
    item = PracticeSet(id=identifier(), student_id=current_user.id, title=title, snapshots=snapshots, created_at=now())
    db.session.add(item)
    return set_dto(item, include=True), 201


def owned_set(set_id):
    item = db.session.get(PracticeSet, set_id)
    if item is None or item.student_id != current_user.id:
        not_found()
    sources = {snapshot["sourceId"] for snapshot in item.snapshots}
    allowed = {row[0].id for row in db.session.execute(eligible_rows(item.student_id).where(Answer.id.in_(sources)))}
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
            units, checks = grade_tests(answer, rule["tests"], deadline)
            marks[question.key] = {"scoreUnits": units, "tests": checks}
        elif question.kind == "programming":
            units, detail = grade_program(question, rule, answer, practice=True)
            if units is None:
                raise JobError("PYTHON_UNAVAILABLE")
            marks[question.key] = {"scoreUnits": units, "tests": detail["tests"]}
        else:
            marks[question.key] = {"scoreUnits": grade_answer(question, rule, answer)}
    return marks


@bp.post(SETS + "/<set_id>/attempts")
@write
@role_required("student")
def submit_practice(set_id):
    item = owned_set(set_id)
    body = payload(PracticeAnswers)
    answers = normalize_answers([stored_question(source) for source in item.snapshots], body.answers)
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
