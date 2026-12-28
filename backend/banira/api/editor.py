"""A private editing workspace before creating an immutable native homework version."""

import json
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any
from zipfile import ZIP_DEFLATED, ZipFile

from flask import Blueprint, current_app, request, send_file
from pydantic import Field, StringConstraints
from sqlalchemy import select

from ..common import ApiError, Input, audit, iso, not_found, now, page_of, payload, role_required, write
from ..homework_versions import add_version, knowledge_suggestions, version_document
from ..hwf import canonical, fail, read_native, read_upload, strict_json
from ..models import (
    Answer,
    Asset,
    Assignment,
    Grade,
    HomeworkDraft,
    Question,
    Submission,
    Version,
    db,
    identifier,
)
from ..ops_permit import owner_id as teaching_owner_id
from ..scoring import accepted_program_rule
from .homework import owned_homework, owned_version

bp = Blueprint("editor", __name__)
PREFIX = "/teacher/homework-drafts"


class CreateDraft(Input):
    document: dict[str, Any] | None = None


class EditDraft(Input):
    baseRevision: Annotated[int, Field(ge=0)]
    document: dict[str, Any]


class CommitDraft(Input):
    baseRevision: Annotated[int, Field(ge=0)]
    requestId: Annotated[str, StringConstraints(min_length=8, max_length=128, pattern=r"^[a-zA-Z0-9_-]+$")]


class DraftRevision(Input):
    baseRevision: Annotated[int, Field(ge=0)]


def validate_size(document):
    try:
        size = len(canonical(document))
    except (ValueError, TypeError, RecursionError):
        fail("document", "草稿包含无法保存的字段。")
    if size > current_app.config["MAX_JSON_BYTES"]:
        fail("document", "草稿文件超过大小限制。", status=413)


def draft_document(document):
    validate_size(document)
    if (
        type(document.get("schemaVersion")) is not int
        or document["schemaVersion"] != 2
        or document.get("renderer") != "native"
    ):
        fail("schemaVersion", "编辑器使用 HWF v2 原生作业。")
    title, questions = document.get("title"), document.get("questions")
    if not isinstance(title, str) or len(title) > 160:
        fail("title", "作业名称最多包含 160 个字符。")
    if not isinstance(questions, list) or len(questions) > current_app.config["MAX_QUESTIONS"]:
        fail("questions", "草稿题目数量超过限制。")
    if any(not isinstance(question, dict) or not isinstance(question.get("id"), str) for question in questions):
        fail("questions", "每题需要一个文本 ID。")
    if len({question["id"] for question in questions}) != len(questions):
        fail("questions", "题目 ID 不能重复。")
    return document


def summary(draft):
    return {
        "id": draft.id,
        "title": draft.document["title"],
        "revision": draft.revision,
        "updatedAt": iso(draft.updated_at),
        "templateId": draft.homework_id,
        "baseVersionId": draft.base_version_id,
        "versionId": draft.committed_version_id,
    }


def detail(draft):
    return {**summary(draft), "document": draft.document}


def owned(draft_id):
    draft = db.session.get(HomeworkDraft, draft_id)
    if draft is None or draft.owner_id != teaching_owner_id() or draft.archived_at is not None:
        not_found()
    return draft


def require_editable(draft, revision):
    if draft.committed_version_id is not None:
        raise ApiError(409, "DRAFT_COMMITTED", "草稿已生成作业版本。", {"current": detail(draft)})
    if draft.revision != revision:
        raise ApiError(409, "DRAFT_CONFLICT", "另一个窗口已保存此草稿。", {"current": detail(draft)})


def create(document, version=None, *, origins=None):
    timestamp = now()
    draft = HomeworkDraft(
        id=identifier(),
        owner_id=teaching_owner_id(),
        homework_id=version.homework_id if version else None,
        base_version_id=version.id if version else None,
        revision=0,
        document=draft_document(document),
        bank_origins=origins,
        created_at=timestamp,
        updated_at=timestamp,
    )
    db.session.add(draft)
    audit("create_homework_draft", "homework_draft", draft.id)
    return draft


@bp.get(PREFIX)
@role_required("teacher")
def list_drafts():
    return page_of(
        select(HomeworkDraft)
        .where(HomeworkDraft.owner_id == teaching_owner_id(), HomeworkDraft.archived_at.is_(None))
        .order_by(HomeworkDraft.updated_at.desc(), HomeworkDraft.id),
        summary,
    )


@bp.post(PREFIX)
@write
@role_required("teacher")
def new_draft():
    body = payload(CreateDraft)
    default = {"schemaVersion": 2, "renderer": "native", "title": "", "questions": []}
    return detail(create(default if body.document is None else body.document)), 201


def add_adopted_answers(document, source, submission_id):
    rows = db.session.execute(
        select(Question.key, Answer.value, Grade.detail)
        .select_from(Submission)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .join(Answer, Answer.submission_id == Submission.id)
        .join(Grade, Grade.answer_id == Answer.id)
        .join(Question, Question.id == Answer.question_id)
        .where(Submission.id == submission_id, Assignment.owner_id == teaching_owner_id(),
               Assignment.deleted_at.is_(None), Assignment.version_id == source.id,
               Question.version_id == source.id, Question.kind == "programming")
    )
    by_key = {q["id"]: q for q in document["questions"]}
    changed = False
    for key, value, result in rows:
        if adopted := (result or {}).get("adoptedBlanks"):
            question = by_key[key]
            question["grading"] = accepted_program_rule(question["grading"], value, adopted)
            changed = True
    if not changed:
        not_found()
    # Enforce HWF limits (in particular, at most 100 variants per blank).
    read_native(document)


