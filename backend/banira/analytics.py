from urllib.parse import urlencode

from flask import Blueprint, request
from flask_login import current_user
from sqlalchemy import case, exists, func, select

from .api.teacher import (
    assignment_options,
    class_options,
    frozen_roster,
    owned_assignment,
    selected_class,
    snapshot_filter,
)
from .common import iso, not_found, role_required, time_range
from .hwf import SUBJECTIVE
from .models import (
    Answer,
    Assignment,
    AssignmentStudent,
    ClassMember,
    ClassRoom,
    Grade,
    Question,
    Submission,
    User,
    db,
)
from .queries import version_stats

bp = Blueprint("analytics", __name__)


def pct(numerator, denominator):
    return round(numerator * 100 / denominator, 1) if denominator else None


def percent(value):
    return f"{value:g}%" if value is not None else None


def points(units):
    return f"{units / 100:.2f}".rstrip("0").rstrip(".") + " 分" if units is not None else None


def options():
    current = exists().where(
        ClassMember.student_id == User.id,
        ClassRoom.id == ClassMember.class_id,
        ClassRoom.owner_id == current_user.id,
    )
    historic = exists().where(
        AssignmentStudent.student_id == User.id,
        Assignment.id == AssignmentStudent.assignment_id,
        Assignment.owner_id == current_user.id,
    )
    students = db.session.execute(
        select(User.id, User.display_name)
        .where((current | historic), User.role == "student")
        .order_by(User.username_key)
    )
    return {
        "assignments": assignment_options(),
        "classes": class_options(),
        "students": [{"id": key, "text": name} for key, name in students],
    }


@bp.get("/teacher/analytics")
@role_required("teacher")
def filters():
    return {**options(), "metrics": []}


@bp.get("/teacher/analytics/assignments/<assignment_id>")
@role_required("teacher")
def by_assignment(assignment_id):
    assignment = owned_assignment(assignment_id)
    class_id = selected_class(request.args.get("class"))
    start, end = time_range()
    roster = frozen_roster(assignment.id, class_id)
    audience = db.session.scalar(select(func.count()).select_from(roster.subquery()))
    included = [Submission.assignment_id == assignment.id, Submission.student_id.in_(roster)]
    if start:
        included.append(Submission.submitted_at >= start)
    if end:
        included.append(Submission.submitted_at <= end)
    avg, submitted, graded, pending = db.session.execute(
        select(
            func.avg(Submission.total_units),
            func.count(),
            func.count(Submission.total_units),
            func.coalesce(func.sum(case((Submission.status == "PENDING_REVIEW", 1), else_=0)), 0),
        ).where(*included)
    ).one()

    entry = (
        select(Answer.question_id, Grade.units)
        .join(Grade, Grade.answer_id == Answer.id)
        .join(
            Submission,
            Submission.id == Answer.submission_id,
        )
        .where(*included)
        .subquery()
    )
    rows = db.session.execute(
        select(
            Question,
            func.count(entry.c.units),
            func.avg(entry.c.units),
            func.sum(case((entry.c.units < Question.max_units, 1), else_=0)),
        )
        .outerjoin(entry, entry.c.question_id == Question.id)
        .where(Question.version_id == assignment.version_id)
        .group_by(
            Question.id,
        )
        .order_by(Question.position)
    )

    chart, breakdown = [], []
    for question, marked, mean, incorrect in rows:
        label = f"第 {question.position + 1} 题"
        if question.kind in SUBJECTIVE:
            breakdown.append(
                {
                    "label": label,
                    "value": percent(pct(mean or 0, question.max_units) if marked else None),
                    "description": f"主观题 · 已评分 {marked} 人"
                    + (f" · 平均 {points(mean)}" if marked else ""),
                }
            )
        else:
            error = pct(incorrect, submitted)
            chart.append({"label": label, "value": error})
            breakdown.append(
                {
                    "label": label,
                    "value": percent(error),
                    "description": f"客观题错误率 · {submitted} 份答卷",
                }
            )
    query = urlencode({key: value for key in ("class", "from", "to") if (value := request.args.get(key))})
    return {
        **options(),
        "metrics": [
            {
                "label": "提交率",
                "value": percent(pct(submitted, audience)),
                "description": f"{submitted} / {audience} 人",
            },
            {"label": "平均分", "value": points(avg), "description": f"已完成批改 {graded} 份"},
            {"label": "待批改", "value": str(pending), "description": "当前筛选中的答卷"},
        ],
        "chart": {"title": "客观题错误率", "unit": "%", "points": chart},
        "breakdown": breakdown,
        "exportUrl": f"/api/v1/teacher/assignments/{assignment.id}/export" + (f"?{query}" if query else ""),
    }


def student_view(student_id, teacher_id=None, class_id=None, start=None, end=None):
    assigned = (
        select(AssignmentStudent.assignment_id)
        .join(Assignment, Assignment.id == AssignmentStudent.assignment_id)
        .where(
            AssignmentStudent.student_id == student_id,
        )
    )
    if teacher_id:
        assigned = assigned.where(Assignment.owner_id == teacher_id)
    if class_id:
        assigned = assigned.where(snapshot_filter(class_id))
    if start:
        assigned = assigned.where(Assignment.published_at >= start)
    if end:
        assigned = assigned.where(Assignment.published_at <= end)
    allocated = db.session.scalar(select(func.count()).select_from(assigned.subquery()))
    criteria = (Submission.student_id == student_id, Submission.assignment_id.in_(assigned))
    stats = version_stats()
    rows = db.session.execute(
        select(
            Assignment.title,
            Submission.submitted_at,
            Submission.total_units,
            stats.c.max_units,
        )
        .select_from(Submission)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .join(
            stats,
            stats.c.version_id == Assignment.version_id,
        )
        .where(*criteria)
        .order_by(Submission.submitted_at, Submission.id)
    ).all()
    correct, total = db.session.execute(
        select(
            func.coalesce(func.sum(case((Grade.units == Question.max_units, 1), else_=0)), 0),
            func.count(),
        )
        .select_from(Answer)
        .join(Grade, Grade.answer_id == Answer.id)
        .join(
            Question,
            Question.id == Answer.question_id,
        )
        .join(Submission, Submission.id == Answer.submission_id)
        .where(*criteria, Question.kind.not_in(SUBJECTIVE))
    ).one()
    metrics = [
        {
            "label": "作业完成率",
            "value": percent(pct(len(rows), allocated)),
            "description": f"提交 {len(rows)} / 分配 {allocated} 份",
        },
        {
            "label": "客观题正确率",
            "value": percent(pct(correct, total)),
            "description": f"满分 {correct} / 已提交 {total} 题",
        },
    ]
    return metrics, rows


@bp.get("/teacher/analytics/students/<student_id>")
@role_required("teacher")
def by_student(student_id):
    choices = options()
    if not any(student["id"] == student_id for student in choices["students"]):
        not_found()
    start, end = time_range()
    metrics, rows = student_view(
        student_id, current_user.id, selected_class(request.args.get("class")), start, end
    )
    chart = [
        {
            "label": f"{title} · {iso(submitted)[:10]} · {index + 1}",
            "value": pct(score, maximum) if score is not None else None,
        }
        for index, (title, submitted, score, maximum) in enumerate(rows)
    ]
    return {
        **choices,
        "metrics": metrics,
        "chart": {"title": "历次成绩（百分制）", "unit": "%", "points": chart},
    }
