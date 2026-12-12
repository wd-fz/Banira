"""Authenticated classroom rounds and their role-specific projections."""

from collections import Counter
from datetime import timedelta
from hashlib import sha256
from typing import Annotated, Any, Literal

from flask import Blueprint, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import func, select

from ..common import ApiError, Input, audit, iso, not_found, now, page_of, payload, role_required, write
from ..homework_versions import version_document
from ..hwf import canonical, read_native
from ..models import (
    BankQuestion,
    BankRevision,
    Homework,
    LiveParticipant,
    LiveQuiz,
    LiveResponse,
    LiveRound,
    LiveTarget,
    Question,
    Version,
    db,
    identifier,
)
from ..ops_permit import owner_id as teaching_owner_id
from ..publications import active_class_roster
from ..scoring import answered, grade_answer, normalize_answers, question_from_public, solution
from ..settings import current_settings
from .bank import latest_query
from .homework import owned_version
from .teacher import class_options

bp = Blueprint("live", __name__)
TEACHER = "/teacher/live-quizzes"
STUDENT = "/student/live-quizzes"
OBJECTIVE = ("single_choice", "multiple_choice", "true_false", "fill_blank")
Key = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Duration = Annotated[int, Field(ge=5, le=3600)]


class LiveQuizInput(Input):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    classIds: Annotated[list[Key], Field(min_length=1, max_length=100)]
    source: Literal["version", "bank"]
    sourceId: Key | None = None
    questionIds: Annotated[list[Key], Field(min_length=1, max_length=50)]
    durationSeconds: Duration = 30
    allowChanges: bool = True


class LiveQuizControl(Input):
    revision: Annotated[int, Field(ge=0)]
    action: Literal["start", "close", "reveal", "next", "end", "cancel", "reveal-all"]
    durationSeconds: Duration | None = None


