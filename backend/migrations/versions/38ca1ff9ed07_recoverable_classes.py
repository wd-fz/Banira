"""Keep deleted classes and their rosters available for recovery."""

import sqlalchemy as sa
from alembic import op

revision = "38ca1ff9ed07"
down_revision = "b54c3e218ad7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("classes", sa.Column("deleted_at", sa.DateTime(), nullable=True))


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM classes WHERE deleted_at IS NOT NULL LIMIT 1")):
        raise RuntimeError("Recover deleted classes before downgrading or restore a pre-upgrade backup.")
    op.drop_column("classes", "deleted_at")
