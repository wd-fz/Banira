"""Persist short-lived preview data for reviewed spreadsheet imports.

Revision ID: 64b37c981fa2
Revises: bb3917cb55ad
"""

import sqlalchemy as sa
from alembic import op

revision = "64b37c981fa2"
down_revision = "bb3917cb55ad"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "spreadsheet_imports",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("class_id", sa.String(), sa.ForeignKey("classes.id")),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("filename_hash", sa.String(64), nullable=False),
        sa.Column("records", sa.JSON(), nullable=False),
        sa.Column("issues", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("committed_at", sa.DateTime()),
        sa.Column("result_id", sa.String()),
    )
    op.create_index("ix_spreadsheet_imports_owner_id", "spreadsheet_imports", ["owner_id"])
    op.create_index("ix_spreadsheet_imports_expires_at", "spreadsheet_imports", ["expires_at"])


def downgrade():
    op.drop_table("spreadsheet_imports")
