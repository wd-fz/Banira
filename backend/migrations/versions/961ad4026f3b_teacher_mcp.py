"""Teacher MCP authorizations and pending approvals."""

import sqlalchemy as sa
from alembic import op

revision = "961ad4026f3b"
down_revision = "852ca73e418f"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "mcp_flows",
        sa.Column("id", sa.String, primary_key=True),
        *(
            sa.Column(key, sa.String, nullable=False)
            for key in ("client_id", "name", "callback", "challenge", "scope", "state")
        ),
        sa.Column("expires_at", sa.DateTime, nullable=False, index=True),
    )
    op.create_table(
        "mcp_grants",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("owner_id", sa.String, sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("version", sa.Integer, nullable=False),
        *(sa.Column(key, sa.String, nullable=False) for key in ("name", "audience", "scope")),
        sa.Column("tools", sa.JSON, nullable=False),
        *(sa.Column(key, sa.String) for key in ("client_id", "callback", "challenge", "refresh_hash")),
        sa.Column("code_hash", sa.String, unique=True),
        sa.Column("access_hash", sa.String, unique=True),
        sa.Column("access_until", sa.DateTime, nullable=False),
        sa.Column("expires_at", sa.DateTime, nullable=False, index=True),
        sa.Column("last_used", sa.DateTime),
    )
    op.create_table(
        "mcp_pending",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column(
            "grant_id",
            sa.String,
            sa.ForeignKey("mcp_grants.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("tool", sa.String, nullable=False),
        sa.Column("arguments", sa.JSON, nullable=False),
        sa.Column("receipt", sa.JSON),
        sa.Column("expires_at", sa.DateTime, nullable=False, index=True),
    )


def downgrade():
    op.drop_table("mcp_pending")
    op.drop_table("mcp_grants")
    op.drop_table("mcp_flows")