class LiveAnswerInput(Input):
    answer: Any
    requestId: Annotated[str, StringConstraints(min_length=8, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")]
    baseRevision: Annotated[int, Field(ge=0)]


def owned(quiz_id):
    quiz = db.session.get(LiveQuiz, quiz_id)
    if quiz is None or quiz.owner_id != teaching_owner_id():
        not_found()
    return quiz


def participation(quiz_id):
    participant = db.session.get(LiveParticipant, (quiz_id, current_user.id))
    if participant is None:
        not_found()
    return participant, db.session.get(LiveQuiz, quiz_id)


def summary(quiz):
    return {
        "id": quiz.id, "title": quiz.title, "state": quiz.state, "revision": quiz.revision,
        "createdAt": iso(quiz.created_at), "startedAt": iso(quiz.started_at), "endedAt": iso(quiz.ended_at),
    }


def round_at(quiz, position=None):
    return db.session.scalar(
        select(LiveRound).where(
            LiveRound.quiz_id == quiz.id, LiveRound.position == (quiz.position if position is None else position),
        )
    )


def answer_data(response):
    return {
        "revision": response.revision, "answer": response.answer, "receivedAt": iso(response.received_at),
    }


def distribution(round_):
    rows = db.session.execute(
        select(LiveResponse.answer, LiveResponse.score_units).where(LiveResponse.round_id == round_.id)
    ).all()
    if len(rows) < 5:
        return None
    question = round_.question
    if question["type"] == "fill_blank":
        correct = sum(units == question["maxScoreUnits"] for _, units in rows)
        return [{"id": "full", "label": "全对", "count": correct},
                {"id": "other", "label": "其余作答", "count": len(rows) - correct}]
    counts = Counter(
        key for answer, _ in rows for key in (answer if isinstance(answer, list) else [answer])
    )
    options = question.get("options") or [{"id": True, "text": "正确"}, {"id": False, "text": "错误"}]
    return [
        {"id": str(option["id"]), "label": option["text"], "count": counts[option["id"]]}
        for option in options
    ]


def public_round(round_, stamp):
    effective = "CLOSED" if round_.state == "OPEN" and round_.closes_at <= stamp else round_.state
    info = {
        "id": round_.id, "number": round_.position + 1, "state": effective,
        "question": round_.question, "closesAt": iso(round_.closes_at),
    }
    if effective == "REVEALED":
        info.update(
            solution=solution(question_from_public(round_.question), round_.rule),
            distribution=distribution(round_),
        )
    return info


def state(quiz, *, teacher=False, joined=False):
    stamp = now()
    counts = db.session.execute(
        select(func.count(LiveParticipant.student_id), func.count(LiveParticipant.joined_at))
        .where(LiveParticipant.quiz_id == quiz.id)
    ).one()
    result = {
        **summary(quiz), "round": None, "serverNow": iso(stamp),
        "joinedCount": counts[1], "audienceCount": counts[0], "allowChanges": quiz.allow_changes,
        "roundCount": db.session.scalar(select(func.count()).select_from(LiveRound).where(LiveRound.quiz_id == quiz.id)),
        "unrevealedCount": db.session.scalar(select(func.count()).select_from(closed_rounds(quiz).subquery()))
        if quiz.state == "ENDED" else 0,
        "joined": joined,
    }
    if not (teacher or joined) or quiz.position < 0:
        return result
    current = round_at(quiz)
    result["round"] = live_round = public_round(current, stamp)
    live_round["responseCount"] = db.session.scalar(
        select(func.count()).select_from(LiveResponse).where(LiveResponse.round_id == current.id)
    )
    if teacher:
        return result
    if response := db.session.get(LiveResponse, (current.id, current_user.id)):
        live_round["receipt"] = answer_data(response)
        if current.state == "REVEALED":
            live_round["scoreUnits"] = response.score_units
    if quiz.state == "ENDED":
        rows = db.session.execute(
            select(LiveRound, LiveResponse).outerjoin(
                LiveResponse, (LiveResponse.round_id == LiveRound.id) & (LiveResponse.student_id == current_user.id),
            )
            .where(LiveRound.quiz_id == quiz.id, LiveRound.state == "REVEALED").order_by(LiveRound.position)
        )
        result["results"] = [
            {"number": round_.position + 1, "question": round_.question, "answer": row.answer if row else None,
             "scoreUnits": row.score_units if row else 0,
             "solution": solution(question_from_public(round_.question), round_.rule)}
            for round_, row in rows
        ]
    return result


@bp.get(TEACHER)
@role_required("teacher")
def teacher_list():
    versions = db.session.execute(
        select(Version.id, Version.title, Version.number).join(Homework, Homework.id == Version.homework_id)
        .where(Homework.owner_id == teaching_owner_id(), Version.renderer == "native", Homework.archived_at.is_(None))
        .order_by(Version.created_at.desc(), Version.id).limit(100)
    )
    return {
        "quizzes": page_of(
            select(LiveQuiz).where(LiveQuiz.owner_id == teaching_owner_id())
            .order_by(LiveQuiz.created_at.desc(), LiveQuiz.id), summary,
        ),
        "classes": class_options(active_only=True),
        "versions": [{"id": key, "text": f"{title} · 版本 {number}"} for key, title, number in versions],
    }


@bp.get(TEACHER + "/questions")
@role_required("teacher")
def question_options():
    term = request.args.get("q", "").strip()[:160]
    if version_id := request.args.get("version"):
        version = owned_version(version_id)
        if version.renderer != "native":
            not_found()
        query = select(Question).where(Question.version_id == version.id, Question.kind.in_(OBJECTIVE))
        if term:
            query = query.where(Question.public["content"].as_string().icontains(term, autoescape=True))
        return page_of(query.order_by(Question.position), lambda row: {
            "id": row.key, "text": row.public["content"][:160], "kind": row.kind,
        })
    query = latest_query().where(BankQuestion.archived_at.is_(None), BankRevision.kind.in_(OBJECTIVE))
    if term:
        query = query.where(BankRevision.document["content"].as_string().icontains(term, autoescape=True))
    return page_of(query.order_by(BankQuestion.updated_at.desc(), BankQuestion.id), lambda row: {
        "id": row[1].id, "text": row[1].document["content"][:160], "kind": row[1].kind,
    }, scalars=False)


def source_questions(body):
    if len(set(body.questionIds)) != len(body.questionIds):
        raise ApiError(422, "DUPLICATE_QUESTIONS", "一道题只能添加一次。")
    if body.source == "bank":
        rows = db.session.execute(latest_query().where(
            BankRevision.id.in_(body.questionIds), BankQuestion.archived_at.is_(None),
        ))
        questions = {revision.id: revision.document for _, revision in rows}
    else:
        version = owned_version(body.sourceId)
        if version.renderer != "native":
            raise ApiError(422, "NATIVE_REQUIRED", "实时课堂使用原生作业的客观题。")
        questions = {question["id"]: question for question in version_document(version)["questions"]}
    if any(key not in questions for key in body.questionIds):
        not_found()
    chosen = [questions[key] for key in body.questionIds]
    if any(question["type"] not in OBJECTIVE for question in chosen):
        raise ApiError(422, "LIVE_QUESTION_TYPE", "课堂支持选择、判断和填空题。")
    read_native({"schemaVersion": 2, "renderer": "native", "title": body.title, "questions": [
        {**question, "id": str(index)} for index, question in enumerate(chosen)
    ]})
    return chosen


@bp.post(TEACHER)
@write
@role_required("teacher")
def create_quiz():
    body = payload(LiveQuizInput)
    classes, _ = active_class_roster(teaching_owner_id(), body.classIds)
    questions = source_questions(body)
    quiz = LiveQuiz(
        id=identifier(), owner_id=teaching_owner_id(), title=body.title, state="LOBBY", revision=0,
        position=-1, duration_seconds=body.durationSeconds, allow_changes=body.allowChanges, created_at=now(),
    )
    db.session.add(quiz)
    db.session.flush()
    db.session.add_all(LiveTarget(quiz_id=quiz.id, class_id=classroom.id) for classroom in classes)
    for index, question in enumerate(questions):
        round_id = identifier()
        public = {key: value for key, value in question.items() if key in (
            "type", "content", "contentFormat", "maxScoreUnits", "options", "blanks",
        )}
        db.session.add(LiveRound(
            id=round_id, quiz_id=quiz.id, position=index, state="READY",
            question={**public, "id": round_id}, rule=question["grading"],
        ))
    audit("create_live_quiz", "live_quiz", quiz.id)
    return summary(quiz), 201


@bp.get(TEACHER + "/<quiz_id>")
@role_required("teacher")
def teacher_state(quiz_id):
    return state(owned(quiz_id), teacher=True)


@bp.get(TEACHER + "/<quiz_id>/projection")
@role_required("teacher")
def projection(quiz_id):
    result = state(owned(quiz_id), teacher=True)
    if result["round"]:
        result["round"].pop("solution", None)
    return result


def open_round(round_, duration, timestamp):
    round_.state = "OPEN"
    round_.opens_at = timestamp
    round_.closes_at = timestamp + timedelta(seconds=duration)


def close_round(round_, timestamp):
    round_.state = "CLOSED"
    round_.closes_at = min(round_.closes_at, timestamp)


def closed_rounds(quiz):
    return select(LiveRound).where(LiveRound.quiz_id == quiz.id, LiveRound.state == "CLOSED")


def publish_results(quiz, timestamp):
    if quiz.state != "ENDED":
        return False
    waiting = db.session.scalars(closed_rounds(quiz)).all()
    for round_ in waiting:
        round_.state, round_.revealed_at = "REVEALED", timestamp
    return bool(waiting)


def start(quiz, duration, timestamp):
    if quiz.state != "LOBBY":
        return False
    class_ids = db.session.scalars(select(LiveTarget.class_id).where(LiveTarget.quiz_id == quiz.id)).all()
    _, roster = active_class_roster(quiz.owner_id, class_ids)
    ids = {row.student_id for row in roster}
    if not ids:
        raise ApiError(422, "NO_RECIPIENTS", "所选班级没有启用的学生。")
    if len(ids) > current_settings()["classroomLimit"]:
        raise ApiError(422, "LIVE_CAPACITY", "参加人数超过管理员设置的课堂上限。")
    db.session.add_all(LiveParticipant(quiz_id=quiz.id, student_id=student) for student in ids)
    quiz.state, quiz.position, quiz.started_at = "ACTIVE", 0, timestamp
    open_round(round_at(quiz), duration, timestamp)
    return True


def progress(quiz, action, duration, timestamp):
    if action == "start":
        return start(quiz, duration, timestamp)
    if action == "cancel" and quiz.state == "LOBBY":
        quiz.state, quiz.ended_at = "CANCELLED", timestamp
        return True
    if action == "reveal-all":
        return publish_results(quiz, timestamp)
    if quiz.state != "ACTIVE":
        return False
    current = round_at(quiz)
    open_for_answers = current.state == "OPEN" and current.closes_at > timestamp
    if action == "close" and current.state == "OPEN":
        close_round(current, timestamp)
    elif action == "reveal" and current.state in {"OPEN", "CLOSED"} and not open_for_answers:
        current.state, current.revealed_at = "REVEALED", timestamp
    elif action == "next" and not open_for_answers:
        following = round_at(quiz, quiz.position + 1)
        if following is None:
            return False
        if current.state == "OPEN":
            close_round(current, timestamp)
        quiz.position += 1
        open_round(following, duration, timestamp)
    elif action == "end":
        if current.state == "OPEN":
            close_round(current, timestamp)
        quiz.state, quiz.ended_at = "ENDED", timestamp
    else:
        return False
    return True


@bp.post(TEACHER + "/<quiz_id>/control")
@write
@role_required("teacher")
def control(quiz_id):
    quiz = owned(quiz_id)
    body = payload(LiveQuizControl)
    if quiz.revision != body.revision:
        raise ApiError(409, "LIVE_QUIZ_CONFLICT", "课堂状态已变化，请刷新。")
    duration = body.durationSeconds or quiz.duration_seconds
    if not progress(quiz, body.action, duration, now()):
        raise ApiError(409, "LIVE_QUIZ_TRANSITION", "当前状态无法执行此操作。")
    quiz.revision += 1
    audit("live_" + body.action, "live_quiz", quiz.id)
    return state(quiz, teacher=True)


@bp.get(STUDENT)
@role_required("student")
def student_list():
    query = select(LiveQuiz).join(LiveParticipant, LiveParticipant.quiz_id == LiveQuiz.id).where(
        LiveParticipant.student_id == current_user.id,
    )
    if request.args.get("status") == "active":
        query = query.where(LiveQuiz.state == "ACTIVE")
    return page_of(query.order_by(LiveQuiz.created_at.desc(), LiveQuiz.id), summary)


@bp.get(STUDENT + "/<quiz_id>/state")
@role_required("student")
def student_state(quiz_id):
    participant, quiz = participation(quiz_id)
    return state(quiz, joined=participant.joined_at is not None)


@bp.post(STUDENT + "/<quiz_id>/join")
@write
@role_required("student")
def join(quiz_id):
    participant, quiz = participation(quiz_id)
    if quiz.state != "ACTIVE" and participant.joined_at is None:
        raise ApiError(409, "LIVE_QUIZ_ENDED", "这场课堂测验已结束。")
    if participant.joined_at is None:
        participant.joined_at = now()
    return state(quiz, joined=True)


@bp.put(STUDENT + "/<quiz_id>/rounds/<round_id>/response")
@role_required("student")
def respond(quiz_id, round_id):
    received = now()
    return receive_answer(quiz_id, round_id, received, payload(LiveAnswerInput))


@write
def receive_answer(quiz_id, round_id, received, body):
    participant, quiz = participation(quiz_id)
    round_ = db.session.get(LiveRound, round_id)
    if round_ is None or round_.quiz_id != quiz.id or participant.joined_at is None:
        not_found()
    response = db.session.get(LiveResponse, (round_.id, participant.student_id))
    retry = response is not None and response.request_id == body.requestId
    if not retry and (
        quiz.state != "ACTIVE" or round_.position != quiz.position or round_.state != "OPEN"
        or round_.closes_at <= received
    ):
        raise ApiError(409, "LIVE_ROUND_CLOSED", "该题已停止接收作答。")
    question = question_from_public(round_.question)
    value = normalize_answers([question], {question.key: body.answer})[question.key]
    if question.kind == "fill_blank" and (
        not value or any(len(text) > 500 for text in value.values())
    ):
        raise ApiError(422, "LIVE_ANSWER_LENGTH", "课堂填空每空最多 500 字。")
    if not answered(question, value):
        raise ApiError(422, "LIVE_ANSWER_EMPTY", "请先填写答案。")
    fingerprint = sha256(canonical({"answer": value, "revision": body.baseRevision})).hexdigest()
    if retry:
        if response.payload_hash == fingerprint:
            return answer_data(response)
        raise ApiError(409, "LIVE_REQUEST_CHANGED", "重试时请使用原来的答案。")
    if response is not None and not quiz.allow_changes:
        raise ApiError(409, "LIVE_ANSWER_LOCKED", "本场测验每题只能作答一次。")
    if body.baseRevision != (response.revision if response else 0):
        raise ApiError(409, "LIVE_RESPONSE_CONFLICT", "作答在其他窗口更新，请同步后重试。")
    if response is None:
        response = LiveResponse(round_id=round_.id, student_id=participant.student_id, revision=0)
        db.session.add(response)
    response.answer = value
    response.revision += 1
    response.request_id, response.payload_hash = body.requestId, fingerprint
    response.received_at = received
    response.score_units = grade_answer(question, round_.rule, value)
    return answer_data(response)
