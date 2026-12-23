"""Freeze solution timing at publication and retain scores before a retry."""

import sqlalchemy as sa
from alembic import op

revision = "ab85239fd121"
down_revision = "b9a43c5072ed"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("assignments", "scheduled_publications"):
        op.add_column(name, sa.Column("solution_policy", sa.String(), nullable=False, server_default="question"))
        op.add_column(name, sa.Column("allow_retry", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("assignments", sa.Column("stopped_at", sa.DateTime()))
    op.add_column("assignments", sa.Column("withdrawn_at", sa.DateTime()))
    op.add_column("assignments", sa.Column("hide_unstarted", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("drafts", sa.Column("first_attempts", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("answers", sa.Column("first_units", sa.Integer()))


def downgrade():
    # An older server would reopen withdrawn work or reveal withheld solutions.
    db = op.get_bind()
    for table, condition in [
        ("assignments", "stopped_at IS NOT NULL OR withdrawn_at IS NOT NULL"),
        ("assignments", "solution_policy != 'question' OR allow_retry"),
        ("scheduled_publications", "solution_policy != 'question' OR allow_retry"),
        ("drafts", "first_attempts != '{}' OR confirmed != '{}'"),
        ("answers", "first_units IS NOT NULL"),
    ]:
        if db.scalar(sa.text(f"SELECT 1 FROM {table} WHERE {condition} LIMIT 1")):
            raise RuntimeError("Restore a backup to avoid losing published rules or locked answers.")
    op.drop_column("answers", "first_units")
    op.drop_column("drafts", "first_attempts")
    for column in ("stopped_at", "withdrawn_at", "hide_unstarted"):
        op.drop_column("assignments", column)
    for name in ("assignments", "scheduled_publications"):
        op.drop_column(name, "solution_policy")
        op.drop_column(name, "allow_retry")
