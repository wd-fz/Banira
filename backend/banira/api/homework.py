from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
from typing import Annotated

from flask import Blueprint, current_app, request
from flask_login import current_user
from pydantic import Field, StringConstraints
from sqlalchemy import func, select

from ..auth import load_user
from ..common import (
    ApiError,
    Input,
    audit,
    begin_write,
    iso,
    not_found,
    now,
    page_of,
    payload,
    role_required,
    write,
)
from ..hwf import knowledge_points, read_package, read_upload
from ..models import AnswerKey, Asset, Homework, Question, Version, db, identifier
from ..resources import resource_link
from ..scoring import public_question, questions_for
from ..storage import provider, source_options

bp = Blueprint("homework", __name__)


class CreateHomework(Input):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


Point = Annotated[str, StringConstraints(max_length=200)]


class KnowledgeInput(Input):
    questions: dict[Annotated[str, StringConstraints(min_length=1, max_length=100)], list[Point]] = Field(
        max_length=200
    )


class CloudImport(Input):
    fileId: Annotated[str, StringConstraints(min_length=1, max_length=900)]
    templateId: str | None = None


def owned_homework(homework_id, *, active=False):
    homework = db.session.get(Homework, homework_id)
    if not homework or homework.owner_id != current_user.id or (active and homework.archived_at):
        not_found()
    return homework


def summarize(homework, version=None, count=None):
    if count is None:
        count = db.session.scalar(
            select(func.count()).select_from(Version).where(Version.homework_id == homework.id)
        )
    return {
        "id": homework.id,
        "title": homework.title,
        "renderer": version.renderer if version else "native",
        "versionCount": count,
        "updatedAt": iso(homework.updated_at),
    }


@bp.get("/teacher/homeworks")
@role_required("teacher")
def templates():
    versions = (
        select(
            Version.homework_id,
            func.max(Version.number).label("latest"),
            func.count().label("amount"),
        )
        .group_by(Version.homework_id)
        .subquery()
    )
    query = (
        select(Homework, Version, func.coalesce(versions.c.amount, 0))
        .outerjoin(
            versions,
            versions.c.homework_id == Homework.id,
        )
        .outerjoin(Version, (Version.homework_id == Homework.id) & (Version.number == versions.c.latest))
        .where(
            Homework.owner_id == current_user.id,
            Homework.archived_at.is_(None),
        )
        .order_by(Homework.updated_at.desc(), Homework.id)
    )
    return {
        "templates": page_of(query, lambda row: summarize(*row), scalars=False),
        "sources": source_options(),
    }


@bp.post("/teacher/homeworks")
@write
@role_required("teacher")
def new_template():
    body = payload(CreateHomework)
    item = Homework(id=identifier(), owner_id=current_user.id, title=body.title, updated_at=now())
    db.session.add(item)
    return summarize(item, count=0), 201


@bp.get("/teacher/homeworks/<homework_id>/versions")
@role_required("teacher")
def versions(homework_id):
    template = owned_homework(homework_id)
    items = list(
        db.session.scalars(
            select(Version).where(Version.homework_id == template.id).order_by(Version.number.desc())
        )
    )
    result = []
    for item in items:
        questions = questions_for(item.id)
        grading = dict(
            db.session.execute(
                select(AnswerKey.question_id, AnswerKey.rule).where(
                    AnswerKey.question_id.in_([question.id for question in questions]),
                )
            ).all()
        )
        result.append(
            {
                "id": item.id,
                "version": item.number,
                "title": item.title,
                "renderer": item.renderer,
                "createdAt": iso(item.created_at),
                "questions": [public_question(question) for question in questions],
                "grading": {
                    question.key: grading[question.id] for question in questions if question.id in grading
                },
                "explanations": {
                    question.key: question.explanation for question in questions if question.explanation
                },
                "knowledge": {question.key: question.knowledge for question in questions if question.knowledge},
                "html": resource_link(item, "ready"),
            }
        )
    return {
        "template": summarize(template, items[0] if items else None, len(items)),
        "versions": result,
        "sources": source_options(),
    }


