"""Add private, immutable question bank revisions and assembly provenance.

Revision ID: b83db23b15ed
Revises: f74a85062e9c
"""

import sqlalchemy as sa
from alembic import op

revision = "b83db23b15ed"
down_revision = "f74a85062e9c"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("homework_drafts", sa.Column("bank_origins", sa.JSON()))
    op.create_table(
        "bank_questions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("archived_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_bank_questions_owner_id", "bank_questions", ["owner_id"])
    op.create_table(
        "bank_question_revisions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("question_id", sa.String(), sa.ForeignKey("bank_questions.id"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("difficulty", sa.Integer(), nullable=False),
        sa.Column("chapter", sa.String(), nullable=False),
        sa.Column("content_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("question_id", "number", name="uq_bank_question_revision"),
    )
    op.create_table(
        "bank_question_tags",
        sa.Column("revision_id", sa.String(), sa.ForeignKey("bank_question_revisions.id"), primary_key=True),
        sa.Column("label", sa.String(40), primary_key=True),
    )
    op.create_index("ix_bank_question_tags_label", "bank_question_tags", ["label"])
    op.create_table(
        "question_origins",
        sa.Column("question_id", sa.String(), sa.ForeignKey("questions.id"), primary_key=True),
        sa.Column("bank_revision_id", sa.String(), sa.ForeignKey("bank_question_revisions.id"), nullable=False),
    )
    op.create_table(
        "assembly_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("draft_id", sa.String(), sa.ForeignKey("homework_drafts.id"), nullable=False, unique=True),
        sa.Column("seed", sa.String(), nullable=False),
        sa.Column("algorithm_version", sa.Integer(), nullable=False),
        sa.Column("rules", sa.JSON(), nullable=False),
        sa.Column("selected_revision_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_assembly_runs_owner_id", "assembly_runs", ["owner_id"])


def downgrade():
    for table in ("assembly_runs", "question_origins", "bank_question_tags", "bank_question_revisions", "bank_questions"):
        op.drop_table(table)
    op.drop_column("homework_drafts", "bank_origins")
