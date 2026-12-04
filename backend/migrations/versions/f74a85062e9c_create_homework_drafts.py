"""Add teachers' private native homework drafts.

Revision ID: f74a85062e9c
Revises: c6fb19c27e41
"""

import sqlalchemy as sa
from alembic import op

revision = "f74a85062e9c"
down_revision = "c6fb19c27e41"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "homework_drafts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("homework_id", sa.String(), sa.ForeignKey("homeworks.id")),
        sa.Column("base_version_id", sa.String(), sa.ForeignKey("homework_versions.id")),
        sa.Column("committed_version_id", sa.String(), sa.ForeignKey("homework_versions.id")),
        sa.Column("commit_request_id", sa.String(128)),
        sa.Column("document", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("archived_at", sa.DateTime()),
    )
    op.create_index(
        "ix_homework_drafts_owner_archived_updated", "homework_drafts", ["owner_id", "archived_at", "updated_at"]
    )


def downgrade():
    op.drop_table("homework_drafts")
