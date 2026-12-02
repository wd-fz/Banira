from sqlalchemy import case, func, select

from .common import iso, now
from .hwf import SUBJECTIVE
from .models import Assignment, AssignmentTarget, Draft, Question, Submission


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


def assignment_labels():
    return (
        select(
            AssignmentTarget.assignment_id,
            func.group_concat(AssignmentTarget.name, "、").label("label"),
        )
        .group_by(AssignmentTarget.assignment_id)
        .subquery()
    )


def attempt_status():
    return case(
        (Submission.id.is_not(None), Submission.status),
        (Assignment.deadline_at <= now(), "EXPIRED"),
        (Draft.revision.is_not(None), "IN_PROGRESS"),
        else_="NOT_STARTED",
    )


def public_assignment(assignment, version, label, question_count, max_units, state, answered_count=None):
    return {
        "id": assignment.id,
        "title": assignment.title,
        "description": version.description,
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
