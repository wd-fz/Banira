"""Store explicit HWF v2 text formats.

Revision ID: c6fb19c27e41
Revises: 24b174a75db3
"""

import sqlalchemy as sa
from alembic import op

revision = "c6fb19c27e41"
down_revision = "24b174a75db3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("homework_versions", sa.Column("description_format", sa.String(8)))
    op.add_column("questions", sa.Column("explanation_format", sa.String(8)))


def downgrade():
    op.drop_column("questions", "explanation_format")
    op.drop_column("homework_versions", "description_format")
