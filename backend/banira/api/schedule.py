from datetime import datetime, timezone
from hashlib import sha256
from typing import Annotated

from flask import Blueprint
from pydantic import Field, StringConstraints
from sqlalchemy import func, select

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
from ..hwf import canonical
from ..jobs import Handler, enqueue
from ..models import (
    Assignment,
    AssignmentStudent,
    AssignmentStudentClass,
    AssignmentTarget,
    BackgroundJob,
    ClassMember,
    ClassRoom,
    Homework,
    ScheduledPublication,
    Supplement,
    User,
    Version,
    db,
    identifier,
)
from ..ops_permit import ops_actor_id, ordinary_actor
from ..ops_permit import owner_id as teaching_owner_id
from ..publications import PublicationSettings, freeze_publication, publication_material, validate_settings
from .teacher import class_options, owned_assignment

bp = Blueprint("schedule", __name__)
PREFIX = "/teacher/scheduled-publications"
SUPPLEMENTS = "/teacher/assignments/<assignment_id>/supplement"
Key = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class ScheduleInput(PublicationSettings):
    releaseAt: Annotated[str, StringConstraints(max_length=64)]
    deadlineAt: Annotated[str, StringConstraints(max_length=64)] | None = None


class ScheduleEdit(ScheduleInput):
    revision: Annotated[int, Field(ge=0)]


class ScheduleRevision(Input):
    revision: Annotated[int, Field(ge=0)]


class SupplementPreview(Input):
    studentIds: Annotated[list[Key], Field(min_length=1, max_length=500)]


