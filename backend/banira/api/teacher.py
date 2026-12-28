import csv
import io
from typing import Annotated

from flask import Blueprint, Response, request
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
from ..homework_versions import knowledge_suggestions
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
)
from ..ops_permit import ops_actor_id, ordinary_actor
from ..ops_permit import owner_id as teaching_owner_id
from ..publications import PublicationSettings, freeze_publication, publication_material, validate_settings
from ..queries import (
    assignment_labels,
    attempt_status,
    class_label,
    filter_status,
    joined,
    receipt_status,
    submission_status,
    version_stats,
)
from ..scoring import accepted_program_rule, adopt_program_answer, public_question, score_summary, solution

# A teacher may score these: legacy subjective kinds, and programs, whose
# automatic score they can review or give when the sandbox could not run.
REVIEWABLE = SUBJECTIVE | {"programming", FULL_PYTHON}

bp = Blueprint("teacher", __name__)
PREFIX = "/teacher/assignments"
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class PublishInput(PublicationSettings):
    deadlineLocal: Annotated[str, StringConstraints(max_length=64)] | None = None
    expectedAudienceCount: Annotated[int, Field(ge=0)] | None = None


class StopInput(Input):
    hideUnstarted: bool = False


class RenameInput(Input):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class Deadline(Input):
    deadlineLocal: Annotated[str, StringConstraints(max_length=64)] | None


class GradeInput(Input):
    questionId: Identifier
    scoreUnits: Annotated[int, Field(ge=0)] | None
    acceptEquivalent: bool = False
    feedback: Annotated[str, StringConstraints(max_length=4000)] = ""


class GradeSet(Input):
    revision: Annotated[int, Field(ge=0)]
    grades: Annotated[list[GradeInput], Field(min_length=1, max_length=200)]


def owned_assignment(assignment_id, *, deleted=False):
    assignment = db.session.get(Assignment, assignment_id)
    if not assignment or assignment.owner_id != teaching_owner_id():
        not_found()
    if (assignment.deleted_at is not None) != deleted:
        not_found()
    return assignment


def selected_class(class_id):
    if not class_id:
        return None
    if not db.session.scalar(
        select(ClassRoom.id).where(ClassRoom.id == class_id, ClassRoom.owner_id == teaching_owner_id())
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
    owner = teaching_owner_id()
    query = select(ClassRoom.id, class_label(owner)).where(ClassRoom.owner_id == owner)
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
                Assignment.owner_id == teaching_owner_id(), Assignment.visible(),
            )
            .order_by(Assignment.published_at.desc(), Assignment.id)
        )
    ]


def publication_query(*, deleted=False):
    sort_time = Assignment.deleted_at if deleted else Assignment.published_at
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
            exists(select(Draft.student_id).where(Draft.assignment_id == Assignment.id)),
        )
        .outerjoin(labels, labels.c.assignment_id == Assignment.id)
        .outerjoin(
            roster,
            roster.c.assignment_id == Assignment.id,
        )
        .outerjoin(submissions, submissions.c.assignment_id == Assignment.id)
        .where(
            Assignment.owner_id == teaching_owner_id(),
            Assignment.deleted_at.is_not(None) if deleted else Assignment.deleted_at.is_(None),
        )
        .order_by(sort_time.desc(), Assignment.id)
    )


def publication_data(row):
    assignment, label, audience, submitted, review, started = row
    return {
        "id": assignment.id,
        "title": assignment.title,
        "publishedAt": iso(assignment.published_at),
        "deadlineAt": iso(assignment.deadline_at),
        "classLabel": label or "",
        "audienceCount": audience or 0,
        "submittedCount": submitted or 0,
        "reviewCount": review or 0,
        "solutionPolicy": assignment.solution_policy,
        "allowRetry": assignment.allow_retry,
        "canWithdraw": not (started or submitted or assignment.stopped_at or assignment.withdrawn_at),
        "stoppedAt": iso(assignment.stopped_at),
        "withdrawnAt": iso(assignment.withdrawn_at),
        "hideUnstarted": assignment.hide_unstarted,
    }


