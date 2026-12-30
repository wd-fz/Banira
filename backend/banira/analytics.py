from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlencode

from flask import Blueprint, request
from sqlalchemy import case, exists, func, select

from .api.teacher import (
    assignment_options,
    class_options,
    frozen_roster,
    owned_assignment,
    selected_class,
    snapshot_filter,
)
from .common import ApiError, iso, not_found, now, role_required, time_range
from .discussion import discussion_rows
from .hwf import SUBJECTIVE
from .learning_warnings import learning_warnings
from .models import (
    Answer,
    Assignment,
    AssignmentStudent,
    AssignmentStudentClass,
    ClassMember,
    ClassRoom,
    Grade,
    Question,
    Submission,
    User,
    db,
)
from .ops_permit import owner_id as teaching_owner_id
from .queries import attempted_answer, class_in_history, class_label, submission_status, version_stats

bp = Blueprint("analytics", __name__)


def rounded(value):
    return float(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) if value is not None else None


def pct(numerator, denominator):
    return rounded(Decimal(str(numerator)) * 100 / Decimal(str(denominator))) if denominator else None


def percent(value):
    return f"{value:g}%" if value is not None else None


def points(units):
    return f"{units / 100:.2f}".rstrip("0").rstrip(".") + " 分" if units is not None else None


