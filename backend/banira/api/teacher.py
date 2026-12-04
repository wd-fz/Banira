import csv
import io
from typing import Annotated

from flask import Blueprint, Response, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import and_, case, exists, func, select

from ..common import (
    ApiError,
    Input,
    audit,
    from_local,
    iso,
    not_found,
    now,
    page_of,
    payload,
    role_required,
    write,
)
from ..hwf import SUBJECTIVE
from ..judging import KIND as FULL_PYTHON
from ..judging import queue as queue_judge
from ..models import (
    Answer,
    AnswerKey,
    Assignment,
    AssignmentStudent,
    AssignmentStudentClass,
    AssignmentTarget,
    ClassMember,
    ClassRoom,
    Draft,
    Grade,
    GradingLog,
    Homework,
    Question,
    Submission,
    User,
    Version,
    db,
    identifier,
)
from ..queries import assignment_labels, attempt_status, filter_status, receipt_status, version_stats
from ..scoring import public_question, score_summary

# A teacher may score these: legacy subjective kinds, and programs, whose
# automatic score they can review or give when the sandbox could not run.
REVIEWABLE = SUBJECTIVE | {"programming", FULL_PYTHON}

bp = Blueprint("teacher", __name__)
PREFIX = "/teacher/assignments"
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class PublishInput(Input):
    versionId: Identifier
    classIds: Annotated[list[Identifier], Field(min_length=1, max_length=100)]
    deadlineLocal: Annotated[str, StringConstraints(max_length=64)]
    expectedAudienceCount: Annotated[int, Field(ge=0)] | None = None


class Deadline(Input):
    deadlineLocal: Annotated[str, StringConstraints(max_length=64)]


class GradeInput(Input):
    questionId: Identifier
    scoreUnits: Annotated[int, Field(ge=0)] | None
    feedback: Annotated[str, StringConstraints(max_length=4000)] = ""


class GradeSet(Input):
    revision: Annotated[int, Field(ge=0)]
    grades: Annotated[list[GradeInput], Field(min_length=1, max_length=200)]


def owned_assignment(assignment_id):
    assignment = db.session.get(Assignment, assignment_id)
    if not assignment or assignment.owner_id != current_user.id:
        not_found()
    return assignment


def selected_class(class_id):
    if not class_id:
        return None
    if not db.session.scalar(
        select(ClassRoom.id).where(ClassRoom.id == class_id, ClassRoom.owner_id == current_user.id)
    ):
        not_found()
    return class_id


def snapshot_filter(class_id):
    return exists().where(
        AssignmentStudentClass.class_id == class_id,
        AssignmentStudentClass.assignment_id == AssignmentStudent.assignment_id,
        AssignmentStudentClass.student_id == AssignmentStudent.student_id,
    )


def frozen_roster(assignment_id, class_id=None):
    query = select(AssignmentStudent.student_id).where(AssignmentStudent.assignment_id == assignment_id)
    if class_id:
        query = query.where(snapshot_filter(class_id))
    return query


def class_options(active_only=False):
    query = select(ClassRoom.id, ClassRoom.name).where(ClassRoom.owner_id == current_user.id)
    if active_only:
        query = query.where(ClassRoom.archived_at.is_(None))
    return [
        {"id": row.id, "text": row.name}
        for row in db.session.execute(query.order_by(ClassRoom.name, ClassRoom.id))
    ]


def assignment_options():
    return [
        {"id": key, "text": title}
        for key, title in db.session.execute(
            select(Assignment.id, Assignment.title)
            .where(
                Assignment.owner_id == current_user.id,
            )
            .order_by(Assignment.published_at.desc(), Assignment.id)
        )
    ]


