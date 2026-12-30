from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)


def identifier() -> str:
    return uuid4().hex


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    username: Mapped[str]
    username_key: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[str]
    display_name: Mapped[str]
    avatar_id: Mapped[str | None]
    active: Mapped[bool] = mapped_column(default=True)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    session_version: Mapped[int] = mapped_column(default=0)
    must_change_password: Mapped[bool] = mapped_column(default=True)
    __table_args__ = (CheckConstraint("role in ('teacher','student','admin')", name="ck_user_role"),)

    @property
    def is_active(self):
        return self.active


class StudentSuspension(db.Model):
    """Only the owner who suspended a student can undo it. Admin locks have no such row."""

    __tablename__ = "student_suspensions"
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    teacher_id: Mapped[str] = mapped_column(ForeignKey("users.id"))


class AuthSession(db.Model):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    version: Mapped[int]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)
    revoked_at: Mapped[datetime | None]


class LoginWindow(db.Model):
    __tablename__ = "login_windows"
    key: Mapped[str] = mapped_column(primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(index=True)
    count: Mapped[int]


class Preference(db.Model):
    __tablename__ = "user_preferences"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    ui_engine: Mapped[str] = mapped_column(default="md3e")
    color_mode: Mapped[str] = mapped_column(default="system")
    accent: Mapped[str] = mapped_column(default="violet")
    color_style: Mapped[str] = mapped_column(default="tonalSpot", server_default="tonalSpot")
    color_spec: Mapped[str] = mapped_column(default="2025", server_default="2025")
    contrast: Mapped[int] = mapped_column(default=0, server_default="0")
    pure_black: Mapped[bool] = mapped_column(default=False, server_default=db.false())
    miuix_monet: Mapped[bool] = mapped_column(default=False, server_default=db.false())
    font_scale: Mapped[int] = mapped_column(default=100, server_default="100")
    animations: Mapped[bool] = mapped_column(default=True)
    ai_learning_enabled: Mapped[bool] = mapped_column(default=True, server_default=db.true())


class ClassRoom(db.Model):
    __tablename__ = "classes"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str]
    grade: Mapped[str | None]
    archived_at: Mapped[datetime | None]
    deleted_at: Mapped[datetime | None]

    @classmethod
    def available(cls):
        return cls.archived_at.is_(None) & cls.deleted_at.is_(None)


class ClassMember(db.Model):
    __tablename__ = "class_members"
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.id"), primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)


class Homework(db.Model):
    __tablename__ = "homeworks"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str]
    archived_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(index=True)


class HomeworkDraft(db.Model):
    __tablename__ = "homework_drafts"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    homework_id: Mapped[str | None] = mapped_column(ForeignKey("homeworks.id"))
    base_version_id: Mapped[str | None] = mapped_column(ForeignKey("homework_versions.id"))
    committed_version_id: Mapped[str | None] = mapped_column(ForeignKey("homework_versions.id"))
    commit_request_id: Mapped[str | None] = mapped_column(db.String(128))
    document: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    bank_origins: Mapped[dict[str, str] | None] = mapped_column(db.JSON)
    revision: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    archived_at: Mapped[datetime | None]
    __table_args__ = (Index("ix_homework_drafts_owner_archived_updated", "owner_id", "archived_at", "updated_at"),)


class Version(db.Model):
    __tablename__ = "homework_versions"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    homework_id: Mapped[str] = mapped_column(ForeignKey("homeworks.id"), index=True)
    number: Mapped[int]
    renderer: Mapped[str]
    schema_version: Mapped[int]
    content_hash: Mapped[str]
    title: Mapped[str]
    description: Mapped[str]
    description_format: Mapped[str | None] = mapped_column(db.String(8))
    entry: Mapped[str | None]
    created_at: Mapped[datetime]
    __table_args__ = (
        UniqueConstraint("homework_id", "number", name="uq_homework_version"),
        CheckConstraint("renderer in ('native','html')", name="ck_version_renderer"),
    )