def publication_draft(body):
    deadline = from_local(body.deadlineLocal) if body.deadlineLocal else None
    if deadline and deadline <= now():
        raise ApiError(422, "INVALID_DATE", "截止时间须晚于现在。")
    validate_settings(body.solutionPolicy, deadline)
    version, classes, roster = publication_material(teaching_owner_id(), body.versionId, body.classIds)
    return version, classes, deadline, roster


@bp.get("/teacher/dashboard")
@role_required("teacher")
def dashboard():
    owner = teaching_owner_id()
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
        select(func.count()).select_from(Assignment).where(Assignment.owner_id == owner, Assignment.deleted_at.is_(None))
    )
    review_count = db.session.scalar(
        select(func.count())
        .select_from(Submission)
        .join(
            Assignment,
            Assignment.id == Submission.assignment_id,
        )
        .where(
            Assignment.owner_id == owner, Assignment.deleted_at.is_(None),
            Submission.status == "PENDING_REVIEW", ~Submission.judge_pending,
        )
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
        .where(Homework.owner_id == teaching_owner_id(), Homework.archived_at.is_(None))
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
        "assignments": page_of(
            publication_query(deleted=request.args.get("deleted") == "1"), publication_data, scalars=False,
        ),
        "versions": [{"id": key, "text": f"{title} · 版本 {number}"} for key, title, number in versions],
        "classes": class_options(active_only=True),
        # So knowledge points can be tagged while assigning, with the teacher's earlier ones suggested.
        "versionQuestions": questions,
        "knowledgeSuggestions": knowledge_suggestions(teaching_owner_id()),
    }


@bp.post(PREFIX + "/preview")
@role_required("teacher")
def preview():
    body = payload(PublishInput)
    version, classes, deadline, roster = publication_draft(body)
    count, maximum = db.session.execute(
        select(func.count(), func.sum(Question.max_units)).where(Question.version_id == version.id)
    ).one()
    return {
        "audienceCount": len({row.student_id for row in roster}),
        "title": body.title or version.title, "versionTitle": version.title, "versionNumber": version.number,
        "classNames": [item.name for item in classes], "questionCount": count, "maxScoreUnits": maximum or 0,
        "deadlineAt": iso(deadline), "solutionPolicy": body.solutionPolicy, "allowRetry": body.allowRetry,
    }


@bp.post(PREFIX)
@write
@role_required("teacher")
def publish():
    body = payload(PublishInput)
    version, classes, deadline, roster = publication_draft(body)
    assignment, count = freeze_publication(
        teaching_owner_id(), version, classes, roster, deadline, now(), expected_count=body.expectedAudienceCount,
        title=body.title, solution_policy=body.solutionPolicy, allow_retry=body.allowRetry,
    )
    return {"id": assignment.id, "audienceCount": count, "message": f"已发布给 {count} 名学生。"}, 201


@bp.get(PREFIX + "/<assignment_id>")
@role_required("teacher")
def publication(assignment_id):
    row = db.session.execute(publication_query().where(Assignment.id == assignment_id)).first()
    if not row:
        not_found()
    return publication_data(row)


def open_publication(assignment_id):
    assignment = owned_assignment(assignment_id)
    if assignment.withdrawn_at or assignment.stopped_at:
        raise ApiError(409, "PUBLICATION_CLOSED", "作业已停止收题或撤回，请刷新。")
    return assignment


@bp.delete(PREFIX + "/<assignment_id>")
@write
@role_required("teacher")
def delete_assignment(assignment_id):
    assignment = owned_assignment(assignment_id)
    assignment.deleted_at = now()
    audit("delete_assignment", "assignment", assignment_id)
    return {"message": "作业已移到回收站。"}