def options():
    current = exists().where(
        ClassMember.student_id == User.id,
        ClassRoom.id == ClassMember.class_id,
        ClassRoom.owner_id == teaching_owner_id(),
        ClassRoom.deleted_at.is_(None),
    )
    historic = exists().where(
        AssignmentStudent.student_id == User.id,
        Assignment.id == AssignmentStudent.assignment_id,
        Assignment.owner_id == teaching_owner_id(), Assignment.visible(),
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


def overview():
    """Every class with its students, and every assignment, each with its numbers: one click to the detail."""
    teacher = teaching_owner_id()
    stats = version_stats()
    mine = (Assignment.owner_id == teacher) & Assignment.visible()
    graded = Submission.total_units.is_not(None)
    share = case((graded & (stats.c.max_units > 0), Submission.total_units * 100.0 / stats.c.max_units))
    pending = func.coalesce(func.sum(case((submission_status() == "PENDING_REVIEW", 1), else_=0)), 0)
    # A pupil can join another class after publication. Only frozen pairs
    # attribute submissions to a class, even if the current roster overlaps.
    snapshot = AssignmentStudentClass
    done = (
        select(
            snapshot.class_id,
            Submission.student_id.label("student_id"),
            func.count().label("submitted"),
            func.sum(share).label("earned"),
            func.count(share).label("marked"),
            pending.label("pending"),
        )
        .select_from(Submission)
        .join(snapshot, (snapshot.assignment_id == Submission.assignment_id) & (snapshot.student_id == Submission.student_id))
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .join(stats, stats.c.version_id == Assignment.version_id)
        .where(mine)
        .group_by(snapshot.class_id, Submission.student_id)
        .subquery()
    )
    given = (
        select(snapshot.class_id, snapshot.student_id, func.count().label("assigned"))
        .join(Assignment, Assignment.id == snapshot.assignment_id)
        .where(mine)
        .group_by(snapshot.class_id, snapshot.student_id)
        .subquery()
    )
    members = db.session.execute(
        select(
            ClassRoom.id,
            class_label(teacher),
            User.id,
            User.display_name,
            func.coalesce(given.c.assigned, 0),
            func.coalesce(done.c.submitted, 0),
            done.c.earned,
            done.c.marked,
            func.coalesce(done.c.pending, 0),
        )
        .select_from(ClassRoom)
        .outerjoin(ClassMember, ClassMember.class_id == ClassRoom.id)
        .outerjoin(User, (User.id == ClassMember.student_id) & (User.role == "student"))
        .outerjoin(given, (given.c.class_id == ClassRoom.id) & (given.c.student_id == User.id))
        .outerjoin(done, (done.c.class_id == ClassRoom.id) & (done.c.student_id == User.id))
        .where(ClassRoom.owner_id == teacher, ClassRoom.available())
        .order_by(ClassRoom.name, ClassRoom.id, User.username_key)
    )
    classes = {}
    totals = {}
    for class_id, name, student_id, student_name, assigned, submitted, earned, marked, waiting in members:
        group = classes.setdefault(class_id, {"id": class_id, "name": name, "students": []})
        if student_id:
            if marked:
                total, count = totals.get(class_id, (0, 0))
                totals[class_id] = total + earned, count + marked
            group["students"].append({
                "id": student_id,
                "name": student_name,
                "assigned": assigned,
                "submitted": submitted,
                "pending": waiting,
                "average": rounded(earned / marked) if marked else None,
            })
    for class_id, group in classes.items():
        total, count = totals.get(class_id, (0, 0))
        group["average"] = rounded(total / count) if count else None

    audience = (
        select(AssignmentStudent.assignment_id.label("assignment_id"), func.count().label("audience"))
        .group_by(AssignmentStudent.assignment_id)
        .subquery()
    )
    handed = (
        select(
            Submission.assignment_id.label("assignment_id"),
            func.count().label("submitted"),
            func.avg(share).label("average"),
            pending.label("pending"),
        )
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .join(stats, stats.c.version_id == Assignment.version_id)
        .where(mine)
        .group_by(Submission.assignment_id)
        .subquery()
    )
    assignments = db.session.execute(
        select(
            Assignment.id,
            Assignment.title,
            Assignment.deadline_at,
            func.coalesce(audience.c.audience, 0),
            func.coalesce(handed.c.submitted, 0),
            handed.c.average,
            func.coalesce(handed.c.pending, 0),
        )
        .outerjoin(audience, audience.c.assignment_id == Assignment.id)
        .outerjoin(handed, handed.c.assignment_id == Assignment.id)
        .where(mine)
        .order_by(Assignment.published_at.desc(), Assignment.id)
        .limit(60)
    )
    return {
        "classes": list(classes.values()),
        "assignments": [
            {
                "id": key,
                "title": title,
                "deadlineAt": iso(deadline),
                "audience": count,
                "submitted": submitted,
                "average": rounded(average),
                "pending": waiting,
            }
            for key, title, deadline, count, submitted, average, waiting in assignments
        ],
    }


def facts(teacher_id=None, *, class_id=None, start=None, end=None, max_rows=None):
    """Everything the analytics dashboard needs, as compact rows the browser aggregates.

    One request feeds every view (overview, knowledge points, assignments, students) and the
    exported report, so switching between them needs no round trip. Rows refer to one another
    by index into the lists above them: a recipient is [assignment, student, class], a
    submission [assignment, student, submittedAt, status, totalUnits], an answer
    [submission, question, units] where units is null until graded.
    """
    teacher = teaching_owner_id() if teacher_id is None else teacher_id
    conditions = [Assignment.owner_id == teacher, Assignment.visible()]
    if start:
        conditions.append(Assignment.published_at >= start)
    if end:
        conditions.append(Assignment.published_at <= end)
    if class_id:
        conditions.append(exists().correlate(Assignment).where(
            AssignmentStudentClass.assignment_id == Assignment.id, AssignmentStudentClass.class_id == class_id,
        ))

    def rows(query):
        page = db.session.execute(query.limit(max_rows + 1) if max_rows else query).all()
        if max_rows and len(page) > max_rows:
            raise ApiError(413, "EXPORT_LIMIT", "当前范围的导出数据过多，请缩小筛选范围。")
        return page

    assignments = rows(
        select(Assignment.id, Assignment.title, Assignment.version_id, Assignment.published_at,
               Assignment.deadline_at, Assignment.stopped_at)
        .where(*conditions).order_by(Assignment.published_at, Assignment.id)
    )
    assignment_index = {row.id: index for index, row in enumerate(assignments)}
    version_ids = {row.version_id for row in assignments}
    questions, question_index, by_version = [], {}, {}
    for (question,) in rows(
        select(Question).where(Question.version_id.in_(version_ids)).order_by(Question.version_id, Question.position)
    ):
        question_index[question.id] = len(questions)
        by_version.setdefault(question.version_id, []).append(len(questions))
        content = " ".join(str(question.public.get("content", "")).split())
        questions.append({
            "key": question.key,
            "type": question.kind,
            "maxUnits": question.max_units,
            "knowledge": question.knowledge or [],
            "content": content[:120] + ("…" if len(content) > 120 else ""),
        })

    classes_query = (
        select(ClassRoom.id, class_label(teacher), ClassRoom.archived_at, ClassRoom.deleted_at)
        .where(ClassRoom.owner_id == teacher, class_in_history()).order_by(ClassRoom.name, ClassRoom.id)
    )
    classes = rows(classes_query.where(ClassRoom.id == class_id) if class_id else classes_query)
    class_index = {row.id: index for index, row in enumerate(classes)}
    recipient_query = (
        select(AssignmentStudentClass.assignment_id, AssignmentStudentClass.student_id, AssignmentStudentClass.class_id)
        .join(Assignment, Assignment.id == AssignmentStudentClass.assignment_id)
        .where(*conditions)
    )
    recipients = rows(recipient_query.where(AssignmentStudentClass.class_id == class_id) if class_id else recipient_query)
    members = rows(
        select(ClassMember.class_id, ClassMember.student_id)
        .where(ClassMember.class_id.in_([room.id for room in classes if not room.deleted_at]))
    )
    if class_id:
        conditions.append(exists().correlate(Submission).where(
            AssignmentStudentClass.class_id == class_id, AssignmentStudentClass.assignment_id == Submission.assignment_id,
            AssignmentStudentClass.student_id == Submission.student_id,
        ))
    submissions = rows(
        select(Submission.id, Submission.assignment_id, Submission.student_id, Submission.submitted_at,
               submission_status().label("status"), Submission.total_units)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(*conditions)
        .order_by(Submission.submitted_at, Submission.id)
    )
    student_ids = {row.student_id for row in recipients} | {row.student_id for row in members}
    students = rows(
        select(User.id, User.display_name, User.username, User.active)
        .where(User.id.in_(student_ids))
        .order_by(User.username_key)
    )
    student_index = {row.id: index for index, row in enumerate(students)}
    submissions = [row for row in submissions if row.student_id in student_index]
    submission_index = {row.id: index for index, row in enumerate(submissions)}
    # Use SQLite's JSON projection rather than including answer text in the dashboard.
    attempted = attempted_answer()
    answers = rows(
        select(Answer.submission_id, Answer.question_id, Grade.units, attempted.label("attempted"))
        .join(Grade, Grade.answer_id == Answer.id)
        .join(Submission, Submission.id == Answer.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(*conditions)
    )
    answers = [row for row in answers if row.submission_id in submission_index and row.question_id in question_index]
    return {
        "generatedAt": iso(now()),
        "classes": [
            {"id": row.id, "name": row.name, "archived": bool(row.archived_at and not row.deleted_at),
             "deleted": bool(row.deleted_at)} for row in classes
        ],
        "students": [
            {"id": row.id, "name": row.display_name, "username": row.username, "active": row.active}
            for row in students
        ],
        "questions": questions,
        "assignments": [
            {
                "id": row.id,
                "title": row.title,
                "publishedAt": iso(row.published_at),
                "deadlineAt": iso(row.deadline_at),
                "questions": by_version.get(row.version_id, []), "stoppedAt": iso(row.stopped_at),
            }
            for row in assignments
        ],
        "recipients": [
            [assignment_index[row.assignment_id], student_index[row.student_id], class_index[row.class_id]]
            for row in recipients
            if row.class_id in class_index
        ],
        "members": [[class_index[row.class_id], student_index[row.student_id]] for row in members],
        "submissions": [
            [assignment_index[row.assignment_id], student_index[row.student_id], iso(row.submitted_at), row.status, row.total_units]
            for row in submissions
        ],
        "answers": [
            [submission_index[row.submission_id], question_index[row.question_id], row.units]
            for row in answers
        ],
        "unanswered": [index for index, row in enumerate(answers) if not row.attempted],
    }


@bp.get("/teacher/analytics")
@role_required("teacher")
def filters():
    return {
        **options(), "metrics": [], "overview": overview(), "facts": facts(),
        # Each assignment's grade CSV; the page fills in the id and its class filter.
        "exportPath": "/api/v1/teacher/assignments/{id}/export",
    }


@bp.get("/teacher/analytics/warnings")
@role_required("teacher")
def warnings():
    return learning_warnings(
        teaching_owner_id(), request.args.get("class"), request.args.get("kind", ""), *time_range()
    )


@bp.get("/teacher/analytics/assignments/<assignment_id>/discussion")
@role_required("teacher")
def discussion(assignment_id):
    assignment = owned_assignment(assignment_id)
    if assignment.withdrawn_at:
        not_found()
    class_id = selected_class(request.args.get("class"))
    start, end = time_range()
    basis = request.args.get("basis", "published")
    if basis not in {"published", "submitted"}:
        raise ApiError(422, "INVALID_BASIS", "请选择发布日期或提交日期。")
    roster = frozen_roster(assignment.id, class_id)
    if not db.session.scalar(roster.limit(1)):
        not_found()
    included = [Submission.assignment_id == assignment.id, Submission.student_id.in_(roster)]
    if basis == "submitted":
        if start:
            included.append(Submission.submitted_at >= start)
        if end:
            included.append(Submission.submitted_at <= end)
    elif (start and assignment.published_at < start) or (end and assignment.published_at > end):
        return {"questions": []}
    return {"questions": discussion_rows(assignment, included)}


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
            func.coalesce(func.sum(case((submission_status() == "PENDING_REVIEW", 1), else_=0)), 0),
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
            AssignmentStudent.student_id == student_id, Assignment.visible(),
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
    disclosed = select(Assignment.id).where(
        (Assignment.solution_policy != "deadline") | (Assignment.deadline_at <= now())
    )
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
        .where(*criteria, Question.kind.not_in(SUBJECTIVE),
               True if teacher_id else Submission.assignment_id.in_(disclosed))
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
        student_id, teaching_owner_id(), selected_class(request.args.get("class")), start, end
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