class Question(db.Model):
    __tablename__ = "questions"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    version_id: Mapped[str] = mapped_column(ForeignKey("homework_versions.id"), index=True)
    key: Mapped[str]
    kind: Mapped[str]
    position: Mapped[int]
    public: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    max_units: Mapped[int]
    # The teacher's explanation: shown only after the student locks the answer.
    explanation: Mapped[str | None]
    explanation_format: Mapped[str | None] = mapped_column(db.String(8))
    # Knowledge points the teacher tagged: questions sharing one are compared in analytics.
    knowledge: Mapped[list[str] | None] = mapped_column(db.JSON)
    __table_args__ = (UniqueConstraint("version_id", "key", name="uq_question_key"),)


class AnswerKey(db.Model):
    __tablename__ = "answer_keys"
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    rule: Mapped[dict[str, Any]] = mapped_column(db.JSON)


class Asset(db.Model):
    __tablename__ = "assets"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    version_id: Mapped[str] = mapped_column(ForeignKey("homework_versions.id"), index=True)
    path: Mapped[str]
    content_type: Mapped[str]
    size: Mapped[int]
    sha256: Mapped[str]
    __table_args__ = (UniqueConstraint("version_id", "path", name="uq_version_asset_path"),)


class Assignment(db.Model):
    __tablename__ = "assignments"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("homework_versions.id"), index=True)
    title: Mapped[str]
    published_at: Mapped[datetime] = mapped_column(index=True)
    deadline_at: Mapped[datetime | None]
    solutions_released_at: Mapped[datetime | None]
    solution_policy: Mapped[str] = mapped_column(default="question", server_default="question")
    allow_retry: Mapped[bool] = mapped_column(default=False, server_default=db.false())
    stopped_at: Mapped[datetime | None]
    withdrawn_at: Mapped[datetime | None]
    deleted_at: Mapped[datetime | None]
    hide_unstarted: Mapped[bool] = mapped_column(default=False, server_default=db.false())

    @classmethod
    def visible(cls):
        return cls.withdrawn_at.is_(None) & cls.deleted_at.is_(None)


class AssignmentTarget(db.Model):
    __tablename__ = "assignment_targets"
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id"), primary_key=True)
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.id"), primary_key=True)
    name: Mapped[str]


class AssignmentStudent(db.Model):
    __tablename__ = "assignment_students"
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id"), primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)


class AssignmentStudentClass(db.Model):
    __tablename__ = "assignment_student_classes"
    assignment_id: Mapped[str] = mapped_column(primary_key=True)
    student_id: Mapped[str] = mapped_column(primary_key=True)
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.id"), primary_key=True)
    __table_args__ = (
        db.ForeignKeyConstraint(
            ["assignment_id", "student_id"],
            ["assignment_students.assignment_id", "assignment_students.student_id"],
        ),
        Index("ix_assignment_student_classes_class_assignment", "class_id", "assignment_id"),
    )


class Supplement(db.Model):
    __tablename__ = "assignment_supplements"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    ops_actor_id: Mapped[str | None]
    request_id: Mapped[str] = mapped_column(db.String(128))
    request_hash: Mapped[str] = mapped_column(db.String(64))
    recipients: Mapped[dict[str, list[str]]] = mapped_column(db.JSON)
    previous_count: Mapped[int]
    created_at: Mapped[datetime]
    __table_args__ = (
        UniqueConstraint("assignment_id", "request_id", name="uq_supplement_request"),
    )


class ScheduledPublication(db.Model):
    __tablename__ = "scheduled_publications"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("homework_versions.id"))
    title: Mapped[str]
    class_ids: Mapped[list[str]] = mapped_column(db.JSON)
    solution_policy: Mapped[str] = mapped_column(default="question", server_default="question")
    allow_retry: Mapped[bool] = mapped_column(default=False, server_default=db.false())
    release_at: Mapped[datetime]
    deadline_at: Mapped[datetime | None]
    state: Mapped[str]
    assignment_id: Mapped[str | None] = mapped_column(ForeignKey("assignments.id"), unique=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("background_jobs.id"))
    dispatch_id: Mapped[str | None]
    revision: Mapped[int]
    last_error_code: Mapped[str | None]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    __table_args__ = (
        CheckConstraint("state in ('SCHEDULED','PUBLISHED','CANCELLED','FAILED')", name="ck_schedule_state"),
    )


