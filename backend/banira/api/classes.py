import csv
import io
from typing import Annotated

from flask import Blueprint, current_app, request
from pydantic import StringConstraints, ValidationError
from sqlalchemy import func, select

from ..auth import (
    STUDENT_INITIAL_PASSWORD,
    hash_password,
    normalize_username,
    require_teaching_writer,
    revoke_sessions,
)
from ..common import (
    ApiError,
    Input,
    audit,
    begin_write,
    iso,
    not_found,
    now,
    page_of,
    payload,
    role_required,
    write,
)
from ..models import ClassMember, ClassRoom, StudentSuspension, User, db, identifier
from ..ops_permit import owner_id as teaching_owner_id

bp = Blueprint("classes", __name__)
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
GradeText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]


class ClassInput(Input):
    name: Name
    grade: GradeText = ""


class ClassUpdate(Input):
    name: Name | None = None
    grade: GradeText | None = None
    archive: bool = False


class StudentInput(Input):
    username: Name
    displayName: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


def class_owned(class_id, *, available=False):
    classroom = db.session.get(ClassRoom, class_id)
    if not classroom or classroom.owner_id != teaching_owner_id() or (available and classroom.archived_at):
        not_found()
    return classroom


def student_owned(student_id):
    student = db.session.get(User, student_id)
    if not student or student.role != "student" or student.created_by != teaching_owner_id():
        not_found()
    return student


def serialize_class(classroom, member_count=None):
    if member_count is None:
        member_count = db.session.scalar(
            select(func.count()).select_from(ClassMember).where(ClassMember.class_id == classroom.id)
        )
    return {
        "id": classroom.id,
        "name": classroom.name,
        "grade": classroom.grade,
        "memberCount": member_count,
        "archivedAt": iso(classroom.archived_at),
    }


def serialize_student(row):
    student, suspended_by = row
    return {
        "id": student.id,
        "username": student.username,
        "displayName": student.display_name,
        "active": student.active,
        "managed": student.created_by == teaching_owner_id(),
        "canReactivate": not student.active and suspended_by == student.created_by == teaching_owner_id(),
    }


@bp.get("/teacher/classes")
@role_required("teacher")
def classes():
    counts = (
        select(ClassMember.class_id, func.count().label("size")).group_by(ClassMember.class_id).subquery()
    )
    query = select(ClassRoom, func.coalesce(counts.c.size, 0)).outerjoin(
        counts, counts.c.class_id == ClassRoom.id
    )
    return page_of(
        query.where(ClassRoom.owner_id == teaching_owner_id()).order_by(
            ClassRoom.archived_at.is_not(None), ClassRoom.name, ClassRoom.id
        ),
        lambda row: serialize_class(*row),
        scalars=False,
    )


@bp.post("/teacher/classes")
@write
@role_required("teacher")
def add_class():
    body = payload(ClassInput)
    classroom = ClassRoom(
        id=identifier(), owner_id=teaching_owner_id(), name=body.name, grade=body.grade or None
    )
    db.session.add(classroom)
    audit("create_class", "class", classroom.id)
    return serialize_class(classroom, 0), 201


@bp.get("/teacher/classes/<class_id>")
@role_required("teacher")
def get_class(class_id):
    classroom = class_owned(class_id)
    return {"classInfo": serialize_class(classroom), "students": roster(class_id)}


def roster(class_id):
    query = (
        select(User, StudentSuspension.teacher_id)
        .join(ClassMember, ClassMember.student_id == User.id)
        .outerjoin(StudentSuspension, StudentSuspension.student_id == User.id)
        .where(ClassMember.class_id == class_id)
    )
    return page_of(query.order_by(User.username_key), serialize_student, scalars=False)


@bp.get("/teacher/classes/<class_id>/students")
@role_required("teacher")
def students(class_id):
    class_owned(class_id)
    return roster(class_id)


@bp.patch("/teacher/classes/<class_id>")
@write
@role_required("teacher")
def change_class(class_id):
    classroom = class_owned(class_id, available=True)
    body = payload(ClassUpdate)
    if body.name is not None:
        classroom.name = body.name
    if body.grade is not None:
        classroom.grade = body.grade or None
    if body.archive:
        classroom.archived_at = now()
    audit("archive_class" if body.archive else "edit_class", "class", class_id)
    return serialize_class(classroom)


@bp.post("/teacher/classes/<class_id>/restore")
@write
@role_required("teacher")
def restore_class(class_id):
    classroom = class_owned(class_id)
    if classroom.archived_at is None:
        raise ApiError(409, "CLASS_ACTIVE", "班级已在使用中。")
    classroom.archived_at = None
    audit("restore_class", "class", classroom.id)
    return {"message": "班级已取消归档，原有名单和作业记录已保留。"}


def check_names(records):
    issues = []
    used = set()
    keys = [normalize_username(record.username) for record in records]
    existing = set(db.session.scalars(select(User.username_key).where(User.username_key.in_(keys))))
    for number, key in enumerate(keys, start=1):
        if (
            not key
            or len(key) > 100
            or any(character.isspace() or not character.isprintable() for character in key)
        ):
            issues.append(
                {"path": f"rows[{number}].username", "message": "账号包含无效字符或超出长度限制。"}
            )
        elif key in used or key in existing:
            issues.append({"path": f"rows[{number}].username", "message": "账号已存在或重复。"})
        used.add(key)
    if issues:
        raise ApiError(422, "INVALID_STUDENTS", "学生名单未通过校验。", {"issues": issues})
    return keys


