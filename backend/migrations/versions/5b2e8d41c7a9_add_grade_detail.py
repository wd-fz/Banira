"""Keep how a programming answer was scored

Revision ID: 5b2e8d41c7a9
Revises: 3c1f9a7e2b40
Create Date: 2026-12-03 04:10:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "5b2e8d41c7a9"
down_revision = "3c1f9a7e2b40"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("grades", schema=None) as batch_op:
        batch_op.add_column(sa.Column("detail", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("grades", schema=None) as batch_op:
        batch_op.drop_column("detail")