def publication_query():
    labels = assignment_labels()
    roster = (
        select(AssignmentStudent.assignment_id, func.count().label("count"))
        .group_by(AssignmentStudent.assignment_id)
        .subquery()
    )
    submissions = (
        select(
            Submission.assignment_id,
            func.count().label("count"),
            func.sum(case(((Submission.status == "PENDING_REVIEW") & ~Submission.judge_pending, 1), else_=0)).label("pending"),
        )
        .group_by(Submission.assignment_id)
        .subquery()
    )
    return (
        select(
            Assignment,
            labels.c.label,
            roster.c.count,
            submissions.c.count,
            submissions.c.pending,
        )
        .outerjoin(labels, labels.c.assignment_id == Assignment.id)
        .outerjoin(
            roster,
            roster.c.assignment_id == Assignment.id,
        )
        .outerjoin(submissions, submissions.c.assignment_id == Assignment.id)
        .where(
            Assignment.owner_id == current_user.id,
        )
        .order_by(Assignment.published_at.desc(), Assignment.id)
    )


def publication_data(row):
    assignment, label, audience, submitted, review = row
    return {
        "id": assignment.id,
        "title": assignment.title,
        "publishedAt": iso(assignment.published_at),
        "deadlineAt": iso(assignment.deadline_at),
        "classLabel": label or "",
        "audienceCount": audience or 0,
        "submittedCount": submitted or 0,
        "reviewCount": review or 0,
    }


def publication_draft(body):
    version = db.session.scalar(
        select(Version)
        .join(Homework, Homework.id == Version.homework_id)
        .where(
            Version.id == body.versionId,
            Homework.owner_id == current_user.id,
            Homework.archived_at.is_(None),
        )
    )
    if not version:
        not_found()
    ids = set(body.classIds)
    classes = list(
        db.session.scalars(
            select(ClassRoom)
            .where(
                ClassRoom.id.in_(ids),
                ClassRoom.owner_id == current_user.id,
                ClassRoom.archived_at.is_(None),
            )
            .order_by(ClassRoom.id)
        )
    )
    if len(classes) != len(ids):
        not_found()
    deadline = from_local(body.deadlineLocal)
    if deadline <= now():
        raise ApiError(422, "INVALID_DATE", "截止时间须晚于现在。")
    roster = db.session.execute(
        select(ClassMember.student_id, ClassMember.class_id)
        .join(
            User,
            User.id == ClassMember.student_id,
        )
        .where(ClassMember.class_id.in_(ids), User.active.is_(True), User.role == "student")
    ).all()
    return version, classes, deadline, roster


@bp.get("/teacher/dashboard")
@role_required("teacher")
def dashboard():
    owner = current_user.id
    class_count = db.session.scalar(
        select(func.count())
        .select_from(ClassRoom)
        .where(
            ClassRoom.owner_id == owner,
            ClassRoom.archived_at.is_(None),
        )
    )
    student_count = db.session.scalar(
        select(func.count(func.distinct(ClassMember.student_id)))
        .join(
            ClassRoom,
            ClassRoom.id == ClassMember.class_id,
        )
        .join(User, User.id == ClassMember.student_id)
        .where(
            ClassRoom.owner_id == owner,
            ClassRoom.archived_at.is_(None),
            User.active.is_(True),
        )
    )
    publication_count = db.session.scalar(
        select(func.count()).select_from(Assignment).where(Assignment.owner_id == owner)
    )
    review_count = db.session.scalar(
        select(func.count())
        .select_from(Submission)
        .join(
            Assignment,
            Assignment.id == Submission.assignment_id,
        )
        .where(Assignment.owner_id == owner, Submission.status == "PENDING_REVIEW", ~Submission.judge_pending)
    )
    return {
        "counts": {
            "classes": class_count,
            "students": student_count,
            "publications": publication_count,
            "review": review_count,
        },
        "recent": [publication_data(row) for row in db.session.execute(publication_query().limit(5))],
    }