def add_students(class_id, records, *, before_create=None):
    class_owned(class_id, available=True)
    check_names(records)
    hashes = [hash_password(STUDENT_INITIAL_PASSWORD) for _ in records]
    actor = teaching_owner_id()
    begin_write()
    try:
        require_teaching_writer(actor)
        class_owned(class_id, available=True)
        if before_create:
            before_create()
        keys = check_names(records)
        students = [
            User(
                id=identifier(),
                username=record.username,
                username_key=key,
                password_hash=hashed,
                display_name=record.displayName,
                role="student",
                created_by=actor,
                must_change_password=False,
            )
            for record, key, hashed in zip(records, keys, hashes, strict=True)
        ]
        db.session.add_all(students)
        db.session.flush()
        db.session.add_all(ClassMember(class_id=class_id, student_id=student.id) for student in students)
        audit("add_students", "class", class_id)
        result = {
            "message": f"已创建 {len(students)} 个学生账号。",
            "credentials": [
                {"username": student.username, "temporaryPassword": STUDENT_INITIAL_PASSWORD}
                for student in students
            ],
        }
        db.session.commit()
        return result, 201
    except Exception:
        db.session.rollback()
        raise


@bp.post("/teacher/classes/<class_id>/students")
@role_required("teacher")
def add_student(class_id):
    return add_students(class_id, [payload(StudentInput)])


@bp.post("/teacher/classes/<class_id>/students/batch")
@role_required("teacher")
def batch_students(class_id):
    class_owned(class_id, available=True)
    file = request.files.get("file")
    if not file:
        raise ApiError(422, "MISSING_FILE", "请选择学生名单 CSV。")
    limit = current_app.config["MAX_CSV_BYTES"]
    content = file.stream.read(limit + 1)
    if len(content) > limit:
        raise ApiError(413, "FILE_TOO_LARGE", "CSV 超过大小限制。")

    records, issues = [], []
    try:
        rows = csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
        if rows.fieldnames != ["username", "displayName"]:
            raise ValueError
        for number, row in enumerate(rows, 1):
            if number > current_app.config["MAX_CSV_ROWS"]:
                raise ApiError(413, "TOO_MANY_ROWS", "CSV 学生人数超过上限。")
            try:
                if None in row:
                    raise ValueError
                records.append(StudentInput.model_validate(row))
            except (ValidationError, ValueError):
                issues.append({"path": f"rows[{number}]", "message": "检查账号、昵称和字段数量。"})
    except (UnicodeError, csv.Error, ValueError):
        raise ApiError(422, "INVALID_CSV", "请上传包含 username、displayName 列的 UTF-8 CSV。") from None

    if issues or not records:
        raise ApiError(422, "INVALID_CSV", "名单为空或包含无效内容。", {"issues": issues})
    return add_students(class_id, records)


@bp.delete("/teacher/classes/<class_id>/students/<student_id>")
@write
@role_required("teacher")
def remove_student(class_id, student_id):
    class_owned(class_id, available=True)
    membership = db.session.get(ClassMember, (class_id, student_id))
    if not membership:
        not_found()
    db.session.delete(membership)
    audit("remove_class_member", "user", student_id)
    return {"message": "已移出班级。历史记录已保留。"}


@bp.post("/teacher/students/<student_id>/reset-password")
@role_required("teacher")
def reset_student_password(student_id):
    student_owned(student_id)
    actor = teaching_owner_id()
    password = STUDENT_INITIAL_PASSWORD
    hashed = hash_password(password)
    begin_write()
    require_teaching_writer(actor)
    student = student_owned(student_id)
    if not student.active:
        not_found()
    student.password_hash = hashed
    student.must_change_password = False
    revoke_sessions(student)
    audit("reset_password", "user", student.id)
    result = {"credentials": [{"username": student.username, "temporaryPassword": password}]}
    db.session.commit()
    return result


@bp.post("/teacher/students/<student_id>/deactivate")
@write
@role_required("teacher")
def deactivate_student(student_id):
    student = student_owned(student_id)
    if not student.active:
        raise ApiError(409, "ACCOUNT_INACTIVE", "学生账号已停用。")
    student.active = False
    db.session.add(StudentSuspension(student_id=student.id, teacher_id=teaching_owner_id()))
    revoke_sessions(student)
    audit("deactivate_student", "user", student.id)
    return {"message": "学生账号已停用。历史记录已保留。"}


@bp.post("/teacher/students/<student_id>/reactivate")
@write
@role_required("teacher")
def reactivate_student(student_id):
    student = student_owned(student_id)
    if student.active:
        raise ApiError(409, "ACCOUNT_ACTIVE", "学生账号已启用。")
    suspension = db.session.get(StudentSuspension, student.id)
    if not suspension or suspension.teacher_id != teaching_owner_id():
        raise ApiError(403, "ADMIN_REQUIRED", "请联系学校管理员重新启用该账号。")
    student.active = True
    db.session.delete(suspension)
    revoke_sessions(student)
    audit("reactivate_student", "user", student.id)
    return {"message": "学生账号已重新启用，请使用原密码重新登录。"}
