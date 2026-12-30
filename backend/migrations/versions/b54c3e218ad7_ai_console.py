"""School-managed model profiles, independent metering and overall feedback."""

import sqlalchemy as sa
from alembic import op

revision = "b54c3e218ad7"
down_revision = "21bfa3819e02"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_configuration",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("credentials", sa.JSON(), nullable=False),
    )
    op.create_table(
        "ai_meters",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("day", sa.String(10), nullable=False),
        sa.Column("owner_id", sa.String()),
        *(sa.Column(name, sa.String(), nullable=False)
          for name in ("profile_id", "model", "feature", "state", "currency")),
        *(sa.Column(name, sa.Integer(), nullable=False)
          for name in ("calls", "moderation", "unmetered", "input_tokens", "output_tokens")),
        sa.Column("cost", sa.Float(), nullable=False),
    )
    op.create_index("ix_ai_meters_day", "ai_meters", ["day"])
    op.create_index("ix_ai_meter_quota", "ai_meters", ["profile_id", "day", "owner_id"])
    op.add_column("submissions", sa.Column("teacher_comment", sa.String(), nullable=False, server_default=""))


def downgrade():
    db = op.get_bind()
    if (db.scalar(sa.text("SELECT 1 FROM submissions WHERE teacher_comment != '' LIMIT 1"))
            or db.scalar(sa.text("SELECT 1 FROM ai_configuration LIMIT 1"))
            or db.scalar(sa.text("SELECT 1 FROM ai_meters LIMIT 1"))):
        raise RuntimeError("Downgrade would lose AI configuration, metering or teacher comments. Restore a pre-upgrade backup.")
    op.drop_column("submissions", "teacher_comment")
    op.drop_table("ai_meters")
    op.drop_table("ai_configuration")