@bp.get(PREFIX)
@role_required("teacher")
def publications():
    versions = db.session.execute(
        select(Version.id, Version.title, Version.number)
        .join(
            Homework,
            Homework.id == Version.homework_id,
        )
        .where(Homework.owner_id == current_user.id, Homework.archived_at.is_(None))
        .order_by(Version.created_at.desc())
    )
    versions = versions.all()
    questions = {}
    for question in db.session.scalars(
        select(Question)
        .where(Question.version_id.in_([key for key, _, _ in versions]))
        .order_by(Question.version_id, Question.position)
    ):
        content = " ".join(str(question.public.get("content", "")).split())
        questions.setdefault(question.version_id, []).append({
            "id": question.key,
            "type": question.kind,
            "content": content[:80] + ("…" if len(content) > 80 else ""),
            "knowledge": question.knowledge or [],
        })
    return {
        "assignments": page_of(publication_query(), publication_data, scalars=False),
        "versions": [{"id": key, "text": f"{title} · 版本 {number}"} for key, title, number in versions],
        "classes": class_options(active_only=True),
        # So knowledge points can be tagged while assigning, with the teacher's earlier ones suggested.
        "versionQuestions": questions,
        "knowledgeSuggestions": knowledge_suggestions(),
    }


def knowledge_suggestions():
    rows = db.session.scalars(
        select(Question.knowledge)
        .join(Version, Version.id == Question.version_id)
        .join(Homework, Homework.id == Version.homework_id)
        .where(Homework.owner_id == current_user.id, Question.knowledge.is_not(None))
    )
    counts = {}
    for points in rows:
        for point in points or []:
            counts[point] = counts.get(point, 0) + 1
    return sorted(counts, key=lambda point: (-counts[point], point))[:200]


@bp.post(PREFIX + "/preview")
@role_required("teacher")
def preview():
    _, _, _, roster = publication_draft(payload(PublishInput))
    return {"audienceCount": len({row.student_id for row in roster})}


@bp.post(PREFIX)
@write
@role_required("teacher")
def publish():
    body = payload(PublishInput)
    version, classes, deadline, roster = publication_draft(body)
    students = {row.student_id for row in roster}
    if not students:
        raise ApiError(422, "NO_RECIPIENTS", "所选班级没有启用的学生。")
    if body.expectedAudienceCount is not None and body.expectedAudienceCount != len(students):
        raise ApiError(409, "ROSTER_CHANGED", "名单已变化，请重新预览发布人数。")
    assignment = Assignment(
        id=identifier(),
        owner_id=current_user.id,
        version_id=version.id,
        title=version.title,
        published_at=now(),
        deadline_at=deadline,
    )
    db.session.add(assignment)
    db.session.flush()
    db.session.add_all(
        AssignmentTarget(assignment_id=assignment.id, class_id=entry.id, name=entry.name)
        for entry in classes
    )
    db.session.add_all(
        AssignmentStudent(assignment_id=assignment.id, student_id=student) for student in students
    )
    db.session.flush()
    db.session.add_all(
        AssignmentStudentClass(assignment_id=assignment.id, student_id=student, class_id=class_id)
        for student, class_id in roster
    )
    audit("publish", "assignment", assignment.id)
    return {
        "id": assignment.id,
        "audienceCount": len(students),
        "message": f"已发布给 {len(students)} 名学生。",
    }, 201


@bp.get(PREFIX + "/<assignment_id>")
@role_required("teacher")
def publication(assignment_id):
    row = db.session.execute(publication_query().where(Assignment.id == assignment_id)).first()
    if not row:
        not_found()
    return publication_data(row)


@bp.patch(PREFIX + "/<assignment_id>")
@write
@role_required("teacher")
def extend_deadline(assignment_id):
    assignment = owned_assignment(assignment_id)
    deadline = from_local(payload(Deadline).deadlineLocal)
    if deadline < assignment.deadline_at or deadline <= now():
        raise ApiError(422, "INVALID_DATE", "请选择晚于当前截止时间和现在的时间。")
    assignment.deadline_at = deadline
    audit("extend_deadline", "assignment", assignment_id)
    return {"message": "截止时间已更新。", "deadlineAt": iso(deadline)}


