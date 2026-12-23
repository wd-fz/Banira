"""Keep the authority to undo a teacher suspension separate from an administrator lock."""

import sqlalchemy as sa
from alembic import op

revision = "7ee521f01b86"
down_revision = "ab85239fd121"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_suspensions",
        sa.Column("student_id", sa.String(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("teacher_id", sa.String(), sa.ForeignKey("users.id"), nullable=False),
    )
    # Older versions allowed a second deactivate on an already disabled user.
    # An administrator's lock takes precedence until explicitly lifted by an admin.
    op.execute("""
        WITH events AS (
            SELECT target_id,
                max(CASE WHEN action = 'admin_deactivate' THEN created_at END) AS locked,
                max(CASE WHEN action = 'admin_reactivate' THEN created_at END) AS unlocked
            FROM audit_logs
            WHERE target_type = 'user' AND action IN ('admin_deactivate', 'admin_reactivate')
            GROUP BY target_id
        ), recoverable AS (
            SELECT a.target_id,
                coalesce(a.actor_id, json_extract(a.detail, '$.operations.teacherId')) AS teacher
            FROM audit_logs a LEFT JOIN events e ON e.target_id = a.target_id
            WHERE a.action = 'deactivate_student' AND a.target_type = 'user'
              AND (e.locked IS NULL OR e.locked < e.unlocked)
              AND (e.unlocked IS NULL OR a.created_at > e.unlocked)
        )
        INSERT INTO student_suspensions(student_id, teacher_id)
        SELECT id, created_by FROM users
        WHERE role = 'student' AND active = 0 AND created_by IS NOT NULL
          AND (id, created_by) IN (SELECT target_id, teacher FROM recoverable)
    """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM student_suspensions LIMIT 1")):
        raise RuntimeError("Restore a verified backup to preserve student suspension permissions.")
    op.drop_table("student_suspensions")