@bp.post(PREFIX + "/<assignment_id>/restore")
@write
@role_required("teacher")
def restore_assignment(assignment_id):
    assignment = owned_assignment(assignment_id, deleted=True)
    assignment.deleted_at = None
    audit("restore_assignment", "assignment", assignment_id)
    return {"message": "作业已恢复。"}


@bp.post(PREFIX + "/<assignment_id>/withdraw")
@write
@role_required("teacher")
def withdraw(assignment_id):
    assignment = open_publication(assignment_id)
    # Check under the same write lock as the change, even after a clean preview.
    if any(db.session.scalar(select(model.student_id).where(model.assignment_id == assignment_id).limit(1))
           for model in (Draft, Submission)):
        raise ApiError(409, "ALREADY_STARTED", "已有学生保存草稿或交卷，请改用停止收题。")
    assignment.withdrawn_at = now()
    audit("withdraw_assignment", "assignment", assignment_id)
    return {"message": "已撤回，学生将看不到这份作业。"}


@bp.post(PREFIX + "/<assignment_id>/stop")
@write
@role_required("teacher")
def stop(assignment_id):
    from .student import schedule_close

    assignment = open_publication(assignment_id)
    assignment.hide_unstarted = payload(StopInput).hideUnstarted
    assignment.stopped_at = now()
    # Keep the original solution release time even when collection ends early.
    for student_id in db.session.scalars(select(Draft.student_id).where(
        Draft.assignment_id == assignment_id, (Draft.confirmed != {}) | (Draft.first_attempts != {}),
    )):
        schedule_close(assignment_id, student_id, assignment.stopped_at)
    audit("stop_assignment", "assignment", assignment_id, detail={"hideUnstarted": assignment.hide_unstarted})
    return {"message": "已停止收题，已有答卷和成绩已保留。"}


@bp.patch(PREFIX + "/<assignment_id>/title")
@write
@role_required("teacher")
def rename(assignment_id):
    assignment = owned_assignment(assignment_id)
    if assignment.withdrawn_at:
        raise ApiError(409, "PUBLICATION_CLOSED", "作业已撤回。")
    assignment.title = payload(RenameInput).title
    audit("rename_assignment", "assignment", assignment_id)
    return {"message": "已更新作业显示名称。"}


@bp.patch(PREFIX + "/<assignment_id>")
@write
@role_required("teacher")
def extend_deadline(assignment_id):
    assignment = open_publication(assignment_id)
    value = payload(Deadline).deadlineLocal
    deadline = from_local(value) if value else None
    validate_settings(assignment.solution_policy, deadline)
    if assignment.solution_policy == "deadline" and assignment.deadline_at <= now():
        raise ApiError(409, "ANSWERS_RELEASED", "答案已按截止时间公开，不能重新开放作答。")
    if deadline and ((assignment.deadline_at and deadline < assignment.deadline_at) or deadline <= now()):
        raise ApiError(422, "INVALID_DATE", "请选择晚于当前截止时间和现在的时间。")
    if assignment.deadline_at and assignment.deadline_at <= now() and assignment.solutions_released_at is None:
        assignment.solutions_released_at = assignment.deadline_at
    if deadline and deadline != assignment.deadline_at:
        from .student import schedule_close

        for student_id in db.session.scalars(select(Draft.student_id).where(
            Draft.assignment_id == assignment_id, (Draft.confirmed != {}) | (Draft.first_attempts != {}),
        )):
            schedule_close(assignment_id, student_id, deadline)
    assignment.deadline_at = deadline
    audit("extend_deadline", "assignment", assignment_id)
    return {"message": "截止时间已更新。", "deadlineAt": iso(deadline)}


def submission_classes():
    return (
        select(joined(AssignmentTarget.name, "、"))
        .join(AssignmentStudentClass, and_(
            AssignmentStudentClass.assignment_id == AssignmentTarget.assignment_id,
            AssignmentStudentClass.class_id == AssignmentTarget.class_id,
        ))
        .where(AssignmentTarget.assignment_id == Assignment.id, AssignmentStudentClass.student_id == User.id)
        .correlate(Assignment, User).scalar_subquery()
    )