def submissions_query():
    stats = version_stats()
    state = attempt_status()
    query = (
        select(
            Submission,
            User.display_name,
            Assignment.title,
            state.label("status"),
            stats.c.max_units,
        )
        .select_from(AssignmentStudent)
        .join(Assignment, Assignment.id == AssignmentStudent.assignment_id)
        .join(
            User,
            User.id == AssignmentStudent.student_id,
        )
        .join(stats, stats.c.version_id == Assignment.version_id)
        .outerjoin(
            Submission,
            and_(Submission.assignment_id == Assignment.id, Submission.student_id == User.id),
        )
        .outerjoin(Draft, and_(Draft.assignment_id == Assignment.id, Draft.student_id == User.id))
        .where(
            Assignment.owner_id == current_user.id,
        )
    )
    return query, state


@bp.get("/teacher/submissions")
@bp.get(PREFIX + "/<assignment_id>/submissions")
@role_required("teacher")
def submissions(assignment_id=None):
    assignment_id = assignment_id or request.args.get("assignment")
    query, state = submissions_query()
    if assignment_id:
        owned_assignment(assignment_id)
        query = query.where(Assignment.id == assignment_id)
    query = filter_status(query, state, request.args.get("status")).order_by(
        Assignment.published_at.desc(),
        User.username_key,
        Assignment.id,
    )
    return {"assignments": assignment_options(), "rows": page_of(query, submission_row, scalars=False)}


def submission_row(row):
    submission, student, title, status, maximum = row
    return {
        "id": submission.id if submission else None,
        "studentName": student,
        "assignmentTitle": title,
        "status": status,
        "submittedAt": iso(submission.submitted_at) if submission else None,
        "totalScoreUnits": submission.total_units if submission else None,
        "maxScoreUnits": maximum,
    }


def review_record(submission_id):
    submission = db.session.get(Submission, submission_id)
    if not submission:
        not_found()
    assignment = owned_assignment(submission.assignment_id)
    rows = db.session.execute(
        select(Question, Answer, Grade)
        .join(Answer, Answer.question_id == Question.id)
        .join(
            Grade,
            Grade.answer_id == Answer.id,
        )
        .where(Answer.submission_id == submission.id)
        .order_by(Question.position)
    ).all()
    return submission, assignment, rows


@bp.get("/teacher/submissions/<submission_id>")
@role_required("teacher")
def review(submission_id):
    submission, assignment, rows = review_record(submission_id)
    programs = [question.id for question, _, _ in rows if question.kind in {"programming", FULL_PYTHON}]
    rules = {}
    if programs:
        query = select(AnswerKey.question_id, AnswerKey.rule).where(AnswerKey.question_id.in_(programs))
        rules = dict(db.session.execute(query).all())
    return {
        "id": submission.id,
        "assignmentId": assignment.id,
        "assignmentTitle": assignment.title,
        "studentName": db.session.get(User, submission.student_id).display_name,
        "revision": submission.revision,
        "submittedAt": iso(submission.submitted_at),
        "score": score_summary(submission, [row[0] for row in rows]),
        "answers": [
            {
                "question": public_question(question),
                "answer": answer.value,
                "editable": question.kind in REVIEWABLE,
                "scoreUnits": grade.units,
                "feedback": grade.feedback,
                **(
                    {"detail": grade.detail, "tests": rules[question.id].get("tests", [])}
                    if question.id in rules
                    else {}
                ),
            }
            for question, answer, grade in rows
        ],
    }


