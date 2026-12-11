"""Teacher-owned question snapshots and server-side assembly."""

from hashlib import sha256
from secrets import token_hex
from typing import Annotated, Any, Literal

from flask import Blueprint, current_app, request
from pydantic import Field, StringConstraints
from sqlalchemy import and_, select

from ..assembly import choose_groups
from ..common import ApiError, Input, audit, iso, not_found, now, page_of, payload, role_required, write
from ..homework_versions import version_document
from ..hwf import canonical, knowledge_points, read_native
from ..models import AssemblyRun, BankQuestion, BankRevision, BankTag, db, identifier
from ..ops_permit import owner_id as teaching_owner_id
from . import editor
from .homework import owned_version

bp = Blueprint("bank", __name__)
PREFIX = "/teacher/question-bank"
ASSEMBLIES = "/teacher/assemblies"
Key = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Difficulty = Annotated[int, Field(ge=1, le=5)]
Kinds = Literal["single_choice", "multiple_choice", "true_false", "fill_blank", "programming", "programming_full"]
Chapter = Annotated[str, StringConstraints(max_length=120, strip_whitespace=True)]


class BankInput(Input):
    question: dict[str, Any]
    difficulty: Difficulty = 3
    chapter: Chapter = ""


class BankEdit(BankInput):
    revision: Annotated[int, Field(ge=1)]


class ImportVersion(Input):
    versionId: Key
    questionIds: Annotated[list[Key], Field(min_length=1, max_length=200)]
    difficulty: Difficulty = 3
    chapter: Chapter = ""


class AddToDraft(Input):
    draftId: Key
    baseRevision: Annotated[int, Field(ge=0)]
    revisionId: Key


class TagQuestions(Input):
    ids: Annotated[list[Key], Field(min_length=1, max_length=100)]
    knowledge: Annotated[list[Key], Field(max_length=8)]


class Group(Input):
    kind: Kinds | None = None
    knowledge: Annotated[list[Key], Field(max_length=8)] = []
    match: Literal["all", "any"] = "all"
    minDifficulty: Difficulty = 1
    maxDifficulty: Difficulty = 5
    count: Annotated[int, Field(ge=1, le=200)]
    scoreUnits: Annotated[int, Field(ge=1, le=1_000_000)] | None = None
    locked: Annotated[list[Key], Field(max_length=200)] = []


class AssemblyInput(Input):
    title: Annotated[str, StringConstraints(min_length=1, max_length=160, strip_whitespace=True)]
    seed: Annotated[str, StringConstraints(min_length=1, max_length=80)] | None = None
    groups: Annotated[list[Group], Field(min_length=1, max_length=30)]


def latest_query(owner_id=None):
    return (
        select(BankQuestion, BankRevision)
        .join(BankRevision, and_(
            BankRevision.question_id == BankQuestion.id,
            BankRevision.number == BankQuestion.revision_number,
        ))
        .where(BankQuestion.owner_id == (teaching_owner_id() if owner_id is None else owner_id))
    )


def question_by_id(question_id, *, active=False):
    row = db.session.execute(latest_query().where(BankQuestion.id == question_id)).first()
    if row is None or (active and row[0].archived_at):
        not_found()
    return row


def revision_dto(revision, score=None):
    question = revision.document if score is None else {**revision.document, "maxScoreUnits": score}
    return {
        "revisionId": revision.id, "revision": revision.number, "question": question,
        "chapter": revision.chapter, "difficulty": revision.difficulty, "createdAt": iso(revision.created_at),
    }


def dto(row):
    item, revision = row
    return {"id": item.id, **revision_dto(revision), "archivedAt": iso(item.archived_at)}


def tag_query(values):
    return select(BankTag.revision_id).where(BankTag.label.in_(values))


def add_revision(item, question, difficulty, chapter):
    document = {"schemaVersion": 2, "renderer": "native", "title": "题库", "questions": [question]}
    editor.validate_size(document)
    read_native(document)
    try:
        question = {**question, "knowledgePoints": knowledge_points(question.get("knowledgePoints"))}
    except ValueError as error:
        raise ApiError(422, "INVALID_KNOWLEDGE", str(error)) from None
    content_hash = sha256(canonical({key: value for key, value in question.items() if key != "id"})).hexdigest()
    item.revision_number += 1
    item.updated_at = now()
    revision = BankRevision(
        id=identifier(), question_id=item.id, number=item.revision_number, document=question,
        kind=question["type"], difficulty=difficulty, chapter=chapter, content_hash=content_hash,
        created_at=item.updated_at,
    )
    db.session.add(revision)
    db.session.flush()
    db.session.add_all(BankTag(revision_id=revision.id, label=tag) for tag in question["knowledgePoints"])
    audit("revise_bank_question", "bank_question", item.id)
    return revision