class SupplementInput(SupplementPreview):
    requestId: Annotated[str, StringConstraints(min_length=8, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")]


def parse_time(value):
    try:
        parsed = datetime.fromisoformat(value)
        if "T" not in value:
            raise ValueError
        if parsed.tzinfo is None:
            return from_local(value)
        return parsed.astimezone(timezone.utc).replace(tzinfo=None)
    except (ValueError, OverflowError):
        raise ApiError(422, "INVALID_DATE", "请指定包含时区的发布时间和截止时间。") from None


def summary(plan):
    return {
        "id": plan.id, "title": plan.title, "versionId": plan.version_id, "classIds": plan.class_ids,
        "solutionPolicy": plan.solution_policy, "allowRetry": plan.allow_retry,
        "releaseAt": iso(plan.release_at), "deadlineAt": iso(plan.deadline_at), "state": plan.state,
        "assignmentId": plan.assignment_id, "revision": plan.revision, "errorCode": plan.last_error_code,
        "publishedAt": iso(db.session.get(Assignment, plan.assignment_id).published_at) if plan.assignment_id else None,
    }


def owned(plan_id):
    plan = db.session.get(ScheduledPublication, plan_id)
    if plan is None or plan.owner_id != teaching_owner_id():
        not_found()
    return plan


def require_state(plan, revision, state):
    if plan.revision != revision or plan.state != state:
        raise ApiError(409, "SCHEDULE_CONFLICT", "发布计划状态已变化，请刷新。")


def stop_dispatch(plan):
    if plan.job_id:
        job = db.session.get(BackgroundJob, plan.job_id)
        if job is not None and job.state in {"QUEUED", "RUNNING"}:
            job.state = "CANCELLED"
            job.lease_token = None
            job.lease_until = None
            job.updated_at = now()
    plan.job_id = None
    plan.dispatch_id = None


def dispatch(plan):
    stop_dispatch(plan)
    key = identifier()
    plan.dispatch_id = key
    plan.job_id = enqueue("publication", key, {"scheduleId": plan.id, "dispatchId": key}, available_at=plan.release_at)
    plan.state = "SCHEDULED"
    plan.last_error_code = None
    plan.updated_at = now()


def update_plan(plan, body):
    release, deadline = parse_time(body.releaseAt), parse_time(body.deadlineAt) if body.deadlineAt else None
    if release <= now() or (deadline and release >= deadline):
        raise ApiError(422, "INVALID_DATE", "未来的发布时间须早于截止时间。")
    version, classes, _ = publication_material(plan.owner_id, body.versionId, body.classIds)
    plan.version_id = version.id
    plan.class_ids = [classroom.id for classroom in classes]
    validate_settings(body.solutionPolicy, deadline)
    plan.solution_policy, plan.allow_retry = body.solutionPolicy, body.allowRetry
    plan.title = body.title or version.title
    plan.release_at = release
    plan.deadline_at = deadline
    dispatch(plan)


def publish_plan(plan, timestamp):
    if plan.deadline_at and plan.deadline_at <= timestamp:
        raise ApiError(422, "SCHEDULE_DEADLINE_PASSED", "计划截止时间已过，请设定新的时间。")
    owner = db.session.get(User, plan.owner_id)
    if owner is None or not owner.active or owner.role != "teacher":
        raise ApiError(403, "TEACHER_UNAVAILABLE", "负责教师已停用。")
    version, classes, roster = publication_material(plan.owner_id, plan.version_id, plan.class_ids)
    assignment, _ = freeze_publication(
        plan.owner_id, version, classes, roster, plan.deadline_at, timestamp, title=plan.title,
        solution_policy=plan.solution_policy, allow_retry=plan.allow_retry,
    )
    plan.assignment_id = assignment.id
    plan.state = "PUBLISHED"
    plan.last_error_code = None
    plan.revision += 1
    plan.updated_at = timestamp


def failure(plan, code):
    plan.state = "FAILED"
    plan.last_error_code = code
    plan.revision += 1
    plan.updated_at = now()


def current_plan(content):
    plan = db.session.get(ScheduledPublication, content["scheduleId"])
    if plan and plan.state == "SCHEDULED" and plan.dispatch_id == content["dispatchId"]:
        return plan
    return None


def apply_scheduled(content):
    plan = current_plan(content)
    if plan is not None and plan.release_at <= now():
        try:
            publish_plan(plan, now())
        except ApiError as error:
            failure(plan, error.code)


def fail_scheduled(content, code):
    plan = current_plan(content)
    if plan is not None:
        failure(plan, code)


handler = Handler(lambda content: lambda: apply_scheduled(content), fail_scheduled)


@bp.get(PREFIX)
@role_required("teacher")
def plans():
    owner = teaching_owner_id()
    versions = db.session.execute(
        select(Version.id, Version.title, Version.number).join(Homework, Homework.id == Version.homework_id)
        .where(Homework.owner_id == owner, Homework.archived_at.is_(None))
        .order_by(Version.created_at.desc(), Version.id)
    )
    return {
        "plans": page_of(
            select(ScheduledPublication).where(
                ScheduledPublication.owner_id == owner,
                ~select(Assignment.id).where(
                    Assignment.id == ScheduledPublication.assignment_id, Assignment.deleted_at.is_not(None),
                ).exists(),
            )
            .order_by(ScheduledPublication.release_at.desc(), ScheduledPublication.id), summary,
        ),
        "versions": [{"id": key, "text": f"{title} · 版本 {number}"} for key, title, number in versions],
        "classes": class_options(active_only=True),
    }


@bp.post(PREFIX)
@write
@role_required("teacher")
def schedule():
    body = payload(ScheduleInput)
    plan = ScheduledPublication(id=identifier(), owner_id=teaching_owner_id(), revision=0, created_at=now())
    update_plan(plan, body)
    db.session.add(plan)
    audit("schedule_publication", "scheduled_publication", plan.id)
    return summary(plan), 201


@bp.get(PREFIX + "/<plan_id>")
@role_required("teacher")
def get_plan(plan_id):
    return summary(owned(plan_id))


@bp.patch(PREFIX + "/<plan_id>")
@write
@role_required("teacher")
def edit_plan(plan_id):
    plan = owned(plan_id)
    body = payload(ScheduleEdit)
    require_state(plan, body.revision, "SCHEDULED")
    update_plan(plan, body)
    plan.revision += 1
    audit("edit_publication_schedule", "scheduled_publication", plan.id)
    return summary(plan)


@bp.post(PREFIX + "/<plan_id>/cancel")
@write
@role_required("teacher")
def cancel_plan(plan_id):
    plan = owned(plan_id)
    require_state(plan, payload(ScheduleRevision).revision, "SCHEDULED")
    stop_dispatch(plan)
    plan.state = "CANCELLED"
    plan.revision += 1
    plan.updated_at = now()
    audit("cancel_publication_schedule", "scheduled_publication", plan.id)
    return summary(plan)


@bp.post(PREFIX + "/<plan_id>/publish-now")
@write
@role_required("teacher")
def publish_now(plan_id):
    plan = owned(plan_id)
    require_state(plan, payload(ScheduleRevision).revision, "SCHEDULED")
    publish_plan(plan, now())
    stop_dispatch(plan)
    return summary(plan)


@bp.post(PREFIX + "/<plan_id>/retry")
@write
@role_required("teacher")
def retry(plan_id):
    plan = owned(plan_id)
    body = payload(ScheduleEdit)
    require_state(plan, body.revision, "FAILED")
    update_plan(plan, body)
    plan.revision += 1
    audit("retry_publication_schedule", "scheduled_publication", plan.id)
    return summary(plan)


def candidates(assignment):
    included = select(AssignmentStudent.student_id).where(AssignmentStudent.assignment_id == assignment.id)
    return (
        select(User.id, User.display_name, User.username)
        .join(ClassMember, ClassMember.student_id == User.id)
        .join(ClassRoom, ClassRoom.id == ClassMember.class_id)
        .join(AssignmentTarget, AssignmentTarget.class_id == ClassRoom.id)
        .where(
            AssignmentTarget.assignment_id == assignment.id, ClassRoom.owner_id == assignment.owner_id,
            ClassRoom.archived_at.is_(None), User.active.is_(True), User.role == "student", User.id.not_in(included),
        ).distinct()
    )


def require_supplement(assignment):
    if assignment.stopped_at or assignment.withdrawn_at:
        raise ApiError(409, "PUBLICATION_CLOSED", "作业已停止收题或撤回，不能再补发。")
    if assignment.solutions_released_at is not None or (assignment.deadline_at is not None and assignment.deadline_at <= now()):
        raise ApiError(409, "SUPPLEMENT_CLOSED", "答案已到公开时间，请创建新作业再发布。")


def supplement_summary(record):
    return {
        "id": record.id, "addedCount": len(record.recipients), "previousCount": record.previous_count,
        "createdAt": iso(record.created_at),
    }


@bp.get(SUPPLEMENTS)
@role_required("teacher")
def supplement_options(assignment_id):
    assignment = owned_assignment(assignment_id)
    closed = (assignment.deadline_at is not None and assignment.deadline_at <= now()) or any(
        (assignment.solutions_released_at, assignment.stopped_at, assignment.withdrawn_at)
    )
    results = page_of(
        candidates(assignment).order_by(User.username, User.id),
        lambda row: {"id": row[0], "displayName": row[1], "username": row[2]},
        scalars=False,
    )
    history = list(db.session.scalars(
        select(Supplement).where(Supplement.assignment_id == assignment.id)
        .order_by(Supplement.created_at.desc(), Supplement.id).limit(20)
    ))
    return {"available": not closed, "students": results, "history": [supplement_summary(record) for record in history]}


def selected(assignment, student_ids):
    require_supplement(assignment)
    ids = set(student_ids)
    roster = db.session.execute(
        select(ClassMember.student_id, ClassMember.class_id)
        .join(ClassRoom, ClassRoom.id == ClassMember.class_id)
        .join(User, User.id == ClassMember.student_id)
        .join(AssignmentTarget, AssignmentTarget.class_id == ClassRoom.id)
        .where(
            AssignmentTarget.assignment_id == assignment.id, ClassRoom.owner_id == assignment.owner_id,
            ClassRoom.archived_at.is_(None), User.active.is_(True), User.role == "student", User.id.in_(ids),
        ).order_by(User.id, ClassRoom.id)
    ).all()
    if {student for student, _ in roster} != ids:
        not_found()
    existing = set(db.session.scalars(select(AssignmentStudent.student_id).where(
        AssignmentStudent.assignment_id == assignment.id, AssignmentStudent.student_id.in_(ids),
    )))
    matched = {}
    for student, class_id in roster:
        if student not in existing:
            matched.setdefault(student, []).append(class_id)
    return matched


@bp.post(SUPPLEMENTS + "/preview")
@role_required("teacher")
def preview_supplement(assignment_id):
    assignment = owned_assignment(assignment_id)
    matched = selected(assignment, payload(SupplementPreview).studentIds)
    return {"addedCount": len(matched), "students": [
        {"id": student, "classIds": classes} for student, classes in matched.items()
    ]}


@bp.post(SUPPLEMENTS)
@write
@role_required("teacher")
def supplement(assignment_id):
    assignment = owned_assignment(assignment_id)
    body = payload(SupplementInput)
    request_hash = sha256(canonical(sorted(set(body.studentIds)))).hexdigest()
    existing = db.session.scalar(select(Supplement).where(
        Supplement.assignment_id == assignment.id, Supplement.request_id == body.requestId,
    ))
    if existing:
        if existing.request_hash != request_hash:
            raise ApiError(409, "SUPPLEMENT_REQUEST_CHANGED", "重试的补发名单已变化。")
        return supplement_summary(existing)
    roster = selected(assignment, body.studentIds)
    previous = db.session.scalar(select(func.count()).select_from(AssignmentStudent).where(
        AssignmentStudent.assignment_id == assignment.id
    ))
    db.session.add_all(AssignmentStudent(assignment_id=assignment.id, student_id=student) for student in roster)
    db.session.flush()
    db.session.add_all(
        AssignmentStudentClass(assignment_id=assignment.id, student_id=student, class_id=class_id)
        for student, classes in roster.items() for class_id in classes
    )
    record = Supplement(
        id=identifier(), assignment_id=assignment.id, actor_id=ordinary_actor(), ops_actor_id=ops_actor_id(),
        request_id=body.requestId,
        request_hash=request_hash, recipients=roster, previous_count=previous, created_at=now(),
    )
    db.session.add(record)
    audit("supplement_assignment", "assignment", assignment.id)
    return supplement_summary(record), 201
