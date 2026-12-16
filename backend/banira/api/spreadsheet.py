from datetime import timedelta
from hashlib import sha256
from pathlib import Path

from flask import Blueprint, request, send_file
from pydantic import ValidationError
from sqlalchemy import delete, select

from ..auth import normalize_username, require_teaching_writer
from ..common import ApiError, Input, audit, begin_write, iso, not_found, now, payload, role_required
from ..hwf import read_native, read_upload
from ..models import Answer, Grade, Question, SpreadsheetImport, Submission, User, Version, db, identifier
from ..ops_permit import owner_id as teaching_owner_id
from ..queries import receipt_status
from ..spreadsheets import HEADERS, MEDIA, UPLOAD_LIMIT, fail, make, read, schedule_expiry
from . import bank, editor, school
from .classes import StudentInput, add_students, class_owned
from .teacher import export_roster

bp = Blueprint("spreadsheet", __name__)
PREFIX = "/teacher/imports"
KINDS = {"students": {"students"}, "homework": set(HEADERS) - {"students"}, "question-bank": set(HEADERS) - {"students"}}


class CommitImport(Input):
    validRowsOnly: bool = False


def spreadsheet_response(sheets, filename, *, template=False):
    return send_file(make(sheets, template=template), mimetype=MEDIA, download_name=filename, as_attachment=True)


@bp.get("/teacher/import-templates/<kind>")
@role_required("teacher")
def template(kind):
    if kind == school.KIND:
        return spreadsheet_response({"全校学生": (school.COLUMNS, [])}, f"banira-{kind}-template.xlsx", template=True)
    selected = KINDS.get(kind)
    if selected is None:
        not_found()
    sheets = {name: (columns, []) for name, columns in HEADERS.items() if name in selected}
    return spreadsheet_response(sheets, f"banira-{kind}-template.xlsx", template=True)


def student_records(rows):
    accepted, issues, seen = [], [], set()
    keys = [normalize_username(row["username"]) for _, row in rows if isinstance(row["username"], str)]
    existing = set(db.session.scalars(select(User.username_key).where(User.username_key.in_(keys))))
    for number, row in rows:
        try:
            model = StudentInput.model_validate(row)
            key = normalize_username(model.username)
            if not key or len(key) > 100 or any(character.isspace() or not character.isprintable() for character in key):
                raise ValueError("账号包含不支持的字符。")
            if key in existing or key in seen:
                raise ValueError("账号已存在或重复。")
            seen.add(key)
            accepted.append(model.model_dump())
        except ValidationError:
            issues.append({"path": f"students[{number}]", "message": "账号和昵称应为文本。请保留账号的前导零。"})
        except ValueError as error:
            issues.append({"path": f"students[{number}].username", "message": str(error)})
    return accepted, issues


def truth(value, default=True):
    if value is None:
        return default
    if type(value) is bool:
        return value
    if isinstance(value, str) and value.lower() in ("true", "false"):
        return value.lower() == "true"
    raise ValueError("布尔值请使用 TRUE 或 FALSE。")


def parts_for(rows, questions):
    keys = [row.get("id") for _, row in questions]
    if any(not isinstance(key, str) for key in keys) or len(keys) != len(set(keys)):
        fail("questions", "每道题需要唯一的文本 ID。")
    parts = {key: {} for key in keys}
    for sheet in ("options", "blanks", "samples", "tests"):
        for number, row in rows.get(sheet, []):
            key = row.pop("questionId")
            if not isinstance(key, str) or key not in parts:
                fail(f"{sheet}[{number}].questionId", "填写 questions 表中存在的题目 ID。")
            parts[key].setdefault(sheet, []).append(row)
    return parts


