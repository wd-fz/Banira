"""Freeze explanations privately and keep projection visibility per round."""

import sqlalchemy as sa
from alembic import op

revision = "34eac2374bd1"
down_revision = "7ee521f01b86"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("live_rounds", sa.Column("explanation", sa.Text()))
    op.add_column("live_rounds", sa.Column("explanation_format", sa.String(8)))
    op.add_column("live_rounds", sa.Column("projection_mode", sa.String(), nullable=False, server_default="hidden"))


def downgrade():
    for column in ("projection_mode", "explanation_format", "explanation"):
        op.drop_column("live_rounds", column)
