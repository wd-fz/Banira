"""Only newly consented full teaching grants can run without per-action approval."""

import sqlalchemy as sa
from alembic import op

revision = "b9a43c5072ed"
down_revision = "961ad4026f3b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "mcp_grants", sa.Column("full_access", sa.Boolean, nullable=False, server_default=sa.false())
    )


def downgrade():
    op.drop_column("mcp_grants", "full_access")