def question_record(row, parts):
    question = {key: row[key] for key in ("id", "type", "content", "maxScoreUnits")}
    question.update({key: row[key] for key in ("contentFormat", "explanation") if row[key] is not None})
    if points := row["knowledgePoints"]:
        if not isinstance(points, str):
            raise ValueError("知识点请使用逗号分隔的文本。")
        question["knowledgePoints"] = [value.strip() for value in points.replace("，", ",").split(",") if value.strip()]
    kind = row["type"]
    if not isinstance(kind, str):
        raise ValueError("题型须为文本。")
    rule = {}
    if kind == "true_false":
        rule["answer"] = truth(row["answer"]) if row["answer"] is not None else None
    if kind in ("single_choice", "multiple_choice"):
        question["options"] = parts.pop("options", [])
        if kind == "single_choice":
            rule["answer"] = row["answer"]
        else:
            if not isinstance(row["answer"], str):
                raise ValueError("多选答案需要填写以逗号分隔的选项 ID。")
            rule["answers"] = [value.strip() for value in row["answer"].split(",")]
    if kind in ("fill_blank", "programming"):
        question["blanks"], rule["blanks"] = [], {}
        for blank in parts.pop("blanks", []):
            key = blank["id"]
            if not isinstance(key, str) or key in rule["blanks"] or not isinstance(blank["accepted"], str):
                raise ValueError("填空需要唯一文本 ID 和可接受答案。")
            question["blanks"].append({"id": key, "label": blank["label"] or ""})
            rule["blanks"][key] = {
                "accepted": blank["accepted"].splitlines(), "scoreUnits": blank["scoreUnits"],
                "trim": truth(blank["trim"]), "caseSensitive": truth(blank["caseSensitive"]),
            }
            if kind == "programming":
                rule["blanks"][key]["ignoreSpaces"] = truth(blank["ignoreSpaces"], False)
    if kind in ("programming", "programming_full"):
        if kind == "programming":
            question["code"] = row["code"]
        else:
            question.update(starterCode=row["code"] or "", language="python")
            if row["referenceCode"] is not None:
                rule["referenceCode"] = row["referenceCode"]
        question["samples"] = [{key: value if value is not None else "" for key, value in item.items()} for item in parts.pop("samples", [])]
        rule["tests"] = [
            {**test, "input": test["input"] if test["input"] is not None else "", "output": test["output"] if test["output"] is not None else ""}
            for test in parts.pop("tests", [])
        ]
    if parts:
        raise ValueError("题型与关联的工作表不匹配。")
    question["grading"] = rule
    return question


def questions_records(rows):
    questions = rows.get("questions", [])
    parts = parts_for(rows, questions)
    accepted, issues = [], []
    for number, row in questions:
        try:
            question = question_record(row, parts[row["id"]])
            read_native({"schemaVersion": 2, "renderer": "native", "title": "导入", "questions": [question]})
            difficulty = 3 if row["difficulty"] is None else row["difficulty"]
            chapter = row["chapter"] or ""
            if type(difficulty) is not int or not 1 <= difficulty <= 5 or not isinstance(chapter, str) or len(chapter) > 120:
                raise ValueError("难度须为 1 至 5 的整数，章节最多 120 个字符。")
            accepted.append({"question": question, "difficulty": difficulty, "chapter": chapter})
        except ApiError as error:
            issues.extend({
                "path": f"questions[{number}]." + issue["path"].removeprefix("questions[0]."),
                "message": issue["message"],
            } for issue in error.details.get("issues", [{"path": "type", "message": error.message}]))
        except ValueError as error:
            issues.append({"path": f"questions[{number}]", "message": str(error)})
    return accepted, issues


def import_dto(item):
    return {
        "id": item.id, "kind": item.kind, "validCount": len(item.records), "errorCount": len(item.issues),
        "issues": item.issues[:100], "expiresAt": iso(item.expires_at), "committed": bool(item.committed_at),
    }


@bp.post(PREFIX + "/preview")
@role_required("teacher")
def preview():
    kind = request.form.get("kind")
    class_id = request.form.get("classId") if kind == "students" else None
    selected = KINDS.get(kind)
    if selected is None and kind != school.KIND:
        fail("kind", "请选择名单、作业或题库。")
    if class_id is not None or kind == "students":
        class_owned(class_id or "", available=True)
    file = request.files.get("file")
    extension = Path(file.filename or "").suffix.lower() if file else ""
    if kind == school.KIND:
        if extension not in (".xlsx", ".csv"):
            fail("file", "请选择 .xlsx 或 UTF-8 CSV 名单。")
    elif extension != ".xlsx":
        fail("file", "请选择 .xlsx 文件。")
    data = read_upload(file.stream, UPLOAD_LIMIT, "file")
    if kind == school.KIND:
        records, issues = school.prepare(data, extension)
    else:
        rows = read(data, selected)
        records, issues = student_records(rows.get("students", [])) if kind == "students" else questions_records(rows)
        if not records and not issues:
            fail("file", "工作簿没有可导入的内容。")
    actor = teaching_owner_id()
    begin_write()
    require_teaching_writer(actor)
    db.session.execute(delete(SpreadsheetImport).where(SpreadsheetImport.expires_at <= now()))
    item = SpreadsheetImport(
        id=identifier(), owner_id=actor, class_id=class_id, kind=kind, filename_hash=sha256(data).hexdigest(),
        records=records, issues=issues, expires_at=now() + timedelta(hours=1),
    )
    db.session.add(item)
    if kind == school.KIND:
        schedule_expiry(item.expires_at)
    db.session.commit()
    return (school.view(item) if kind == school.KIND else import_dto(item)), 201


