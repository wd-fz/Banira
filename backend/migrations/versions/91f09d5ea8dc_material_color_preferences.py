"""Migrate the retired engine and add per-account Material color settings."""

import sqlalchemy as sa
from alembic import op

revision = "91f09d5ea8dc"
down_revision = "38ca1ff9ed07"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE user_preferences SET ui_engine = 'md3e' WHERE ui_engine = 'konsta'")
    for column in (
        sa.Column("color_style", sa.String(), nullable=False, server_default="tonalSpot"),
        sa.Column("color_spec", sa.String(), nullable=False, server_default="2025"),
        sa.Column("contrast", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pure_black", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("miuix_monet", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("font_scale", sa.Integer(), nullable=False, server_default="100"),
    ):
        op.add_column("user_preferences", column)


def downgrade():
    # Previous clients can only save the three named accents.
    op.execute("UPDATE user_preferences SET accent = 'violet' WHERE accent LIKE '#%'")
    for name in ("font_scale", "miuix_monet", "pure_black", "contrast", "color_spec", "color_style"):
        op.drop_column("user_preferences", name)
