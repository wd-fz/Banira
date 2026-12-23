"""Authenticated classroom rounds and their role-specific projections."""

from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
from typing import Annotated, Any, Literal

from flask import Blueprint, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import and_, func, or_, select

from ..common import ApiError, Input, audit, iso, not_found, now, page_of, payload, role_required, write
from ..homework_versions import version_document
from ..hwf import canonical, read_native
from ..models import (
    BankQuestion,
    BankRevision,
    ClassMember,
    ClassRoom,
    Homework,
    LiveParticipant,
    LiveQuiz,
    LiveResponse,
    LiveRound,
    LiveTarget,
    Question,
    User,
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
    action: Literal[
        "start", "close", "reveal", "next", "end", "cancel", "reveal-all",
        "project-answer", "project-explanation", "hide-answer",
    ]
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


def lobby_roster():
    # Eligibility is live until start. Membership in two target classes counts once.
    return (
        select(LiveTarget.quiz_id, ClassMember.student_id)
        .join(ClassRoom, ClassRoom.id == LiveTarget.class_id)
        .join(ClassMember, ClassMember.class_id == LiveTarget.class_id)
        .join(User, User.id == ClassMember.student_id)
        .join(LiveQuiz, LiveQuiz.id == LiveTarget.quiz_id)
        .where(LiveQuiz.state == "LOBBY", ClassRoom.archived_at.is_(None), ClassRoom.owner_id == LiveQuiz.owner_id,
               User.active.is_(True), User.role == "student")
        .distinct()
    )


def participation(quiz_id):
    quiz = db.session.get(LiveQuiz, quiz_id)
    if quiz is None:
        not_found()
    participant = db.session.get(LiveParticipant, (quiz_id, current_user.id))
    if quiz.state == "LOBBY":
        eligible = lobby_roster().where(LiveTarget.quiz_id == quiz_id, ClassMember.student_id == current_user.id)
        if not db.session.scalar(eligible):
            not_found()
    elif participant is None:
        not_found()
    return participant, quiz


def headcount(quiz):
    if quiz.state == "LOBBY":
        eligible = lobby_roster().where(LiveTarget.quiz_id == quiz.id).subquery()
        query = (
            select(func.count(eligible.c.student_id), func.count(LiveParticipant.joined_at))
            .select_from(eligible).outerjoin(LiveParticipant, and_(
                LiveParticipant.quiz_id == quiz.id, LiveParticipant.student_id == eligible.c.student_id,
            ))
        )
    else:
        query = select(func.count(LiveParticipant.student_id), func.count(LiveParticipant.joined_at)).where(
            LiveParticipant.quiz_id == quiz.id
        )
    return db.session.execute(query).one()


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


def distribution(question, rows):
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


def released_answer(round_, *, explain=True):
    result = {"solution": solution(question_from_public(round_.question), round_.rule)}
    if explain and round_.explanation:
        result.update(explanation=round_.explanation, explanationFormat=round_.explanation_format or "plain")
    return result


def public_round(round_, stamp, *, teacher, projecting):
    effective = "CLOSED" if round_.state == "OPEN" and round_.closes_at <= stamp else round_.state
    info = {
        "id": round_.id, "number": round_.position + 1, "state": effective,
        "question": round_.question, "closesAt": iso(round_.closes_at),
    }
    if effective == "REVEALED":
        rows = db.session.execute(
            select(LiveResponse.answer, LiveResponse.score_units).where(LiveResponse.round_id == round_.id)
        ).all()
        info["distribution"] = distribution(round_.question, rows) if len(rows) >= 5 else None
        if not projecting or round_.projection_mode in ("answer", "explanation"):
            info.update(released_answer(round_, explain=not projecting or round_.projection_mode == "explanation"))
        if teacher and not projecting:
            info["projectionMode"] = round_.projection_mode
    return info


def state(quiz, *, teacher=False, joined=False, projecting=False):
    stamp = now()
    counts = headcount(quiz)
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
    result["round"] = live_round = public_round(current, stamp, teacher=teacher, projecting=projecting)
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
             **released_answer(round_)}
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
            explanation=(question.get("explanation") or "").strip() or None,
            explanation_format=question.get("explanationFormat"),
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
    return state(owned(quiz_id), teacher=True, projecting=True)