@bp.post(PREFIX + "/from-version/<version_id>")
@write
@role_required("teacher")
def from_version(version_id):
    source = owned_version(version_id)
    if source.renderer != "native":
        raise ApiError(422, "NATIVE_REQUIRED", "可视化编辑器支持原生作业。")
    owned_homework(source.homework_id, active=True)
    document = version_document(source)
    document["schemaVersion"] = 2
    # Historical short-answer assignments remain usable. Current authoring accepts only active types.
    if any(question["type"] in ("short_answer", "essay") for question in document["questions"]):
        raise ApiError(422, "HISTORICAL_TYPE", "该历史版本含已停用题型，请导出后另行选用题目。")
    if "adoptedFrom" in request.args:
        add_adopted_answers(document, source, request.args["adoptedFrom"])
    return detail(create(document, source)), 201


@bp.post(PREFIX + "/import")
@write
@role_required("teacher")
def import_draft():
    file = request.files.get("file")
    if file is None or not file.filename or Path(file.filename).suffix.lower() != ".json":
        fail("file", "请选择原生 HWF JSON。")
    data = read_upload(file.stream, current_app.config["MAX_JSON_BYTES"], "file")
    document = strict_json(data, "file")
    read_native(document)
    document["schemaVersion"] = 2
    return detail(create(document)), 201


@bp.get(PREFIX + "/<draft_id>")
@role_required("teacher")
def get_draft(draft_id):
    draft = owned(draft_id)
    return {**detail(draft), "knowledgeSuggestions": knowledge_suggestions(draft.owner_id)}


@bp.put(PREFIX + "/<draft_id>")
@write
@role_required("teacher")
def save_draft(draft_id):
    body = payload(EditDraft)
    draft = owned(draft_id)
    require_editable(draft, body.baseRevision)
    document = draft_document(body.document)
    if document != draft.document:
        # Preserve where the question came from even if its wording or grading changes.
        # The published version takes both the content and the rules from this draft.
        retained_ids = {question["id"] for question in document["questions"]}
        draft.bank_origins = {key: value for key, value in (draft.bank_origins or {}).items() if key in retained_ids}
        draft.document = document
        draft.revision += 1
        draft.updated_at = now()
    return detail(draft)


@bp.delete(PREFIX + "/<draft_id>")
@write
@role_required("teacher")
def archive_draft(draft_id):
    body = payload(DraftRevision)
    draft = owned(draft_id)
    if draft.revision != body.baseRevision:
        raise ApiError(409, "DRAFT_CONFLICT", "请刷新后重新归档。", {"current": detail(draft)})
    draft.archived_at = now()
    audit("archive_homework_draft", "homework_draft", draft.id)
    return {"message": "草稿已归档。"}


@bp.post(PREFIX + "/<draft_id>/validate")
@role_required("teacher")
def validate_draft(draft_id):
    body = payload(EditDraft)
    require_editable(owned(draft_id), body.baseRevision)
    package = read_native(draft_document(body.document))
    return {
        "message": "作业通过校验。",
        "totalScoreUnits": sum(question["maxScoreUnits"] for question in package.questions),
    }


@bp.post(PREFIX + "/<draft_id>/commit")
@write
@role_required("teacher")
def commit_draft(draft_id):
    body = payload(CommitDraft)
    draft = owned(draft_id)
    if draft.commit_request_id == body.requestId and draft.revision == body.baseRevision:
        version = db.session.get(Version, draft.committed_version_id)
        return {"templateId": version.homework_id, "versionId": version.id, "message": "版本已保存。"}
    require_editable(draft, body.baseRevision)
    homework = owned_homework(draft.homework_id, active=True) if draft.homework_id else None
    version = add_version(read_native(draft.document), teaching_owner_id(), homework, origins=draft.bank_origins)
    draft.committed_version_id = version.id
    draft.homework_id = version.homework_id
    draft.commit_request_id = body.requestId
    draft.updated_at = now()
    audit("commit_homework_draft", "version", version.id)
    return {
        "templateId": version.homework_id, "versionId": version.id, "message": f"已保存为版本 {version.number}。",
    }, 201


def json_file(document, name):
    data = json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")
    return send_file(BytesIO(data + b"\n"), mimetype="application/json", download_name=name, as_attachment=True)


@bp.get(PREFIX + "/<draft_id>/export")
@role_required("teacher")
def export_draft(draft_id):
    draft = owned(draft_id)
    read_native(draft.document)
    return json_file(draft.document, f"banira-draft-{draft.id}.json")


@bp.get("/teacher/versions/<version_id>/export")
@role_required("teacher")
def export_version(version_id):
    version = owned_version(version_id)
    document = version_document(version)
    if version.renderer == "native":
        return json_file(document, f"banira-homework-{version.number}.json")
    contents = BytesIO()
    manifest = {key: document[key] for key in ("schemaVersion", "renderer", "title", "description")}
    manifest.update(entry=f"public/{version.entry}", questionsFile="private/questions.json")
    directory = Path(current_app.config["DATA_DIR"], "homeworks", "public", version.id)
    with ZipFile(contents, "w", ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", canonical(manifest))
        archive.writestr("private/questions.json", canonical({"questions": document["questions"]}))
        for asset in db.session.scalars(select(Asset).where(Asset.version_id == version.id)):
            file = directory / asset.path
            if not file.is_file():
                raise ApiError(409, "RESOURCE_MISSING", "版本附件缺失，请在服务器上检查数据。")
            archive.write(file, f"public/{asset.path}")
    contents.seek(0)
    return send_file(
        contents, mimetype="application/zip", download_name=f"banira-homework-{version.number}.zip",
        as_attachment=True,
    )
