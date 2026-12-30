"""Grade comparisons use current pupils, with tasks attributed by the publication roster."""

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import case, exists, func, select

from .api.classes import class_title
from .common import ApiError, not_found, pagination
from .models import Answer, Assignment, AssignmentStudentClass, ClassMember, ClassRoom, Submission, User, db
from .queries import attempted_answer, submission_status, version_stats


def student_totals(owner, start, end, grade):
    # The same task can have several targets in one grade. Count each recipient once.
    frozen = (
        select(ClassRoom.grade, AssignmentStudentClass.student_id, Assignment.id.label("assignment_id"),
               Assignment.version_id)
        .select_from(AssignmentStudentClass)
        .join(ClassRoom, ClassRoom.id == AssignmentStudentClass.class_id)
        .join(Assignment, Assignment.id == AssignmentStudentClass.assignment_id)
        .where(Assignment.owner_id == owner, ClassRoom.owner_id == owner, Assignment.visible(), ClassRoom.grade.is_not(None))
        .distinct()
    )
    if grade:
        frozen = frozen.where(ClassRoom.grade == grade)
    if start:
        frozen = frozen.where(Assignment.published_at >= start)
    if end:
        frozen = frozen.where(Assignment.published_at <= end)
    tasks = frozen.subquery()
    stats = version_stats()
    attempted = exists().where(Answer.submission_id == Submission.id, attempted_answer())
    score = case((
        (submission_status() == "GRADED") & (stats.c.max_units > 0) & attempted,
        Submission.total_units * 100.0 / stats.c.max_units,
    ))
    return (
        select(tasks.c.grade, tasks.c.student_id, func.count().label("assigned"),
               func.count(Submission.id).label("submitted"), func.count(score).label("graded"),
               func.avg(score).label("average"))
        .select_from(tasks)
        .outerjoin(stats, stats.c.version_id == tasks.c.version_id)
        .outerjoin(Submission, (Submission.assignment_id == tasks.c.assignment_id)
                   & (Submission.student_id == tasks.c.student_id))
        .group_by(tasks.c.grade, tasks.c.student_id)
        .subquery()
    )


def rank(pupils, field, divisor):
    """Ascending competition ranks. Never single out a tied cohort or a perfect result."""
    values = sorted(p[field] for p in pupils if p[field] is not None)
    ranks = {}
    for position, value in enumerate(values, 1):
        ranks.setdefault(value, position)
    limit = (len(values) + divisor - 1) // divisor
    for pupil in pupils:
        value = pupil[field]
        position = ranks.get(value)
        pupil[field + "Rank"] = position
        pupil["low" + field.title()] = bool(position and len(ranks) > 1 and value < 100 and position <= limit)
        if value is not None:
            pupil[field] = float(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    return len(values)


def learning_warnings(owner, class_id, kind, start, end):
    if kind not in ("", "average", "completion", "both"):
        raise ApiError(422, "INVALID_WARNING", "请选择有效的预警类型。")
    rooms = {room.id: room for room in db.session.scalars(
        select(ClassRoom).where(ClassRoom.owner_id == owner, ClassRoom.available())
        .order_by(ClassRoom.grade, ClassRoom.name, ClassRoom.id)
    )}
    if class_id and class_id not in rooms:
        not_found()
    selected = rooms.get(class_id)
    grade = selected.grade if selected else None
    grades = {room.grade: {} for room in rooms.values() if room.grade and (not selected or room.grade == grade)}
    if grades:
        totals = student_totals(owner, start, end, grade)
        roster = (
            select(ClassRoom.grade, ClassRoom.id.label("class_id"), User.id, User.display_name, User.username,
                   totals.c.assigned, totals.c.submitted, totals.c.graded, totals.c.average)
            .select_from(ClassRoom)
            .join(ClassMember, ClassMember.class_id == ClassRoom.id)
            .join(User, User.id == ClassMember.student_id)
            .outerjoin(totals, (totals.c.grade == ClassRoom.grade) & (totals.c.student_id == User.id))
            .where(ClassRoom.owner_id == owner, ClassRoom.available(), ClassRoom.grade.in_(grades),
                   User.active.is_(True), User.role == "student")
            .order_by(User.username_key, ClassRoom.name, ClassRoom.id)
        )
        for row in db.session.execute(roster):
            pupil = grades[row.grade].setdefault(row.id, {
                "id": row.id, "displayName": row.display_name, "username": row.username,
                "grade": row.grade, "classIds": [], "assigned": row.assigned or 0,
                "submitted": row.submitted or 0, "graded": row.graded or 0,
                # Remove floating point noise before comparing equivalent task averages.
                "average": round(row.average, 10) if row.average is not None else None,
                "completion": 100 * row.submitted / row.assigned if row.assigned else None,
            })
            pupil["classIds"].append(row.class_id)

    cohorts, warnings = [], []
    counts = {"average": 0, "completion": 0, "both": 0, "total": 0}
    for name, members in grades.items():
        pupils = members.values()
        cohorts.append({
            "grade": name, "students": len(members),
            "averageCount": rank(pupils, "average", 10), "completionCount": rank(pupils, "completion", 5),
        })
        # Filtering the roster before rank() would silently turn this into a class comparison.
        for pupil in pupils:
            if class_id and class_id not in pupil["classIds"]:
                continue
            average, completion = pupil["lowAverage"], pupil["lowCompletion"]
            if not (average or completion):
                continue
            flags = {"average": average, "completion": completion, "both": average and completion}
            counts["total"] += 1
            for key, flag in flags.items():
                counts[key] += int(flag)
            if not kind or flags[kind]:
                warnings.append(pupil)

    warnings.sort(key=lambda p: (p["grade"], not (p["lowAverage"] and p["lowCompletion"]),
                                 p["completion"], p["average"] if p["average"] is not None else 101, p["username"]))
    page, size = pagination()
    return {
        "classes": [{"id": room.id, "text": class_title(room), "grade": room.grade} for room in rooms.values()],
        "cohorts": cohorts, "counts": counts,
        "rows": {"items": warnings[(page - 1) * size:page * size], "total": len(warnings),
                 "page": page, "pageSize": size},
    }