class Draft(db.Model):
    __tablename__ = "drafts"
    assignment_id: Mapped[str] = mapped_column(primary_key=True)
    student_id: Mapped[str] = mapped_column(primary_key=True)
    answers: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    revision: Mapped[int]
    confirmed: Mapped[dict] = mapped_column(db.JSON, default=dict, server_default="{}")
    first_attempts: Mapped[dict] = mapped_column(db.JSON, default=dict, server_default="{}")
    answered_count: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime]
    __table_args__ = (
        db.ForeignKeyConstraint(
            ["assignment_id", "student_id"],
            ["assignment_students.assignment_id", "assignment_students.student_id"],
        ),
    )


class Submission(db.Model):
    __tablename__ = "submissions"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    assignment_id: Mapped[str]
    student_id: Mapped[str] = mapped_column(index=True)
    submitted_at: Mapped[datetime]
    status: Mapped[str]
    request_id: Mapped[str]
    payload_hash: Mapped[str]
    objective_units: Mapped[int]
    total_units: Mapped[int | None]
    revision: Mapped[int] = mapped_column(default=0)
    # Roster, analytics and exports do not need free-text feedback.
    teacher_comment: Mapped[str] = mapped_column(default="", server_default="", deferred=True)
    judge_pending: Mapped[bool] = mapped_column(default=False, server_default=db.false())
    __table_args__ = (
        db.ForeignKeyConstraint(
            ["assignment_id", "student_id"],
            ["assignment_students.assignment_id", "assignment_students.student_id"],
        ),
        UniqueConstraint("assignment_id", "student_id", name="uq_assignment_student_submission"),
        Index("ix_submissions_assignment_status", "assignment_id", "status"),
        CheckConstraint("status in ('PENDING_REVIEW','GRADED')", name="ck_submission_status"),
    )


class Answer(db.Model):
    __tablename__ = "answers"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), index=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"), index=True)
    value: Mapped[Any] = mapped_column(db.JSON)
    first_units: Mapped[int | None]
    __table_args__ = (UniqueConstraint("submission_id", "question_id", name="uq_submission_question"),)


class Grade(db.Model):
    __tablename__ = "grades"
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id"), primary_key=True)
    units: Mapped[int | None]
    feedback: Mapped[str] = mapped_column(default="")
    grader_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    ops_grader_id: Mapped[str | None]
    graded_at: Mapped[datetime | None]
    revision: Mapped[int] = mapped_column(default=0)
    # How an automatically scored programming answer earned its score: blanks matched, tests passed.
    detail: Mapped[dict[str, Any] | None] = mapped_column(db.JSON)


class JudgeRun(db.Model):
    __tablename__ = "judge_runs"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    submission_id: Mapped[str] = mapped_column(ForeignKey("submissions.id"), index=True)
    generation: Mapped[int]
    state: Mapped[str]
    created_at: Mapped[datetime]
    results: Mapped[dict[str, Any] | None] = mapped_column(db.JSON)
    __table_args__ = (UniqueConstraint("submission_id", "generation", name="uq_judge_generation"),)