def create_question(question, difficulty, chapter):
    item = BankQuestion(id=identifier(), owner_id=teaching_owner_id(), revision_number=0, updated_at=now())
    db.session.add(item)
    db.session.flush()
    revision = add_revision(item, question, difficulty, chapter)
    duplicates = db.session.scalar(
        select(BankRevision.id).join(BankQuestion)
        .where(
            BankQuestion.owner_id == teaching_owner_id(), BankQuestion.archived_at.is_(None),
            BankQuestion.id != item.id, BankRevision.number == BankQuestion.revision_number,
            BankRevision.content_hash == revision.content_hash,
        ).limit(1)
    )
    result = dto((item, revision))
    result.update(duplicate=bool(duplicates), message="已收录。题库中有相同题目。" if duplicates else "已收录到题库。")
    return result


@bp.get(PREFIX)
@role_required("teacher")
def list_questions():
    query = search_questions(request.args, difficulty=request.args.get("difficulty", type=int))
    return page_of(query, dto, scalars=False)


def search_questions(filters, *, owner_id=None, difficulty=None):
    query = latest_query(owner_id)
    state = filters.get("status", "active")
    if state == "active":
        query = query.where(BankQuestion.archived_at.is_(None))
    elif state == "archived":
        query = query.where(BankQuestion.archived_at.is_not(None))
    elif state != "all":
        raise ApiError(422, "INVALID_INPUT", "请选择有效的题库状态。")
    if term := filters.get("q", "").strip()[:160]:
        query = query.where(BankRevision.document["content"].as_string().icontains(term, autoescape=True))
    if kind := filters.get("kind"):
        query = query.where(BankRevision.kind == kind)
    if chapter := filters.get("chapter", "").strip()[:120]:
        query = query.where(BankRevision.chapter.icontains(chapter, autoescape=True))
    if difficulty:
        query = query.where(BankRevision.difficulty == difficulty)
    if point := filters.get("knowledge", "").strip()[:40]:
        query = query.where(BankRevision.id.in_(tag_query([point])))
    return query.order_by(BankQuestion.updated_at.desc(), BankQuestion.id)


@bp.post(PREFIX)
@write
@role_required("teacher")
def new_question():
    body = payload(BankInput)
    return create_question(body.question, body.difficulty, body.chapter), 201


@bp.get(PREFIX + "/<question_id>")
@role_required("teacher")
def get_question(question_id):
    return dto(question_by_id(question_id))


@bp.patch(PREFIX + "/<question_id>")
@write
@role_required("teacher")
def revise(question_id):
    item, revision = question_by_id(question_id, active=True)
    body = payload(BankEdit)
    if body.revision != revision.number:
        raise ApiError(409, "BANK_CONFLICT", "题目已有新版本，请刷新。")
    new = add_revision(item, body.question, body.difficulty, body.chapter)
    return {**dto((item, new)), "message": "已保存题目新版本。"}


@bp.delete(PREFIX + "/<question_id>")
@write
@role_required("teacher")
def archive(question_id):
    item, _ = question_by_id(question_id)
    if not item.archived_at:
        item.archived_at = now()
        audit("archive_bank_question", "bank_question", item.id)
    return {"message": "题目已归档。"}


@bp.get(PREFIX + "/<question_id>/revisions")
@role_required("teacher")
def history(question_id):
    question_by_id(question_id)
    return page_of(
        select(BankRevision).where(BankRevision.question_id == question_id).order_by(BankRevision.number.desc()),
        revision_dto,
    )


@bp.post(PREFIX + "/tag")
@write
@role_required("teacher")
def tag_questions():
    body = payload(TagQuestions)
    for key in dict.fromkeys(body.ids):
        item, revision = question_by_id(key, active=True)
        points = list(dict.fromkeys([*revision.document.get("knowledgePoints", []), *body.knowledge]))
        add_revision(item, {**revision.document, "knowledgePoints": points}, revision.difficulty, revision.chapter)
    return {"message": "知识点已保存。"}


@bp.post(PREFIX + "/import-version")
@write
@role_required("teacher")
def import_version():
    body = payload(ImportVersion)
    source = owned_version(body.versionId)
    if source.renderer != "native":
        raise ApiError(422, "NATIVE_REQUIRED", "题库支持导入原生作业中的题目。")
    questions = {question["id"]: question for question in version_document(source)["questions"]}
    if set(body.questionIds) - questions.keys():
        not_found()
    items = [
        create_question(questions[key], body.difficulty, body.chapter) for key in dict.fromkeys(body.questionIds)
    ]
    return {"items": items, "message": f"已收录 {len(items)} 道题。"}, 201


