"""Allow explicit administrator accounts and store reviewed system settings.

Revision ID: c4348e57b1df
Revises: 64b37c981fa2
"""

import sqlalchemy as sa
from alembic import op

revision = "c4348e57b1df"
down_revision = "64b37c981fa2"
branch_labels = None
depends_on = None


def change_roles(roles):
    def rebuild():
        with op.batch_alter_table("users") as table:
            table.drop_constraint("ck_user_role", type_="check")
            table.create_check_constraint("ck_user_role", f"role in ({roles})")

    connection = op.get_bind()
    if connection.dialect.name != "sqlite":
        rebuild()
        return
    # SQLite cannot replace a table with live foreign keys during batch mode.
    # The exclusive migration transaction verifies all references before committing.
    with op.get_context().autocommit_block():
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            rebuild()
            if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise RuntimeError("User role migration would break a foreign key")
            connection.exec_driver_sql("COMMIT")
        except Exception:
            connection.exec_driver_sql("ROLLBACK")
            raise
        finally:
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")


def upgrade():
    change_roles("'teacher','student','admin'")
    op.add_column("audit_logs", sa.Column("detail", sa.JSON()))
    op.create_table(
        "system_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM users WHERE role = 'admin'")):
        raise RuntimeError("Restore the pre-upgrade backup to roll back after creating administrators")
    change_roles("'teacher','student'")
    op.drop_table("system_settings")
    op.drop_column("audit_logs", "detail")
