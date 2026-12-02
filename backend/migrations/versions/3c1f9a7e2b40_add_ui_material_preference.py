"""Add the iOS engine's material preference

Revision ID: 3c1f9a7e2b40
Revises: 7d8be5ad5b6f
Create Date: 2026-12-02 15:20:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "3c1f9a7e2b40"
down_revision = "7d8be5ad5b6f"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("user_preferences", schema=None) as batch_op:
        batch_op.add_column(sa.Column("ui_material", sa.String(), nullable=False, server_default="frost"))


def downgrade():
    with op.batch_alter_table("user_preferences", schema=None) as batch_op:
        batch_op.drop_column("ui_material")