@bp.post(PREFIX + "/add-to-draft")
@write
@role_required("teacher")
def add_to_draft():
    body = payload(AddToDraft)
    draft = editor.owned(body.draftId)
    editor.require_editable(draft, body.baseRevision)
    version = db.session.scalar(
        select(BankRevision).join(BankQuestion)
        .where(
            BankRevision.id == body.revisionId, BankQuestion.owner_id == teaching_owner_id(),
            BankQuestion.archived_at.is_(None),
        )
    )
    if version is None:
        not_found()
    key = identifier()
    draft.document = editor.draft_document({
        **draft.document, "questions": [*draft.document["questions"], {**version.document, "id": key}],
    })
    draft.bank_origins = {**(draft.bank_origins or {}), key: version.id}
    draft.revision += 1
    draft.updated_at = now()
    return editor.detail(draft)


def assembly(body):
    seed = body.seed or token_hex(12)
    if sum(group.count for group in body.groups) > current_app.config["MAX_QUESTIONS"]:
        raise ApiError(422, "ASSEMBLY_LIMIT", "抽取题目总数超过限制。")
    candidates, revisions, all_locked = [], {}, set()
    for group in body.groups:
        if group.minDifficulty > group.maxDifficulty:
            raise ApiError(422, "INVALID_DIFFICULTY", "最低难度应小于或等于最高难度。")
        locked = set(group.locked)
        if len(locked) != len(group.locked) or locked & all_locked or len(locked) > group.count:
            raise ApiError(422, "INVALID_LOCK", "锁定题目不得重复或超过该组数量。")
        all_locked.update(locked)
        query = latest_query().where(
            BankQuestion.archived_at.is_(None),
            BankRevision.difficulty.between(group.minDifficulty, group.maxDifficulty),
        )
        if group.kind:
            query = query.where(BankRevision.kind == group.kind)
        if group.knowledge and group.match == "any":
            query = query.where(BankRevision.id.in_(tag_query(group.knowledge)))
        elif group.knowledge:
            for label in set(group.knowledge):
                query = query.where(BankRevision.id.in_(tag_query([label])))
        rows = {}
        for _, revision in db.session.execute(query):
            if (
                group.scoreUnits is not None
                and revision.kind in ("fill_blank", "programming", "programming_full")
                and group.scoreUnits != revision.document["maxScoreUnits"]
            ):
                continue
            rows[revision.id] = revision
        if locked - rows.keys():
            raise ApiError(409, "INVALID_LOCK", "锁定的题目已更新或不符合筛选条件。")
        revisions.update(rows)
        candidates.append(set(rows))
    chosen, deficits = choose_groups(
        [keys - all_locked for keys in candidates],
        [group.count - len(group.locked) for group in body.groups],
        seed,
    )
    if any(deficits):
        raise ApiError(422, "NOT_ENOUGH_QUESTIONS", "题库无足够的不同题目满足全部条件。", {
            "issues": [
                {"path": f"groups[{index}].count", "message": f"第 {index + 1} 组缺 {count} 道题。"}
                for index, count in enumerate(deficits) if count
            ],
            "deficits": deficits,
        })
    return seed, [
        [(revisions[key], group.scoreUnits) for key in [*group.locked, *chosen[index]]]
        for index, group in enumerate(body.groups)
    ]


@bp.post(ASSEMBLIES + "/preview")
@role_required("teacher")
def preview_assembly():
    seed, groups = assembly(payload(AssemblyInput))
    return {"seed": seed, "algorithmVersion": 1, "groups": [
        [revision_dto(row, score) for row, score in group] for group in groups
    ]}


@bp.post(ASSEMBLIES)
@write
@role_required("teacher")
def new_assembly():
    body = payload(AssemblyInput)
    seed, groups = assembly(body)
    origins, questions = {}, []
    for group in groups:
        for row, score in group:
            key = identifier()
            origins[key] = row.id
            questions.append({**row.document, "id": key, "maxScoreUnits": score or row.document["maxScoreUnits"]})
    document = {"schemaVersion": 2, "renderer": "native", "title": body.title, "questions": questions}
    read_native(document)
    draft = editor.create(document, origins=origins)
    db.session.flush()
    run = AssemblyRun(
        id=identifier(), owner_id=teaching_owner_id(), draft_id=draft.id, seed=seed, algorithm_version=1,
        rules=body.model_dump(), selected_revision_ids=list(origins.values()), created_at=now(),
    )
    db.session.add(run)
    audit("assemble_homework", "homework_draft", draft.id)
    return {"id": run.id, "seed": seed, "draft": editor.detail(draft)}, 201


@bp.get(ASSEMBLIES + "/<assembly_id>")
@role_required("teacher")
def get_assembly(assembly_id):
    run = db.session.get(AssemblyRun, assembly_id)
    if run is None or run.owner_id != teaching_owner_id():
        not_found()
    return {
        "id": run.id, "draftId": run.draft_id, "seed": run.seed, "algorithmVersion": run.algorithm_version,
        "rules": run.rules, "selectedRevisionIds": run.selected_revision_ids, "createdAt": iso(run.created_at),
    }
