"""Record pending machine grading and the results of each generation.

Revision ID: 8a954b10c2f4
Revises: b83db23b15ed
"""

import sqlalchemy as sa
from alembic import op

revision = "8a954b10c2f4"
down_revision = "b83db23b15ed"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("submissions", sa.Column("judge_pending", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table(
        "judge_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("submission_id", sa.String(), sa.ForeignKey("submissions.id"), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("results", sa.JSON()),
        sa.UniqueConstraint("submission_id", "generation", name="uq_judge_generation"),
    )
    op.create_index("ix_judge_runs_submission_id", "judge_runs", ["submission_id"])


def downgrade():
    op.drop_table("judge_runs")
    op.drop_column("submissions", "judge_pending")