@bp.get(TEACHER + "/<quiz_id>/report")
@role_required("teacher")
def report(quiz_id):
    quiz = owned(quiz_id)
    if quiz.state != "ENDED":
        raise ApiError(409, "LIVE_REPORT_NOT_READY", "课堂结束后可查看课后报告。")
    # Deliberately separate from the polling and projector responses. Keep the
    # roster in account order and omit individual scores, answers and rankings.
    people = [
        {"id": student_id, "displayName": name, "username": username, "joined": joined_at is not None}
        for student_id, name, username, joined_at in db.session.execute(
            select(User.id, User.display_name, User.username, LiveParticipant.joined_at)
            .join(LiveParticipant, LiveParticipant.student_id == User.id)
            .where(LiveParticipant.quiz_id == quiz.id).order_by(User.username_key, User.id)
        )
    ]
    responses = defaultdict(dict)
    for key, student, answer, units in db.session.execute(
        select(LiveResponse.round_id, LiveResponse.student_id, LiveResponse.answer, LiveResponse.score_units)
        .join(LiveRound, LiveRound.id == LiveResponse.round_id).where(LiveRound.quiz_id == quiz.id)
    ):
        responses[key][student] = (answer, units)
    rounds = []
    for item in db.session.scalars(select(LiveRound).where(LiveRound.quiz_id == quiz.id).order_by(LiveRound.position)):
        rows = responses[item.id]
        opened = item.opens_at is not None
        correct = sum(units == item.question["maxScoreUnits"] for _, units in rows.values())
        rounds.append({
            "number": item.position + 1, "question": item.question, "opened": opened,
            "responseCount": len(rows), "correctCount": correct,
            "correctRate": round(correct * 100 / len(rows), 1) if rows else None,
            "distribution": distribution(item.question, rows.values()) if opened else [],
            "missing": [p["id"] for p in people if p["joined"] and p["id"] not in rows] if opened else [],
        })
    return {"members": people, "rounds": rounds}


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
    waiting = {
        entry.student_id: entry for entry in db.session.scalars(
            select(LiveParticipant).where(LiveParticipant.quiz_id == quiz.id)
        )
    }
    for removed in waiting.keys() - ids:
        db.session.delete(waiting[removed])
    db.session.add_all(LiveParticipant(quiz_id=quiz.id, student_id=student) for student in ids - waiting.keys())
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
    modes = {"project-answer": "answer", "project-explanation": "explanation", "hide-answer": "hidden"}
    if action in modes:
        current = round_at(quiz)
        if current is None or current.state != "REVEALED":
            return False
        if action == "project-explanation" and not current.explanation:
            return False
        current.projection_mode = modes[action]
        return True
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
    waiting = lobby_roster().where(ClassMember.student_id == current_user.id).subquery()
    frozen = select(LiveParticipant.quiz_id).where(LiveParticipant.student_id == current_user.id)
    query = select(LiveQuiz).where(or_(
        LiveQuiz.id.in_(select(waiting.c.quiz_id)), and_(LiveQuiz.state != "LOBBY", LiveQuiz.id.in_(frozen)),
    ))
    ongoing = LiveQuiz.state.in_(["LOBBY", "ACTIVE"])
    if request.args.get("status") == "active":
        query = query.where(ongoing)
    return page_of(query.order_by(ongoing.desc(), LiveQuiz.created_at.desc(), LiveQuiz.id), summary)


@bp.get(STUDENT + "/<quiz_id>/state")
@role_required("student")
def student_state(quiz_id):
    participant, quiz = participation(quiz_id)
    return state(quiz, joined=participant is not None and participant.joined_at is not None)


@bp.post(STUDENT + "/<quiz_id>/join")
@write
@role_required("student")
def join(quiz_id):
    participant, quiz = participation(quiz_id)
    if participant is None:
        participant = LiveParticipant(quiz_id=quiz.id, student_id=current_user.id)
        db.session.add(participant)
    if quiz.state not in ("LOBBY", "ACTIVE") and participant.joined_at is None:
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
    if participant is None or round_ is None or round_.quiz_id != quiz.id or participant.joined_at is None:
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
