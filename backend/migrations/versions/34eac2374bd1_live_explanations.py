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
    if op.get_bind().scalar(sa.text(
        "SELECT 1 FROM live_rounds WHERE explanation IS NOT NULL OR projection_mode != 'hidden' LIMIT 1"
    )):
        raise RuntimeError("Restore a verified backup to preserve classroom explanations and projection settings.")
    for column in ("projection_mode", "explanation_format", "explanation"):
        op.drop_column("live_rounds", column)
