"""Resolve pending equivalent spellings from stored test evidence without running code."""

import json

import sqlalchemy as sa
from alembic import op

revision = "21bfa3819e02"
down_revision = "8f0bdc69e4af"
branch_labels = None
depends_on = None


def passed(detail, count):
    checks = detail.get("tests") or []
    if (
        not count or len(checks) != count or not detail.get("equivalent") or detail.get("unavailable")
        or not all(check.get("passed") is True for check in checks)
    ):
        return False
    detail.pop("equivalent")
    detail.pop("suggestedUnits", None)
    return True


def upgrade():
    db = op.get_bind()
    changed = set()
    grades = db.execute(sa.text("""
        SELECT a.submission_id, g.answer_id, g.detail, q.max_units, json_array_length(k.rule, '$.tests')
        FROM grades g JOIN answers a ON a.id = g.answer_id
        JOIN questions q ON q.id = a.question_id JOIN answer_keys k ON k.question_id = q.id
        WHERE q.kind = 'programming' AND g.units IS NULL AND g.grader_id IS NULL AND g.ops_grader_id IS NULL
          AND json_extract(g.detail, '$.equivalent') = 1
    """))
    for submission_id, answer_id, raw, maximum, count in grades:
        detail = json.loads(raw)
        if passed(detail, count):
            db.execute(sa.text("""
                UPDATE grades SET units = :maximum, detail = :detail, revision = revision + 1,
                    graded_at = CURRENT_TIMESTAMP WHERE answer_id = :answer
            """), {"maximum": maximum, "detail": json.dumps(detail), "answer": answer_id})
            changed.add(submission_id)

    for submission_id in changed:
        objective, total = db.execute(sa.text("""
            SELECT sum(CASE WHEN q.kind IN ('short_answer', 'essay') THEN 0 ELSE coalesce(g.units, 0) END),
                   CASE WHEN count(g.units) = count(*) THEN sum(g.units) END
            FROM answers a JOIN questions q ON q.id = a.question_id
            LEFT JOIN grades g ON g.answer_id = a.id WHERE a.submission_id = :sid
        """), {"sid": submission_id}).one()
        db.execute(sa.text("""
            UPDATE submissions SET objective_units = :objective, total_units = :total,
                status = :status, revision = revision + 1 WHERE id = :sid
        """), {"sid": submission_id, "objective": objective, "total": total,
               "status": "PENDING_REVIEW" if total is None else "GRADED"})

    # A locked question can still be in a draft when the student has not handed in the whole paper.
    drafts = db.execute(sa.text("""
        SELECT d.assignment_id, d.student_id, d.confirmed, a.version_id
        FROM drafts d JOIN assignments a ON a.id = d.assignment_id
        WHERE EXISTS (SELECT 1 FROM json_each(d.confirmed) c
                      WHERE c.type = 'object' AND json_extract(c.value, '$.mark[1].equivalent') = 1)
    """))
    for assignment, student, raw, version in drafts:
        confirmed = json.loads(raw)
        updated = False
        for key, maximum, count in db.execute(sa.text("""
            SELECT q.key, q.max_units, json_array_length(k.rule, '$.tests')
            FROM questions q JOIN answer_keys k ON k.question_id = q.id
            WHERE q.version_id = :version AND q.kind = 'programming'
        """), {"version": version}):
            entry = confirmed.get(key)
            mark = entry.get("mark") if isinstance(entry, dict) else None
            if mark and mark[0] is None and mark[1] and passed(mark[1], count):
                mark[0] = maximum
                updated = True
        if updated:
            db.execute(sa.text("""
                UPDATE drafts SET confirmed = :confirmed
                WHERE assignment_id = :assignment AND student_id = :student
            """), {"confirmed": json.dumps(confirmed), "assignment": assignment, "student": student})


def downgrade():
    # These are valid, final grades for older versions too. Never revoke awarded points.
    pass