class GradingLog(db.Model):
    __tablename__ = "grading_logs"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    answer_id: Mapped[str] = mapped_column(ForeignKey("grades.answer_id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    ops_actor_id: Mapped[str | None]
    before: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    after: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    created_at: Mapped[datetime]


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    target_type: Mapped[str]
    target_id: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(index=True)
    detail: Mapped[dict[str, Any] | None] = mapped_column(db.JSON)


class OperationsBusinessAudit(db.Model):
    __tablename__ = "operations_business_audit"
    id: Mapped[str] = mapped_column(primary_key=True)
    actor_id: Mapped[str] = mapped_column(index=True)
    teacher_id: Mapped[str | None]
    method: Mapped[str]
    capability: Mapped[str]
    reason: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(index=True)
    status: Mapped[int | None]
    changes: Mapped[list[dict[str, Any]] | None] = mapped_column(db.JSON)


class SystemSettings(db.Model):
    __tablename__ = "system_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    values: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    revision: Mapped[int]


class UpdateOutbox(db.Model):
    __tablename__ = "update_outbox"
    request_id: Mapped[str] = mapped_column(db.String(32), primary_key=True)
    action: Mapped[str] = mapped_column(db.String(8), primary_key=True)
    envelope: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    created_at: Mapped[datetime] = mapped_column(index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(index=True)
    error_code: Mapped[str | None] = mapped_column(db.String(40))


class BackgroundJob(db.Model):
    __tablename__ = "background_jobs"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    kind: Mapped[str] = mapped_column(db.String(40))
    dedupe_key: Mapped[str] = mapped_column(db.String(120))
    payload: Mapped[dict[str, str]] = mapped_column(db.JSON)
    state: Mapped[str] = mapped_column(db.String(12), default="QUEUED")
    available_at: Mapped[datetime]
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int]
    lease_token: Mapped[str | None] = mapped_column(db.String(32))
    lease_until: Mapped[datetime | None]
    last_error_code: Mapped[str | None] = mapped_column(db.String(40))
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    __table_args__ = (
        UniqueConstraint("kind", "dedupe_key", name="uq_background_job_dedupe"),
        CheckConstraint(
            "state in ('QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED')",
            name="ck_background_job_state",
        ),
        CheckConstraint(
            "attempts >= 0 and max_attempts between 1 and 10 and attempts <= max_attempts",
            name="ck_background_job_attempts",
        ),
        CheckConstraint(
            "(state = 'RUNNING' and lease_token is not null and lease_until is not null) or "
            "(state <> 'RUNNING' and lease_token is null and lease_until is null)",
            name="ck_background_job_lease",
        ),
        Index("ix_background_jobs_kind_state_available", "kind", "state", "available_at"),
        Index("ix_background_jobs_state_lease", "state", "lease_until"),
    )


class BankQuestion(db.Model):
    __tablename__ = "bank_questions"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    revision_number: Mapped[int]
    archived_at: Mapped[datetime | None]
    updated_at: Mapped[datetime]


class BankRevision(db.Model):
    __tablename__ = "bank_question_revisions"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    question_id: Mapped[str] = mapped_column(ForeignKey("bank_questions.id"))
    number: Mapped[int]
    document: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    kind: Mapped[str]
    difficulty: Mapped[int]
    chapter: Mapped[str]
    content_hash: Mapped[str]
    created_at: Mapped[datetime]
    __table_args__ = (UniqueConstraint("question_id", "number", name="uq_bank_question_revision"),)


class BankTag(db.Model):
    __tablename__ = "bank_question_tags"
    revision_id: Mapped[str] = mapped_column(ForeignKey("bank_question_revisions.id"), primary_key=True)
    label: Mapped[str] = mapped_column(db.String(40), primary_key=True, index=True)


class QuestionOrigin(db.Model):
    """Source attribution only. The published question may differ from the referenced bank revision."""

    __tablename__ = "question_origins"
    question_id: Mapped[str] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    bank_revision_id: Mapped[str] = mapped_column(ForeignKey("bank_question_revisions.id"))


class AssemblyRun(db.Model):
    __tablename__ = "assembly_runs"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    draft_id: Mapped[str] = mapped_column(ForeignKey("homework_drafts.id"), unique=True)
    seed: Mapped[str]
    algorithm_version: Mapped[int]
    rules: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    selected_revision_ids: Mapped[list[str]] = mapped_column(db.JSON)
    created_at: Mapped[datetime]


class SpreadsheetImport(db.Model):
    __tablename__ = "spreadsheet_imports"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    class_id: Mapped[str | None] = mapped_column(ForeignKey("classes.id"))
    kind: Mapped[str]
    filename_hash: Mapped[str] = mapped_column(db.String(64))
    records: Mapped[list[dict[str, Any]] | dict[str, Any]] = mapped_column(db.JSON)
    issues: Mapped[list[dict[str, Any]]] = mapped_column(db.JSON)
    expires_at: Mapped[datetime] = mapped_column(index=True)
    committed_at: Mapped[datetime | None]
    result_id: Mapped[str | None]


class SpreadsheetExport(db.Model):
    __tablename__ = "spreadsheet_exports"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("background_jobs.id"), unique=True)
    filters: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)
    workbook: Mapped[bytes | None] = mapped_column(db.LargeBinary, deferred=True)


