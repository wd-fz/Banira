"""Apply the idle deadline to existing classroom sessions without extending any login."""

from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from alembic import op

revision = "4c67f33ab0e8"
down_revision = "91f09d5ea8dc"
branch_labels = None
depends_on = None


def upgrade():
    deadline = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=5)
    op.get_bind().execute(sa.text("""
        UPDATE auth_sessions SET expires_at = :deadline
        WHERE revoked_at IS NULL AND expires_at > :deadline
          AND user_id IN (SELECT id FROM users WHERE role = 'student')
    """).bindparams(sa.bindparam("deadline", type_=sa.DateTime())), {"deadline": deadline})


def downgrade():
    # The earlier release expects at most 12 hours. Do not resurrect shortened sessions.
    op.execute("""
        UPDATE auth_sessions SET expires_at = datetime(created_at, '+12 hours')
        WHERE expires_at > datetime(created_at, '+12 hours')
          AND user_id IN (SELECT id FROM users WHERE role = 'teacher')
    """)
