"""Create private review notes, independent practice sets and attempts.

Revision ID: ca3eb1459a0e
Revises: c4348e57b1df
"""

import sqlalchemy as sa
from alembic import op

revision = "ca3eb1459a0e"
down_revision = "c4348e57b1df"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_review_notes",
        sa.Column("student_id", sa.String(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("answer_id", sa.String(), sa.ForeignKey("answers.id"), primary_key=True),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("review_count", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "practice_sets",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("student_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("snapshots", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_practice_sets_student_id", "practice_sets", ["student_id"])
    op.create_table(
        "practice_attempts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("set_id", sa.String(), sa.ForeignKey("practice_sets.id"), nullable=False),
        sa.Column("student_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("answers", sa.JSON(), nullable=False),
        sa.Column("marks", sa.JSON()),
        sa.Column("submitted_at", sa.DateTime(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("error_code", sa.String()),
        sa.UniqueConstraint("set_id", "request_id", name="uq_practice_request"),
    )
    op.create_index("ix_practice_attempts_set_id", "practice_attempts", ["set_id"])
    op.create_index("ix_practice_attempts_student_id", "practice_attempts", ["student_id"])


def downgrade():
    op.drop_table("practice_attempts")
    op.drop_table("practice_sets")
    op.drop_table("student_review_notes")
