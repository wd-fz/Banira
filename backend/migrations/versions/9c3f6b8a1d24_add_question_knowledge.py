"""Tag questions with knowledge points

Revision ID: 9c3f6b8a1d24
Revises: 8e4a1c6d2f57
Create Date: 2026-12-03 07:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "9c3f6b8a1d24"
down_revision = "8e4a1c6d2f57"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("questions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("knowledge", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("questions", schema=None) as batch_op:
        batch_op.drop_column("knowledge")