class ReviewNote(db.Model):
    __tablename__ = "student_review_notes"
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    answer_id: Mapped[str] = mapped_column(ForeignKey("answers.id"), primary_key=True)
    state: Mapped[str]
    review_count: Mapped[int]
    updated_at: Mapped[datetime]


class PracticeSet(db.Model):
    __tablename__ = "practice_sets"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str]
    snapshots: Mapped[list[dict[str, Any]]] = mapped_column(db.JSON)
    created_at: Mapped[datetime]


class PracticeAttempt(db.Model):
    __tablename__ = "practice_attempts"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    set_id: Mapped[str] = mapped_column(ForeignKey("practice_sets.id"), index=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    request_id: Mapped[str] = mapped_column(db.String(128))
    payload_hash: Mapped[str] = mapped_column(db.String(64))
    answers: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    marks: Mapped[dict[str, Any] | None] = mapped_column(db.JSON)
    submitted_at: Mapped[datetime]
    state: Mapped[str]
    error_code: Mapped[str | None]
    __table_args__ = (UniqueConstraint("set_id", "request_id", name="uq_practice_request"),)


class LiveQuiz(db.Model):
    __tablename__ = "live_quizzes"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str]
    state: Mapped[str]
    revision: Mapped[int]
    position: Mapped[int]
    duration_seconds: Mapped[int]
    allow_changes: Mapped[bool]
    created_at: Mapped[datetime]
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    __table_args__ = (
        CheckConstraint("state in ('LOBBY','ACTIVE','ENDED','CANCELLED')", name="ck_live_quiz_state"),
    )


class LiveTarget(db.Model):
    __tablename__ = "live_quiz_targets"
    quiz_id: Mapped[str] = mapped_column(ForeignKey("live_quizzes.id"), primary_key=True)
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.id"), primary_key=True)


class LiveParticipant(db.Model):
    __tablename__ = "live_participants"
    quiz_id: Mapped[str] = mapped_column(ForeignKey("live_quizzes.id"), primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    joined_at: Mapped[datetime | None]


class LiveRound(db.Model):
    __tablename__ = "live_rounds"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    quiz_id: Mapped[str] = mapped_column(ForeignKey("live_quizzes.id"))
    position: Mapped[int]
    question: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    rule: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    explanation: Mapped[str | None] = mapped_column(db.Text)
    explanation_format: Mapped[str | None] = mapped_column(db.String(8))
    projection_mode: Mapped[str] = mapped_column(default="hidden", server_default="hidden")
    state: Mapped[str]
    opens_at: Mapped[datetime | None]
    closes_at: Mapped[datetime | None]
    revealed_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("quiz_id", "position", name="uq_live_round_position"),
        CheckConstraint("state in ('READY','OPEN','CLOSED','REVEALED')", name="ck_live_round_state"),
    )


