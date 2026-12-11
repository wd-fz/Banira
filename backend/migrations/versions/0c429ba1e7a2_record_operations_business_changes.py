"""Retain a bounded record of state changes made through Operations."""

import sqlalchemy as sa
from alembic import op

revision = "0c429ba1e7a2"
down_revision = "02a1c97ab4e0"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("operations_business_audit", sa.Column("changes", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("operations_business_audit", "changes")
