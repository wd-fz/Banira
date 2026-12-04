"""Add temporary teacher export snapshots.

Revision ID: f6b52cc025b0
Revises: e3f65bb4c62e
"""

import sqlalchemy as sa
from alembic import op

revision = "f6b52cc025b0"
down_revision = "e3f65bb4c62e"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "spreadsheet_exports",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("owner_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("job_id", sa.String(), sa.ForeignKey("background_jobs.id"), nullable=False, unique=True),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("workbook", sa.LargeBinary()),
    )
    for field in ("owner_id", "expires_at"):
        op.create_index(f"ix_spreadsheet_exports_{field}", "spreadsheet_exports", [field])


def downgrade():
    op.drop_table("spreadsheet_exports")
