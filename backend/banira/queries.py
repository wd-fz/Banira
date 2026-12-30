from sqlalchemy import case, func, select

from .common import iso, now
from .hwf import SUBJECTIVE
from .models import (
    Answer,
    Assignment,
    AssignmentStudentClass,
    AssignmentTarget,
    ClassRoom,
    Draft,
    Question,
    Submission,
)


def attempted_answer():
    parts = func.json_each(Answer.value).table_valued("value")
    return select(parts.c.value).where(func.trim(parts.c.value, " \t\r\n　") != "").exists()


def version_stats():
    return (
        select(
            Question.version_id,
            func.count().label("question_count"),
            func.sum(Question.max_units).label("max_units"),
            func.sum(case((Question.kind.not_in(SUBJECTIVE), Question.max_units), else_=0)).label(
                "objective_max"
            ),
        )
        .group_by(Question.version_id)
        .subquery()
    )


def joined(column, separator):
    return func.group_concat(column, separator)


def class_in_history():
    """Only retain deleted classrooms as filters when they have visible frozen recipients."""
    historical = (
        select(AssignmentStudentClass.class_id)
        .join(Assignment, Assignment.id == AssignmentStudentClass.assignment_id)
        .where(AssignmentStudentClass.class_id == ClassRoom.id,
               Assignment.owner_id == ClassRoom.owner_id, Assignment.visible())
        .correlate(ClassRoom)
    )
    return ClassRoom.deleted_at.is_(None) | historical.exists()


def class_label(owner):
    """Disambiguate same-name classes across grades without renaming classes or past targets."""
    repeated = (
        select(ClassRoom.name)
        .where(ClassRoom.owner_id == owner)
        .group_by(ClassRoom.name)
        .having(func.count(func.distinct(func.coalesce(ClassRoom.grade, ""))) > 1)
        .correlate(None)
    )
    name = case(
        ((ClassRoom.grade != "") & ClassRoom.name.in_(repeated), ClassRoom.grade + " · " + ClassRoom.name),
        else_=ClassRoom.name,
    )
    return case((ClassRoom.deleted_at.is_not(None), name + "（已删除）"), else_=name).label("name")


def assignment_labels(student_id=None):
    query = select(
        AssignmentTarget.assignment_id,
        joined(AssignmentTarget.name, "、").label("label"),
    )
    if student_id is not None:
        # Use the frozen roster even when a student later moves to another class.
        query = query.join(
            AssignmentStudentClass,
            (AssignmentStudentClass.assignment_id == AssignmentTarget.assignment_id)
            & (AssignmentStudentClass.class_id == AssignmentTarget.class_id),
        ).where(AssignmentStudentClass.student_id == student_id)
    return query.group_by(AssignmentTarget.assignment_id).subquery()


def attempt_status():
    return case(
        (Submission.id.is_not(None), submission_status()),
        (Assignment.stopped_at.is_not(None) | (Assignment.deadline_at <= now()), "EXPIRED"),
        (Draft.revision.is_not(None), "IN_PROGRESS"),
        else_="NOT_STARTED",
    )


def submission_status():
    return case((Submission.judge_pending.is_(True), "PENDING_JUDGE"), else_=Submission.status)


def receipt_status(submission):
    return "PENDING_JUDGE" if submission.judge_pending else submission.status


def public_assignment(assignment, version, label, question_count, max_units, state, answered_count=None):
    return {
        "id": assignment.id,
        "versionId": version.id,
        "title": assignment.title,
        "description": version.description,
        "descriptionFormat": version.description_format or "plain",
        "classLabel": label,
        "renderer": version.renderer,
        "status": state,
        "deadlineAt": iso(assignment.deadline_at),
        "publishedAt": iso(assignment.published_at),
        "stoppedAt": iso(assignment.stopped_at),
        "solutionPolicy": assignment.solution_policy,
        "allowRetry": assignment.allow_retry,
        "questionCount": question_count or 0,
        "answeredCount": answered_count,
        "maxScoreUnits": max_units or 0,
    }


def filter_status(statement, expression, status):
    if status == "todo":
        return statement.where(expression.in_(("NOT_STARTED", "IN_PROGRESS")))
    if status:
        return statement.where(expression == status)
    return statement
