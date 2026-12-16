from sqlalchemy import case, func, select

from .common import iso, now
from .hwf import SUBJECTIVE
from .models import Assignment, AssignmentTarget, ClassRoom, Draft, Question, Submission, db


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
    """Joins a group's strings: SQLite calls it group_concat, PostgreSQL string_agg."""
    if db.engine.dialect.name == "postgresql":
        return func.string_agg(column, separator)
    return func.group_concat(column, separator)


def class_label(owner):
    """Disambiguate same-name classes across grades without renaming classes or past targets."""
    repeated = (
        select(ClassRoom.name)
        .where(ClassRoom.owner_id == owner)
        .group_by(ClassRoom.name)
        .having(func.count(func.distinct(func.coalesce(ClassRoom.grade, ""))) > 1)
        .correlate(None)
    )
    return case(
        ((ClassRoom.grade != "") & ClassRoom.name.in_(repeated), ClassRoom.grade + " · " + ClassRoom.name),
        else_=ClassRoom.name,
    ).label("name")


def assignment_labels():
    return (
        select(
            AssignmentTarget.assignment_id,
            joined(AssignmentTarget.name, "、").label("label"),
        )
        .group_by(AssignmentTarget.assignment_id)
        .subquery()
    )


def attempt_status():
    return case(
        (Submission.id.is_not(None), submission_status()),
        (Assignment.deadline_at <= now(), "EXPIRED"),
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
