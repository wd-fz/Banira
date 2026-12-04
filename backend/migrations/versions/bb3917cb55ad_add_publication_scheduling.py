"""Schedule publication and record supplemental recipients.

Revision ID: bb3917cb55ad
Revises: 8a954b10c2f4
"""

import sqlalchemy as sa
from alembic import op

revision = "bb3917cb55ad"
down_revision = "8a954b10c2f4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("assignments", sa.Column("solutions_released_at", sa.DateTime()))
    connection = op.get_bind()
    # Existing audit rows do not capture the previous deadline. Treat extended
    # assignments conservatively when deciding whether they can be supplemented.
    utc_now = "CURRENT_TIMESTAMP AT TIME ZONE 'UTC'" if connection.dialect.name == "postgresql" else "CURRENT_TIMESTAMP"
    connection.execute(sa.text(
        "UPDATE assignments SET solutions_released_at = deadline_at "
        f"WHERE deadline_at <= {utc_now} OR EXISTS ("
        "SELECT 1 FROM audit_logs WHERE action = 'extend_deadline' AND target_type = 'assignment' "
        "AND target_id = assignments.id)"
    ))
    op.create_table(
        "assignment_supplements",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("assignment_id", sa.String(), sa.ForeignKey("assignments.id"), nullable=False),
        sa.Column("actor_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("recipients", sa.JSON(), nullable=False),
        sa.Column("previous_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("assignment_id", "request_id", name="uq_supplement_request"),
    )
    op.create_index("ix_assignment_supplements_assignment_id", "assignment_supplements", ["assignment_id"])
    op.create_table(
        "scheduled_publications",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version_id", sa.String(), sa.ForeignKey("homework_versions.id"), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("class_ids", sa.JSON(), nullable=False),
        sa.Column("release_at", sa.DateTime(), nullable=False),
        sa.Column("deadline_at", sa.DateTime(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("assignment_id", sa.String(), sa.ForeignKey("assignments.id"), unique=True),
        sa.Column("job_id", sa.String(), sa.ForeignKey("background_jobs.id")),
        sa.Column("dispatch_id", sa.String()),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("last_error_code", sa.String()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("state in ('SCHEDULED','PUBLISHED','CANCELLED','FAILED')", name="ck_schedule_state"),
    )
    op.create_index("ix_scheduled_publications_owner_id", "scheduled_publications", ["owner_id"])


def downgrade():
    op.drop_table("scheduled_publications")
    op.drop_table("assignment_supplements")
    op.drop_column("assignments", "solutions_released_at")
