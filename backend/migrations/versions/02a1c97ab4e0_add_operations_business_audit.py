"""Record independent Operations identities without assigning them a business account."""

import sqlalchemy as sa
from alembic import op

revision = "02a1c97ab4e0"
down_revision = "fe51b93d2c40"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "operations_business_audit",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("actor_id", sa.String(), nullable=False),
        sa.Column("teacher_id", sa.String(), nullable=True),
        sa.Column("method", sa.String(), nullable=False),
        sa.Column("capability", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.Integer(), nullable=True),
    )
    op.create_index("ix_operations_business_audit_actor_id", "operations_business_audit", ["actor_id"])
    op.create_index("ix_operations_business_audit_created_at", "operations_business_audit", ["created_at"])
    for table in ("grading_logs", "assignment_supplements"):
        with op.batch_alter_table(table) as batch:
            batch.alter_column("actor_id", existing_type=sa.String(), nullable=True)
            batch.add_column(sa.Column("ops_actor_id", sa.String(), nullable=True))
    op.add_column("grades", sa.Column("ops_grader_id", sa.String(), nullable=True))


def downgrade():
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT 1 FROM operations_business_audit LIMIT 1")).first():
        raise RuntimeError("Restore the previous release from a verified backup to preserve Operations audit history.")
    op.drop_column("grades", "ops_grader_id")
    for table in ("grading_logs", "assignment_supplements"):
        with op.batch_alter_table(table) as batch:
            batch.drop_column("ops_actor_id")
            batch.alter_column("actor_id", existing_type=sa.String(), nullable=False)
    op.drop_table("operations_business_audit")