@bp.get(PREFIX + "/school")
@role_required("teacher")
def school_status():
    return school.status(request.args.get("id"))


def get_import(import_id):
    item = db.session.get(SpreadsheetImport, import_id)
    if item is None or item.owner_id != teaching_owner_id() or item.expires_at <= now():
        not_found()
    if item.class_id:
        class_owned(item.class_id, available=True)
    return item


@bp.get(PREFIX + "/<import_id>/errors")
@role_required("teacher")
def errors(import_id):
    item = get_import(import_id)
    return spreadsheet_response({"errors": (("字段", "错误"), [
        (issue["path"], issue["message"]) for issue in item.issues
    ])}, "banira-import-errors.xlsx")


@bp.post(PREFIX + "/<import_id>/commit")
@role_required("teacher")
def commit(import_id):
    item = get_import(import_id)
    body = payload(CommitImport)
    if item.kind == school.KIND:
        return school.submit(item, body.validRowsOnly)
    if item.committed_at:
        return {"message": "该工作簿已处理。", "draftId": item.result_id}
    if not item.records or (item.issues and not body.validRowsOnly):
        raise ApiError(422, "IMPORT_HAS_ERRORS", "请修正工作簿或确认仅导入有效行。")
    if item.kind == "students":
        def consume():
            stored = get_import(import_id)
            if stored.committed_at:
                raise ApiError(409, "IMPORT_COMMITTED", "该名单已导入。")
            stored.committed_at = now()
            stored.records = []
            audit("commit_spreadsheet", "spreadsheet_import", stored.id)

        records = [StudentInput.model_validate(row) for row in item.records]
        return add_students(item.class_id, records, before_create=consume)
    begin_write()
    item = get_import(import_id)
    if item.committed_at:
        return {"message": "该工作簿已处理。", "draftId": item.result_id}
    if item.kind == "homework":
        document = {
            "schemaVersion": 2, "renderer": "native", "title": "Excel 导入的作业",
            "questions": [row["question"] for row in item.records],
        }
        read_native(document)
        item.result_id = editor.create(document).id
    else:
        for row in item.records:
            bank.create_question(row["question"], row["difficulty"], row["chapter"])
    item.committed_at = now()
    item.records = []
    audit("commit_spreadsheet", "spreadsheet_import", item.id)
    db.session.commit()
    return {"message": "已导入有效记录。", "draftId": item.result_id}


@bp.get("/teacher/classes/<class_id>/students.xlsx")
@role_required("teacher")
def export_class(class_id):
    class_owned(class_id)
    return spreadsheet_response(class_sheets(class_id), "banira-class.xlsx")


def class_sheets(class_id, *, limit=None):
    from ..models import ClassMember

    query = (
        select(User.username, User.display_name).join(ClassMember, ClassMember.student_id == User.id)
        .where(ClassMember.class_id == class_id).order_by(User.username_key)
    )
    rows = db.session.execute(query.limit(limit + 1).execution_options(yield_per=128) if limit else query)
    return {"students": (HEADERS["students"], rows)}


@bp.get("/teacher/assignments/<assignment_id>/export.xlsx")
@role_required("teacher")
def export_grades(assignment_id):
    assignment, rows = export_roster(assignment_id)
    return spreadsheet_response(grade_sheets(assignment, rows), "banira-grades.xlsx")


def grade_sheets(assignment, rows, *, include_details=True, limit=None):
    summaries, ids = [], []
    for username, display_name, submission in rows:
        summaries.append((
            username, display_name, receipt_status(submission) if submission else "未提交",
            iso(submission.submitted_at) if submission else None, submission.objective_units if submission else None,
            submission.total_units if submission else None,
        ))
        if submission is not None:
            ids.append(submission.id)
    version = db.session.get(Version, assignment.version_id)
    sheets = {
        "汇总": (("账号", "昵称", "状态", "交卷时间", "客观题分值单位", "总分单位"), summaries),
        "口径": (("作业", "版本", "生成时间", "计分单位"), [(assignment.title, version.number, iso(now()), "100 单位等于 1 分")]),
    }
    if include_details:
        query = (
            select(User.username, Question.key, Question.max_units, Grade.units, Grade.revision)
            .select_from(Answer).join(Submission, Submission.id == Answer.submission_id)
            .join(User, User.id == Submission.student_id).join(Question, Question.id == Answer.question_id)
            .join(Grade, Grade.answer_id == Answer.id).where(Answer.submission_id.in_(ids))
            .order_by(User.username_key, Question.position)
        )
        details = db.session.execute(query.limit(limit + 1).execution_options(yield_per=128) if limit else query)
        sheets["题目得分"] = (("账号", "题目 ID", "满分单位", "得分单位", "评分修订"), details)
    return sheets
