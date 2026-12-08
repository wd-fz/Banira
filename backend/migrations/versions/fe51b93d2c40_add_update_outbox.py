"""Add the durable system update outbox."""

import sqlalchemy as sa
from alembic import op

revision = "fe51b93d2c40"
down_revision = "92530ab46fa1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "update_outbox",
        sa.Column("request_id", sa.String(32), primary_key=True),
        sa.Column("action", sa.String(8), primary_key=True),
        sa.Column("envelope", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime()),
        sa.Column("error_code", sa.String(40)),
    )
    op.create_index("ix_update_outbox_created_at", "update_outbox", ["created_at"])
    op.create_index("ix_update_outbox_acknowledged_at", "update_outbox", ["acknowledged_at"])


def downgrade():
    op.drop_table("update_outbox")
