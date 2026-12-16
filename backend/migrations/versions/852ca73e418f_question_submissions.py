"""Optional assignment deadlines and immutable answers in unfinished attempts."""

import sqlalchemy as sa
from alembic import op

revision = "852ca73e418f"
down_revision = "0c429ba1e7a2"
branch_labels = None
depends_on = None


def upgrade():
    # Neither deadline column is indexed. Keep parent tables and their foreign keys
    # in place when migrating a populated SQLite database.
    for table in ("assignments", "scheduled_publications"):
        op.add_column(table, sa.Column("optional_deadline", sa.DateTime(), nullable=True))
        op.execute(f"UPDATE {table} SET optional_deadline = deadline_at")
        op.execute(f"ALTER TABLE {table} DROP COLUMN deadline_at")
        op.execute(f"ALTER TABLE {table} RENAME COLUMN optional_deadline TO deadline_at")
    op.add_column("drafts", sa.Column("confirmed", sa.JSON(), nullable=False, server_default="{}"))


def downgrade():
    connection = op.get_bind()
    if connection.execute(sa.text(
        "SELECT 1 FROM drafts WHERE confirmed <> '{}' UNION ALL "
        "SELECT 1 FROM assignments WHERE deadline_at IS NULL UNION ALL "
        "SELECT 1 FROM scheduled_publications WHERE deadline_at IS NULL LIMIT 1"
    )).first():
        raise RuntimeError("Restore a verified backup to preserve confirmed answers and open deadlines.")
    op.drop_column("drafts", "confirmed")
    for table in ("assignments", "scheduled_publications"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN required_deadline DATETIME NOT NULL DEFAULT '1970-01-01'")
        op.execute(f"UPDATE {table} SET required_deadline = deadline_at")
        op.execute(f"ALTER TABLE {table} DROP COLUMN deadline_at")
        op.execute(f"ALTER TABLE {table} RENAME COLUMN required_deadline TO deadline_at")
