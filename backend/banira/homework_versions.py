"""Create immutable homework versions inside an existing transaction."""

from sqlalchemy import func, select, text

from .common import now
from .hwf import knowledge_points
from .models import AnswerKey, Asset, Homework, Question, QuestionOrigin, Version, db, identifier
from .scoring import public_question


def knowledge_suggestions(owner):
    # Only inspect this teacher's material. Unfinished drafts can contain invalid
    # fields, so never parse arbitrary string values as nested JSON.
    rows = db.session.scalars(text("""
        WITH recent AS (
            SELECT document FROM homework_drafts
            WHERE owner_id = :owner AND archived_at IS NULL AND committed_version_id IS NULL
            ORDER BY updated_at DESC, id LIMIT 50
        ), labels(label) AS (
            SELECT tag.label FROM bank_questions b
              JOIN bank_question_revisions r ON r.question_id = b.id AND r.number = b.revision_number
              JOIN bank_question_tags tag ON tag.revision_id = r.id
              WHERE b.owner_id = :owner AND b.archived_at IS NULL
            UNION ALL
            SELECT k.value FROM homeworks h
              JOIN homework_versions v ON v.homework_id = h.id
              JOIN questions q ON q.version_id = v.id, json_each(q.knowledge) k
              WHERE h.owner_id = :owner AND h.archived_at IS NULL AND k.type = 'text'
            UNION ALL
            SELECT k.value FROM recent d, json_each(d.document, '$.questions') q,
              json_each(q.value, '$.knowledgePoints') k
              WHERE json_type(q.value, '$.knowledgePoints') = 'array' AND k.type = 'text'
        )
        SELECT trim(label) AS name FROM labels
        WHERE length(trim(label)) BETWEEN 1 AND 40
        GROUP BY name COLLATE NOCASE ORDER BY count(*) DESC, name LIMIT 200
    """), {"owner": owner})
    return list(rows)


def add_version(package, owner_id, homework=None, *, origins=None):
    created = now()
    if homework is None:
        homework = Homework(id=identifier(), owner_id=owner_id, title=package.title, updated_at=created)
        db.session.add(homework)
        db.session.flush()
    number = (
        db.session.scalar(select(func.max(Version.number)).where(Version.homework_id == homework.id))
        or 0
    ) + 1
    version = Version(
        id=identifier(),
        homework_id=homework.id,
        number=number,
        renderer=package.renderer,
        schema_version=package.schema_version,
        title=package.title,
        description=package.description,
        description_format=package.description_format,
        content_hash=package.content_hash(),
        entry=package.entry,
        created_at=created,
    )
    db.session.add(version)
    homework.updated_at = created
    db.session.flush()
    rules = []
    for position, definition in enumerate(package.questions):
        question = Question(
            id=identifier(),
            version_id=version.id,
            key=definition["id"],
            kind=definition["type"],
            position=position,
            public={
                key: definition[key]
                for key in ("content", "contentFormat", "options", "blanks", "code", "samples", "language", "starterCode", "ignoreInputPrompts")
                if key in definition
            },
            max_units=definition["maxScoreUnits"],
            explanation=(definition.get("explanation") or "").strip() or None,
            explanation_format=definition.get("explanationFormat"),
            knowledge=knowledge_points(definition.get("knowledgePoints")) or None,
        )
        db.session.add(question)
        if "grading" in definition:
            rules.append(AnswerKey(question_id=question.id, rule=definition["grading"]))
    db.session.flush()
    db.session.add_all(rules)
    if origins:
        for question in db.session.scalars(select(Question).where(Question.version_id == version.id)):
            if question.key in origins:
                db.session.add(QuestionOrigin(question_id=question.id, bank_revision_id=origins[question.key]))
    db.session.add_all(
        Asset(
            version_id=version.id,
            path=item["path"],
            size=item["size"],
            sha256=item["sha256"],
            content_type=item["contentType"],
        )
        for item in package.assets
    )
    return version


def version_document(version):
    rows = db.session.execute(
        select(Question, AnswerKey.rule)
        .outerjoin(AnswerKey, AnswerKey.question_id == Question.id)
        .where(Question.version_id == version.id)
        .order_by(Question.position)
    )
    content = {
        "schemaVersion": version.schema_version,
        "title": version.title,
        "renderer": version.renderer,
        "description": version.description,
        "questions": [],
    }
    if version.description_format:
        content["descriptionFormat"] = version.description_format
    for question, rule in rows:
        record = public_question(question)
        if rule is not None:
            record["grading"] = rule
        if question.explanation:
            record["explanation"] = question.explanation
            if question.explanation_format:
                record["explanationFormat"] = question.explanation_format
        if question.knowledge:
            record["knowledgePoints"] = question.knowledge
        content["questions"].append(record)
    return content
