"""Add expiring AI jobs, learning sessions and aggregate quotas.

Revision ID: e3f65bb4c62e
Revises: ad705e8edc78
"""

import sqlalchemy as sa
from alembic import op

revision = "e3f65bb4c62e"
down_revision = "ad705e8edc78"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("user_preferences",
                  sa.Column("ai_learning_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("context", sa.String(), nullable=False),
        sa.Column("context_id", sa.String()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    for field in ("owner_id", "expires_at"):
        op.create_index(f"ix_ai_conversations_{field}", "ai_conversations", [field])
    op.create_table(
        "ai_requests",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("conversation_id", sa.String(), sa.ForeignKey("ai_conversations.id")),
        sa.Column("job_id", sa.String(), sa.ForeignKey("background_jobs.id")),
        sa.Column("accepted_draft_id", sa.String(), sa.ForeignKey("homework_drafts.id")),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON()),
        sa.Column("error_code", sa.String()),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    for field in ("owner_id", "conversation_id", "expires_at"):
        op.create_index(f"ix_ai_requests_{field}", "ai_requests", [field])
    op.create_table(
        "ai_usage",
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False),
    )
    op.create_index("ix_ai_usage_day", "ai_usage", ["day"])


def downgrade():
    for table in ("ai_usage", "ai_requests", "ai_conversations"):
        op.drop_table(table)
    op.drop_column("user_preferences", "ai_learning_enabled")