def submission_filters(query, state):
    if class_id := selected_class(request.args.get("class")):
        query = query.where(snapshot_filter(class_id))
    if term := request.args.get("q", "").strip():
        query = query.where(User.username.icontains(term, autoescape=True)
                            | User.display_name.icontains(term, autoescape=True))
    return filter_status(query, state, request.args.get("status"))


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
            stats.c.question_count,
            Draft.confirmed,
            User.id, User.username, Assignment.id, submission_classes(),
            exists(select(Grade.answer_id).join(Answer, Answer.id == Grade.answer_id).where(
                Answer.submission_id == Submission.id, Grade.units.is_(None),
                Grade.detail["equivalent"].as_boolean().is_(True),
            )),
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
            Assignment.owner_id == teaching_owner_id(), Assignment.visible(),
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
    query = submission_filters(query, state).order_by(
        Assignment.published_at.desc(),
        User.username_key,
        Assignment.id,
    )
    return {
        "assignments": assignment_options(), "classes": class_options(),
        "rows": page_of(query, submission_row, scalars=False),
    }


def submission_row(row):
    (submission, student, title, status, maximum, question_count, confirmed,
     student_id, username, assignment_id, classes, equivalent) = row
    return {
        "id": submission.id if submission else None,
        "studentName": student, "studentId": student_id, "username": username,
        "assignmentId": assignment_id, "classLabel": classes or "", "equivalentReview": equivalent,
        "assignmentTitle": title,
        "status": status,
        "submittedAt": iso(submission.submitted_at) if submission else None,
        "confirmedCount": question_count if submission else len(confirmed or {}),
        "questionCount": question_count,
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


def neighbors(assignment, student):
    """Use the same filters as the list, crossing pages but staying in this publication."""
    query = (
        select(Submission.id).join(User, User.id == Submission.student_id)
        .join(AssignmentStudent, and_(
            AssignmentStudent.assignment_id == Submission.assignment_id,
            AssignmentStudent.student_id == User.id,
        )).where(Submission.assignment_id == assignment.id)
    )
    query = submission_filters(query, submission_status())
    previous = query.where(User.username_key < student.username_key).order_by(User.username_key.desc())
    following = query.where(User.username_key > student.username_key).order_by(User.username_key)
    return db.session.scalar(previous.limit(1)), db.session.scalar(following.limit(1))


def teacher_solution(question, rule, answer, grade):
    fields = {}
    if question.kind == "programming":
        rule = accepted_program_rule(rule, answer.value, (grade.detail or {}).get("adoptedBlanks"))
    if (standard := solution(question, rule)) is not None:
        fields["solution"] = standard
    if question.kind == FULL_PYTHON and rule.get("referenceCode"):
        fields["solution"] = rule["referenceCode"]
    if question.kind in {"programming", "fill_blank"}:
        fields["accepted"] = {key: part["accepted"] for key, part in rule["blanks"].items()}
    return fields


@bp.get("/teacher/submissions/<submission_id>")
@role_required("teacher")
def review(submission_id):
    submission, assignment, rows = review_record(submission_id)
    rules = dict(db.session.execute(
        select(AnswerKey.question_id, AnswerKey.rule).where(AnswerKey.question_id.in_([q.id for q, _, _ in rows]))
    ).all())
    draft_source = None
    if any((grade.detail or {}).get("adoptedBlanks") for _, _, grade in rows) and not any(
        question.kind in SUBJECTIVE for question, _, _ in rows
    ):
        draft_source = db.session.scalar(
            select(Version.id).join(Homework, Homework.id == Version.homework_id)
            .where(Version.id == assignment.version_id, Version.renderer == "native", Homework.archived_at.is_(None))
        )
    student = db.session.get(User, submission.student_id)
    previous, following = neighbors(assignment, student)
    labels = assignment_labels(student.id)
    classes = db.session.scalar(select(labels.c.label).where(labels.c.assignment_id == assignment.id))
    return {
        "id": submission.id,
        "assignmentId": assignment.id,
        "assignmentTitle": assignment.title, "draftVersionId": draft_source,
        "studentName": student.display_name, "studentId": student.id, "username": student.username,
        "classLabel": classes or "", "previousId": previous, "nextId": following,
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
                "firstScoreUnits": answer.first_units,
                **teacher_solution(question, rules.get(question.id, {}), answer, grade),
                **(
                    {"detail": grade.detail, "tests": rules[question.id].get("tests", [])}
                    if question.kind in {"programming", FULL_PYTHON}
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
        question.key: (question, answer, grade) for question, answer, grade in rows if question.kind in REVIEWABLE
    }
    submitted = {item.questionId: item for item in body.grades}
    if len(submitted) != len(body.grades) or not set(submitted) <= set(editable):
        raise ApiError(422, "INVALID_GRADES", "评分包含重复或不可编辑的题目。")
    changed = False
    marked = now()
    for key, item in submitted.items():
        question, answer, grade = editable[key]
        if item.acceptEquivalent:
            if item.scoreUnits is not None or question.kind != "programming":
                raise ApiError(422, "INVALID_ADOPTION", "采纳后由系统重判编程填空题，不能同时手动填写分数。")
            rule = db.session.get(AnswerKey, question.id).rule
            item.scoreUnits, grade.detail = adopt_program_answer(question, rule, answer.value, grade.detail)
            audit("accept_program_answer", "submission", submission.id,
                  detail={"questionId": key, "blanks": grade.detail["adoptedBlanks"]})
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
        if not item.acceptEquivalent and grade.units == item.scoreUnits and grade.feedback == item.feedback:
            continue
        changed = True
        db.session.add(
            GradingLog(
                answer_id=grade.answer_id,
                actor_id=ordinary_actor(),
                ops_actor_id=ops_actor_id(),
                before={"scoreUnits": grade.units, "feedback": grade.feedback},
                after={"scoreUnits": item.scoreUnits, "feedback": item.feedback},
                created_at=marked,
            )
        )
        grade.units = item.scoreUnits
        grade.feedback = item.feedback
        grade.grader_id = ordinary_actor()
        grade.ops_grader_id = ops_actor_id()
        grade.graded_at = marked if item.scoreUnits is not None else None
        grade.revision += 1
    if changed:
        submission.objective_units = sum(
            grade.units or 0 for question, _, grade in rows if question.kind not in SUBJECTIVE
        )
        pending = any(grade.units is None for _, _, grade in rows)
        if not any(question.kind == FULL_PYTHON and not (grade.grader_id or grade.ops_grader_id) for question, _, grade in rows):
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
    candidates = [grade for question, _, grade in rows if question.kind == FULL_PYTHON and not (grade.grader_id or grade.ops_grader_id)]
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


def export_roster(assignment_id):
    assignment = owned_assignment(assignment_id)
    class_id = selected_class(request.args.get("class"))
    from ..common import time_range

    return assignment, db.session.execute(roster_rows(assignment_id, class_id, *time_range()))


def roster_rows(assignment_id, class_id=None, start=None, end=None):
    submission_match = [Submission.student_id == User.id, Submission.assignment_id == assignment_id]
    if start:
        submission_match.append(Submission.submitted_at >= start)
    if end:
        submission_match.append(Submission.submitted_at <= end)
    return (
        select(User.username, User.display_name, Submission)
        .outerjoin(
            Submission,
            and_(*submission_match),
        )
        .where(User.id.in_(frozen_roster(assignment_id, class_id)))
        .order_by(User.username_key)
    )


@bp.get(PREFIX + "/<assignment_id>/export")
@role_required("teacher")
def export(assignment_id):
    assignment, rows = export_roster(assignment_id)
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