def persist(package, stage, homework_id):
    actor = current_user.id
    created = now()
    version_id = identifier()
    destination = Path(current_app.config["DATA_DIR"], "homeworks", "public", version_id)
    moved = False
    begin_write()
    try:
        if not load_user(actor):
            raise ApiError(401, "LOGIN_REQUIRED", "请先登录。")
        if homework_id:
            homework = owned_homework(homework_id, active=True)
        else:
            homework = Homework(id=identifier(), owner_id=actor, title=package.title, updated_at=created)
            db.session.add(homework)
            db.session.flush()
        number = (
            db.session.scalar(select(func.max(Version.number)).where(Version.homework_id == homework.id))
            or 0
        ) + 1
        version = Version(
            id=version_id,
            homework_id=homework.id,
            number=number,
            renderer=package.renderer,
            schema_version=1,
            title=package.title,
            description=package.description,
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
                    for key in ("content", "options", "blanks", "code", "samples")
                    if key in definition
                },
                max_units=definition["maxScoreUnits"],
                explanation=(definition.get("explanation") or "").strip() or None,
                knowledge=knowledge_points(definition.get("knowledgePoints")) or None,
            )
            db.session.add(question)
            if "grading" in definition:
                rules.append(AnswerKey(question_id=question.id, rule=definition["grading"]))
        db.session.flush()
        db.session.add_all(rules)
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
        audit("import_homework", "version", version.id)
        if package.entry:
            destination.parent.mkdir(parents=True, exist_ok=True)
            stage.replace(destination)
            moved = True
        result = {"templateId": homework.id, "versionId": version.id, "message": f"已导入版本 {number}。"}
        db.session.commit()
        return result, 201
    except Exception:
        db.session.rollback()
        if moved:
            rmtree(destination)
        raise


def persist_import(suffix, data, homework_id=None, extra=None):
    base = Path(current_app.config["DATA_DIR"], "staging")
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=base) as directory:
        stage = Path(directory, "public")
        stage.mkdir()
        return persist(read_package(suffix, data, stage, extra), stage, homework_id)


@bp.post("/teacher/homeworks/import")
@bp.post("/teacher/homeworks/<homework_id>/versions/import")
@role_required("teacher")
def import_local(homework_id=None):
    if homework_id:
        owned_homework(homework_id, active=True)
    file = request.files.get("file")
    if not file:
        raise ApiError(422, "MISSING_FILE", "请选择要导入的作业。")
    suffix = Path(file.filename or "").suffix.lower()
    limit = current_app.config["MAX_ZIP_BYTES" if suffix == ".zip" else "MAX_JSON_BYTES"]
    data = read_upload(file.stream, limit, "file")
    definitions = request.files.get("questionsFile")
    extra = (
        read_upload(definitions.stream, current_app.config["MAX_JSON_BYTES"], "questions.json")
        if definitions
        else None
    )
    return persist_import(suffix, data, homework_id, extra)


@bp.get("/teacher/storage/providers")
@role_required("teacher")
def storage_providers():
    return {"items": source_options()}


@bp.get("/teacher/storage/<source_id>/files")
@role_required("teacher")
def storage_files(source_id):
    path = request.args.get("path", "")
    listing = provider(source_id).list_files(path, request.args.get("cursor"))
    return {
        "sourceId": source_id,
        "path": path,
        "files": [
            {"id": file.id, "name": file.name, "directory": file.directory} for file in listing.files
        ],
        "nextCursor": listing.next_cursor,
    }


@bp.post("/teacher/storage/<source_id>/import")
@role_required("teacher")
def storage_import(source_id):
    body = payload(CloudImport)
    if body.templateId:
        owned_homework(body.templateId, active=True)
    source = provider(source_id)
    info = source.stat(body.fileId)
    suffix = Path(info.name).suffix.lower()
    limit = current_app.config["MAX_ZIP_BYTES" if suffix == ".zip" else "MAX_JSON_BYTES"]
    if info.size and info.size > limit:
        raise ApiError(413, "FILE_TOO_LARGE", "云端作业超过大小限制。")
    with source.open_stream(body.fileId) as stream:
        content = source.read(stream, limit)
    return persist_import(suffix, content, body.templateId)


def owned_version(version_id):
    version = db.session.scalar(
        select(Version)
        .join(Homework, Homework.id == Version.homework_id)
        .where(Version.id == version_id, Homework.owner_id == current_user.id)
    )
    if not version:
        not_found()
    return version


@bp.put("/teacher/versions/<version_id>/knowledge")
@write
@role_required("teacher")
def tag_knowledge(version_id):
    """Tags questions of a version with knowledge points; they only feed analytics, never grading."""
    body = payload(KnowledgeInput)
    version = owned_version(version_id)
    questions = {question.key: question for question in questions_for(version.id)}
    if set(body.questions) - set(questions):
        raise ApiError(422, "UNKNOWN_QUESTION", "包含不属于该版本的题目。")
    for key, values in body.questions.items():
        try:
            questions[key].knowledge = knowledge_points(values) or None
        except ValueError as exc:
            raise ApiError(422, "INVALID_KNOWLEDGE", str(exc), {"issues": [{"path": f"questions.{key}", "message": str(exc)}]}) from None
    audit("tag_knowledge", "version", version.id)
    return {
        "knowledge": {key: question.knowledge or [] for key, question in questions.items()},
        "message": "知识点已保存。",
    }
