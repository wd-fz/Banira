"""Keep published work and its answers available for restoration."""

import sqlalchemy as sa
from alembic import op

revision = "8f0bdc69e4af"
down_revision = "34eac2374bd1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("assignments", sa.Column("deleted_at", sa.DateTime()))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM assignments WHERE deleted_at IS NOT NULL LIMIT 1")):
        raise RuntimeError("Restore deleted assignments before downgrading to avoid revealing hidden work.")
    op.drop_column("assignments", "deleted_at")