class LiveResponse(db.Model):
    __tablename__ = "live_responses"
    round_id: Mapped[str] = mapped_column(ForeignKey("live_rounds.id"), primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    answer: Mapped[Any] = mapped_column(db.JSON)
    request_id: Mapped[str] = mapped_column(db.String(128))
    payload_hash: Mapped[str] = mapped_column(db.String(64))
    revision: Mapped[int]
    received_at: Mapped[datetime]
    score_units: Mapped[int]


class AiConfiguration(db.Model):
    __tablename__ = "ai_configuration"
    id: Mapped[int] = mapped_column(primary_key=True)
    revision: Mapped[int]
    settings: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    credentials: Mapped[dict[str, str]] = mapped_column(db.JSON)


class AiMeter(db.Model):
    """Short-lived counters independent of prompts, conversation deletion and later price changes."""
    __tablename__ = "ai_meters"
    id: Mapped[str] = mapped_column(primary_key=True)
    day: Mapped[str] = mapped_column(db.String(10), index=True)
    owner_id: Mapped[str | None]
    profile_id: Mapped[str]
    model: Mapped[str]
    feature: Mapped[str]
    state: Mapped[str]
    calls: Mapped[int] = mapped_column(default=0)
    moderation: Mapped[int] = mapped_column(default=0)
    unmetered: Mapped[int] = mapped_column(default=0)
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    currency: Mapped[str]
    cost: Mapped[float] = mapped_column(default=0.0)
    __table_args__ = (Index("ix_ai_meter_quota", "profile_id", "day", "owner_id"),)


class AiConversation(db.Model):
    __tablename__ = "ai_conversations"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    context: Mapped[str]
    context_id: Mapped[str | None]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)


class AiRequest(db.Model):
    __tablename__ = "ai_requests"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("ai_conversations.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("background_jobs.id"))
    accepted_draft_id: Mapped[str | None] = mapped_column(ForeignKey("homework_drafts.id"))
    kind: Mapped[str]
    state: Mapped[str]
    request: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    result: Mapped[dict[str, Any] | None] = mapped_column(db.JSON)
    error_code: Mapped[str | None]
    model: Mapped[str]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)


class AiUsage(db.Model):
    __tablename__ = "ai_usage"
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    day: Mapped[str] = mapped_column(db.String(10), primary_key=True, index=True)
    requests: Mapped[int]


class McpFlow(db.Model):
    """Short-lived browser-bound OAuth request. No teacher until consent."""
    __tablename__ = "mcp_flows"
    id: Mapped[str] = mapped_column(primary_key=True)
    client_id: Mapped[str]
    name: Mapped[str]
    callback: Mapped[str]
    challenge: Mapped[str]
    scope: Mapped[str]
    state: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(index=True)


class McpGrant(db.Model):
    __tablename__ = "mcp_grants"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    version: Mapped[int]
    name: Mapped[str]
    audience: Mapped[str]
    scope: Mapped[str]
    tools: Mapped[list[str]] = mapped_column(db.JSON)
    full_access: Mapped[bool] = mapped_column(default=False, server_default=db.false())
    client_id: Mapped[str | None]
    callback: Mapped[str | None]
    challenge: Mapped[str | None]
    code_hash: Mapped[str | None] = mapped_column(unique=True)
    access_hash: Mapped[str | None] = mapped_column(unique=True)
    refresh_hash: Mapped[str | None]
    access_until: Mapped[datetime]
    expires_at: Mapped[datetime] = mapped_column(index=True)
    last_used: Mapped[datetime | None]


class McpPending(db.Model):
    __tablename__ = "mcp_pending"
    id: Mapped[str] = mapped_column(primary_key=True, default=identifier)
    grant_id: Mapped[str] = mapped_column(ForeignKey("mcp_grants.id", ondelete="CASCADE"), index=True)
    tool: Mapped[str]
    arguments: Mapped[dict[str, Any]] = mapped_column(db.JSON)
    receipt: Mapped[dict[str, Any] | None] = mapped_column(db.JSON(none_as_null=True))
    expires_at: Mapped[datetime] = mapped_column(index=True)
