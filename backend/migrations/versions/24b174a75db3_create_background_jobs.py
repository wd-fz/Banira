"""Create the durable background job queue.

Revision ID: 24b174a75db3
Revises: 9c3f6b8a1d24
"""

import sqlalchemy as sa
from alembic import op

revision = "24b174a75db3"
down_revision = "9c3f6b8a1d24"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "background_jobs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("dedupe_key", sa.String(120), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("available_at", sa.DateTime(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("lease_token", sa.String(32)),
        sa.Column("lease_until", sa.DateTime()),
        sa.Column("last_error_code", sa.String(40)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("kind", "dedupe_key", name="uq_background_job_dedupe"),
        sa.CheckConstraint(
            "state in ('QUEUED','RUNNING','SUCCEEDED','FAILED','CANCELLED')",
            name="ck_background_job_state",
        ),
        sa.CheckConstraint(
            "attempts >= 0 and max_attempts between 1 and 10 and attempts <= max_attempts",
            name="ck_background_job_attempts",
        ),
        sa.CheckConstraint(
            "(state = 'RUNNING' and lease_token is not null and lease_until is not null) or "
            "(state <> 'RUNNING' and lease_token is null and lease_until is null)",
            name="ck_background_job_lease",
        ),
    )
    op.create_index(
        "ix_background_jobs_kind_state_available", "background_jobs", ["kind", "state", "available_at"]
    )
    op.create_index("ix_background_jobs_state_lease", "background_jobs", ["state", "lease_until"])


def downgrade():
    op.drop_table("background_jobs")