@bp.put("/teacher/submissions/<submission_id>/grades")
@write
@role_required("teacher")
def save_scores(submission_id):
    submission, _, rows = review_record(submission_id)
    body = payload(GradeSet)
    if submission.revision != body.revision:
        raise ApiError(409, "GRADE_CONFLICT", "评分已在其他窗口更新。请加载最新评分。")
    editable = {
        question.key: (question, grade) for question, _, grade in rows if question.kind in REVIEWABLE
    }
    submitted = {item.questionId: item for item in body.grades}
    if len(submitted) != len(body.grades) or not set(submitted) <= set(editable):
        raise ApiError(422, "INVALID_GRADES", "评分包含重复或不可编辑的题目。")
    changed = False
    marked = now()
    for key, item in submitted.items():
        question, grade = editable[key]
        if item.scoreUnits is not None and item.scoreUnits > question.max_units:
            raise ApiError(
                422,
                "SCORE_OUT_OF_RANGE",
                "评分超出题目满分。",
                {
                    "issues": [
                        {"path": f"grades.{key}.scoreUnits", "message": "分数应在 0 和本题满分之间。"},
                    ]
                },
            )
        if grade.units == item.scoreUnits and grade.feedback == item.feedback:
            continue
        changed = True
        db.session.add(
            GradingLog(
                answer_id=grade.answer_id,
                actor_id=current_user.id,
                before={"scoreUnits": grade.units, "feedback": grade.feedback},
                after={"scoreUnits": item.scoreUnits, "feedback": item.feedback},
                created_at=marked,
            )
        )
        grade.units = item.scoreUnits
        grade.feedback = item.feedback
        grade.grader_id = current_user.id
        grade.graded_at = marked if item.scoreUnits is not None else None
        grade.revision += 1
    if changed:
        pending = any(grade.units is None for _, _, grade in rows)
        if not any(question.kind == FULL_PYTHON and grade.grader_id is None for question, _, grade in rows):
            submission.judge_pending = False
        submission.status = "PENDING_REVIEW" if pending else "GRADED"
        submission.total_units = None if pending else sum(grade.units for _, _, grade in rows)
        submission.revision += 1
    return {"message": "评分已保存。", "status": receipt_status(submission), "revision": submission.revision}


@bp.post("/teacher/submissions/<submission_id>/rejudge")
@write
@role_required("teacher")
def rejudge(submission_id):
    submission, _, rows = review_record(submission_id)
    if submission.judge_pending:
        return {"message": "答卷正在判分。", "status": "PENDING_JUDGE"}, 202
    candidates = [grade for question, _, grade in rows if question.kind == FULL_PYTHON and grade.grader_id is None]
    if not candidates:
        raise ApiError(422, "NO_JUDGE_ANSWERS", "没有可自动重判的题目。")
    for grade in candidates:
        prior = (grade.detail or {}).get("autoScoreUnits") or 0
        submission.objective_units -= prior
        grade.units = None
        grade.detail = None
        grade.revision += 1
    submission.status = "PENDING_REVIEW"
    submission.total_units = None
    submission.revision += 1
    queue_judge(submission)
    audit("rejudge", "submission", submission.id)
    return {"message": "已加入判分队列。", "status": "PENDING_JUDGE"}, 202


def csv_cell(value):
    string = str(value)
    return (
        "'" + string
        if string.lstrip().startswith(("=", "+", "-", "@")) or string.startswith(("\t", "\r", "\n"))
        else string
    )


@bp.get(PREFIX + "/<assignment_id>/export")
@role_required("teacher")
def export(assignment_id):
    assignment = owned_assignment(assignment_id)
    class_id = selected_class(request.args.get("class"))
    from ..common import time_range

    start, end = time_range()
    submission_match = [Submission.student_id == User.id, Submission.assignment_id == assignment_id]
    if start:
        submission_match.append(Submission.submitted_at >= start)
    if end:
        submission_match.append(Submission.submitted_at <= end)
    rows = db.session.execute(
        select(User.username, User.display_name, Submission)
        .outerjoin(
            Submission,
            and_(*submission_match),
        )
        .where(User.id.in_(frozen_roster(assignment.id, class_id)))
        .order_by(User.username_key)
    )
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["账号", "昵称", "状态", "提交时间", "客观题分数", "最终成绩"])
    for username, name, submission in rows:
        writer.writerow(
            [
                csv_cell(username),
                csv_cell(name),
                receipt_status(submission) if submission else "未提交",
                iso(submission.submitted_at) if submission else "",
                submission.objective_units / 100 if submission else "",
                submission.total_units / 100 if submission and submission.total_units is not None else "",
            ]
        )
    return Response(
        "\ufeff" + stream.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="banira-{assignment.id}.csv"'},
    )
