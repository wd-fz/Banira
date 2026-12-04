"""Create independent live quizzes, rounds, rosters and responses.

Revision ID: ad705e8edc78
Revises: ca3eb1459a0e
"""

import sqlalchemy as sa
from alembic import op

revision = "ad705e8edc78"
down_revision = "ca3eb1459a0e"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "live_quizzes",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("allow_changes", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("ended_at", sa.DateTime()),
        sa.CheckConstraint("state in ('LOBBY','ACTIVE','ENDED','CANCELLED')", name="ck_live_quiz_state"),
    )
    op.create_index("ix_live_quizzes_owner_id", "live_quizzes", ["owner_id"])
    op.create_table(
        "live_quiz_targets",
        sa.Column("quiz_id", sa.String(), sa.ForeignKey("live_quizzes.id"), primary_key=True),
        sa.Column("class_id", sa.String(), sa.ForeignKey("classes.id"), primary_key=True),
    )
    op.create_table(
        "live_participants",
        sa.Column("quiz_id", sa.String(), sa.ForeignKey("live_quizzes.id"), primary_key=True),
        sa.Column("student_id", sa.String(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("joined_at", sa.DateTime()),
    )
    op.create_index("ix_live_participants_student_id", "live_participants", ["student_id"])
    op.create_table(
        "live_rounds",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("quiz_id", sa.String(), sa.ForeignKey("live_quizzes.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("question", sa.JSON(), nullable=False),
        sa.Column("rule", sa.JSON(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("opens_at", sa.DateTime()),
        sa.Column("closes_at", sa.DateTime()),
        sa.Column("revealed_at", sa.DateTime()),
        sa.UniqueConstraint("quiz_id", "position", name="uq_live_round_position"),
        sa.CheckConstraint("state in ('READY','OPEN','CLOSED','REVEALED')", name="ck_live_round_state"),
    )
    op.create_table(
        "live_responses",
        sa.Column("round_id", sa.String(), sa.ForeignKey("live_rounds.id"), primary_key=True),
        sa.Column("student_id", sa.String(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("answer", sa.JSON(), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("score_units", sa.Integer(), nullable=False),
    )


def downgrade():
    for table in ("live_responses", "live_rounds", "live_participants", "live_quiz_targets", "live_quizzes"):
        op.drop_table(table)
