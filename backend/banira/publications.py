"""Shared roster and version freezing for immediate and scheduled publication."""

from sqlalchemy import select

from .common import ApiError, audit, not_found
from .models import (
    Assignment,
    AssignmentStudent,
    AssignmentStudentClass,
    AssignmentTarget,
    ClassMember,
    ClassRoom,
    Homework,
    User,
    Version,
    db,
    identifier,
)
from .queries import class_label


def publication_material(owner, version_id, class_ids):
    version = db.session.scalar(
        select(Version)
        .join(Homework, Homework.id == Version.homework_id)
        .where(
            Version.id == version_id,
            Homework.owner_id == owner,
            Homework.archived_at.is_(None),
        )
    )
    if not version:
        not_found()
    classes, roster = active_class_roster(owner, class_ids)
    return version, classes, roster


def active_class_roster(owner, class_ids):
    ids = set(class_ids)
    classes = list(
        db.session.execute(
            select(ClassRoom.id, class_label(owner))
            .where(
                ClassRoom.id.in_(ids),
                ClassRoom.owner_id == owner,
                ClassRoom.archived_at.is_(None),
            )
            .order_by(ClassRoom.id)
        )
    )
    if len(classes) != len(ids):
        not_found()
    roster = db.session.execute(
        select(ClassMember.student_id, ClassMember.class_id)
        .join(
            User,
            User.id == ClassMember.student_id,
        )
        .where(ClassMember.class_id.in_(ids), User.active.is_(True), User.role == "student")
    ).all()
    return classes, roster


def freeze_publication(owner_id, version, classes, roster, deadline, published_at, *, title=None, expected_count=None):
    students = {row.student_id for row in roster}
    if not students:
        raise ApiError(422, "NO_RECIPIENTS", "所选班级没有启用的学生。")
    if expected_count is not None and expected_count != len(students):
        raise ApiError(409, "ROSTER_CHANGED", "名单已变化，请重新预览发布人数。")
    assignment = Assignment(
        id=identifier(),
        owner_id=owner_id,
        version_id=version.id,
        title=title or version.title,
        published_at=published_at,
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
    audit("publish", "assignment", assignment.id, actor=owner_id)
    return assignment, len(students)
