"""Remove the retired iOS material preference.

Revision ID: 92530ab46fa1
Revises: f6b52cc025b0
"""

import sqlalchemy as sa
from alembic import op

revision = "92530ab46fa1"
down_revision = "f6b52cc025b0"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("user_preferences") as batch_op:
        batch_op.drop_column("ui_material")


def downgrade():
    with op.batch_alter_table("user_preferences") as batch_op:
        batch_op.add_column(sa.Column("ui_material", sa.String(), nullable=False, server_default="frost"))
