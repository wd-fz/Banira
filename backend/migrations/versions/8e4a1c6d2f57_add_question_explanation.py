"""Keep the teacher's explanation of each question

Revision ID: 8e4a1c6d2f57
Revises: 5b2e8d41c7a9
Create Date: 2026-12-03 06:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "8e4a1c6d2f57"
down_revision = "5b2e8d41c7a9"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("questions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("explanation", sa.String(), nullable=True))


def downgrade():
    with op.batch_alter_table("questions", schema=None) as batch_op:
        batch_op.drop_column("explanation")
