"""Private, bounded Excel snapshots made by the existing task worker."""

import json
from collections import defaultdict
from datetime import timedelta
from io import BytesIO
from typing import Annotated, Literal

from flask import Blueprint, g, send_file
from pydantic import Field, StringConstraints
from sqlalchemy import delete, func, select

from ..analytics import facts, pct
from ..auth import verify_reauthentication
from ..common import (
    ApiError,
    Input,
    audit,
    date_range,
    iso,
    not_found,
    now,
    page_of,
    payload,
    role_required,
    write,
)
from ..jobs import Handler, JobError, enqueue
from ..models import (
    Assignment,
    BackgroundJob,
    ClassRoom,
    SpreadsheetExport,
    SpreadsheetImport,
    User,
    db,
    identifier,
)
from ..ops_permit import owner_id as teaching_owner_id
from ..spreadsheets import MEDIA, schedule_expiry, write_workbook
from .bank import Kinds, search_questions
from .spreadsheet import class_sheets, grade_sheets
from .teacher import assignment_options, class_options, owned_assignment, roster_rows, selected_class

bp = Blueprint("exports", __name__)
PREFIX = "/teacher/exports"
MAX_ROWS = 30_000
MAX_BYTES = 8 * 1024 * 1024
MAX_TEXT_BYTES = 8 * 1024 * 1024
MAX_CELLS = 300_000
MAX_CELL_CHARS = 32_767
ObjectId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
Date = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]


class ExportInput(Input):
    requestId: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{8,80}$")]
    kind: Literal["class", "grades", "knowledge", "analytics", "bank"]
    classId: ObjectId | None = None
    assignmentId: ObjectId | None = None
    fromDate: Date | None = None
    toDate: Date | None = None
    q: Annotated[str, StringConstraints(max_length=160)] = ""
    questionType: Kinds | None = None
    chapter: Annotated[str, StringConstraints(max_length=120)] = ""
    knowledge: Annotated[str, StringConstraints(max_length=40)] = ""
    difficulty: Annotated[int, Field(ge=1, le=5)] | None = None
    status: Literal["active", "archived", "all"] = "active"
    details: bool = True


class ExportAuthorization(Input):
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)] | None


def expire():
    db.session.execute(delete(SpreadsheetImport).where(SpreadsheetImport.expires_at <= now()))
    db.session.execute(delete(SpreadsheetExport).where(SpreadsheetExport.expires_at <= now()))


def view(row, task):
    return {
        "id": row.id, "kind": row.filters["kind"], "state": task.state, "errorCode": task.last_error_code,
        "createdAt": iso(row.created_at), "expiresAt": iso(row.expires_at),
    }


def owned(export_id):
    row = db.session.get(SpreadsheetExport, export_id)
    if row is None or row.owner_id != teaching_owner_id() or row.expires_at <= now():
        not_found()
    return row


@bp.get(PREFIX)
@role_required("teacher")
def lists():
    query = (
        select(SpreadsheetExport, BackgroundJob).join(BackgroundJob, BackgroundJob.id == SpreadsheetExport.job_id)
        .where(SpreadsheetExport.owner_id == teaching_owner_id(), SpreadsheetExport.expires_at > now())
        .order_by(SpreadsheetExport.created_at.desc(), SpreadsheetExport.id)
    )
    return {"items": page_of(query, lambda row: view(*row), scalars=False),
            "classes": class_options(), "assignments": assignment_options()}


@bp.post(PREFIX)
@write
@role_required("teacher")
def create():
    body = payload(ExportInput)
    selected_class(body.classId)
    date_range(body.fromDate, body.toDate)
    if body.kind == "grades":
        if not body.assignmentId:
            raise ApiError(422, "ASSIGNMENT_REQUIRED", "请选择要导出的作业。")
        owned_assignment(body.assignmentId)
    if body.kind == "class" and not body.classId:
        raise ApiError(422, "CLASS_REQUIRED", "请选择要导出的班级。")
    filters = body.model_dump(exclude={"requestId"})
    dedupe = f"{teaching_owner_id()}:{body.requestId}"
    if task := db.session.scalar(select(BackgroundJob).where(
        BackgroundJob.kind == "spreadsheet_export", BackgroundJob.dedupe_key == dedupe,
    )):
        row = owned(task.payload["exportId"])
        if row.filters != filters:
            raise ApiError(409, "EXPORT_CONFLICT", "该请求已用于另一项导出。")
        return view(row, task), 202
    expire()
    query = select(func.count()).select_from(SpreadsheetExport)
    if db.session.scalar(query) >= 30 or db.session.scalar(query.where(SpreadsheetExport.owner_id == teaching_owner_id())) >= 5:
        raise ApiError(429, "EXPORT_LIMIT", "导出记录已达上限，请在旧文件过期后再试。")
    export_id = identifier()
    timestamp = now()
    expires_at = timestamp + timedelta(hours=24)
    job_id = enqueue("spreadsheet_export", dedupe, {"exportId": export_id})
    schedule_expiry(expires_at)
    row = SpreadsheetExport(
        id=export_id, owner_id=teaching_owner_id(), job_id=job_id, filters=filters, created_at=timestamp, expires_at=expires_at,
    )
    db.session.add(row)
    audit("request_export", "spreadsheet_export", export_id)
    return view(row, db.session.get(BackgroundJob, job_id)), 202


@bp.get(PREFIX + "/<export_id>")
@role_required("teacher")
def status(export_id):
    row = owned(export_id)
    return view(row, db.session.get(BackgroundJob, row.job_id))


@bp.post(PREFIX + "/<export_id>/download")
@role_required("teacher")
def download(export_id):
    owned(export_id)
    # Only a password-confirmed full grant can authorize this specific
    # download in the isolated MCP context. Recheck it inside the write lock.
    if check := g.get("mcp_export_check"):
        return authorized_download(export_id, check)
    body = payload(ExportAuthorization)
    return authorized_download(export_id, verify_reauthentication(body.password, "teacher"))


@write
def authorized_download(export_id, recheck):
    recheck()
    row = owned(export_id)
    if row.workbook is None:
        raise ApiError(409, "EXPORT_NOT_READY", "工作簿还未生成。")
    content = row.workbook
    kind = row.filters["kind"]
    audit("download_export", "spreadsheet_export", row.id)
    return send_file(BytesIO(content), mimetype=MEDIA, as_attachment=True, download_name=f"banira-{kind}.xlsx")


class WorkbookBudget:
    def __init__(self):
        self.text_bytes = 0
        self.cells = 0

    def row(self, values):
        self.cells += len(values)
        if self.cells > MAX_CELLS:
            raise JobError("EXPORT_LIMIT", retryable=False)
        for value in values:
            if isinstance(value, str):
                if len(value) > MAX_CELL_CHARS:
                    raise JobError("EXPORT_LIMIT", retryable=False)
                self.text_bytes += len(value.encode("utf-8"))
                if self.text_bytes > MAX_TEXT_BYTES:
                    raise JobError("EXPORT_LIMIT", retryable=False)
        return values

    def sheet(self, headers, rows):
        self.row(headers)
        data = []
        for row in rows:
            if len(data) >= MAX_ROWS:
                raise JobError("EXPORT_LIMIT", retryable=False)
            data.append(self.row(row))
        return headers, data


class WorkbookOutput:
    """Keep at most MAX_BYTES in memory while allowing the ZIP writer to close its files."""

    def __init__(self):
        self.buffer = BytesIO()
        self.size = 0

    def write(self, data):
        room = MAX_BYTES - self.size
        if room > 0:
            self.buffer.write(data[:room])
        self.size += len(data)
        return len(data)

    def tell(self):
        return self.size

    def flush(self):
        pass

    def getvalue(self):
        if self.size > MAX_BYTES:
            raise JobError("EXPORT_LIMIT", retryable=False)
        return self.buffer.getvalue()


def bank_sheets(owner_id, filters, budget):
    query = search_questions(
        {**filters, "kind": filters["questionType"]}, owner_id=owner_id, difficulty=filters["difficulty"],
    )
    summaries, documents = [], []
    summary_fields = budget.row(("题库 ID", "版本", "题型", "章节", "难度", "知识点", "题干", "满分单位"))
    detail_fields = budget.row(("题库 ID", "版本", "片段序号", "HWF v2 题目 JSON")) if filters["details"] else None
    for item, revision in db.session.execute(query.limit(1001).execution_options(yield_per=1)):
        if len(summaries) == 1000:
            raise JobError("EXPORT_LIMIT", retryable=False)
        question = revision.document
        summaries.append(budget.row((item.id, revision.number, revision.kind, revision.chapter, revision.difficulty,
                                     "、".join(question.get("knowledgePoints", [])), question["content"], question["maxScoreUnits"])))
        if detail_fields:
            text = json.dumps(question, ensure_ascii=False)
            for index, offset in enumerate(range(0, len(text), 20_000), 1):
                if len(documents) >= MAX_ROWS:
                    raise JobError("EXPORT_LIMIT", retryable=False)
                documents.append(budget.row((item.id, revision.number, index, text[offset:offset + 20_000])))
    sheets = {"题库": (summary_fields, summaries)}
    if detail_fields:
        sheets["题目文档"] = (detail_fields, documents)
    return sheets


def learning_sheets(data, totals_only):
    targets = defaultdict(set)
    for assignment_id, student_id, _ in data["recipients"]:
        targets[assignment_id].add(student_id)
    tallies = defaultdict(lambda: [0, 0, 0, 0, set()])
    submissions = defaultdict(list)
    for submission in data["submissions"]:
        key, student_id, *_ = submission
        if student_id in targets[key]:
            submissions[key].append(submission)
    for index, question_id, units in data["answers"]:
        if units is None:
            continue
        assignment_id, student_id, *_ = data["submissions"][index]
        if student_id not in targets[assignment_id]:
            continue
        max_units = data["questions"][question_id]["maxUnits"]
        tally = tallies[assignment_id, question_id]
        tally[0] += units
        tally[1] += max_units
        tally[2] += 1
        tally[3] += int(units == max_units)
        tally[4].add(student_id)

    knowledge = defaultdict(lambda: [0, set(), 0, 0, 0, 0, set()])
    assignments, questions = [], []
    for assignment_id, roster in targets.items():
        assignment = data["assignments"][assignment_id]
        rows = submissions[assignment_id]
        max_units = sum(data["questions"][key]["maxUnits"] for key in assignment["questions"])
        scored = [row[4] for row in rows if row[4] is not None and max_units]
        assignments.append((assignment["title"], assignment["publishedAt"], len(roster), len(rows), len(scored),
                            max_units, pct(sum(scored), max_units * len(scored))))
        for number, question_id in enumerate(assignment["questions"], 1):
            question = data["questions"][question_id]
            earned, possible, count, full, students = tallies[assignment_id, question_id]
            questions.append((assignment["title"], number, question["content"], question["maxUnits"],
                              count, pct(earned, possible), pct(full, count)))
            if len(questions) > MAX_ROWS:
                raise JobError("EXPORT_LIMIT", retryable=False)
            for point in question["knowledge"]:
                value = knowledge[point]
                value[0] += 1
                value[1].add(assignment_id)
                for index, amount in enumerate((earned, possible, count, full), 2):
                    value[index] += amount
                value[6].update(students)
    sheets = {"知识点汇总": (
        ("知识点", "题数", "作业数", "已判作答", "学生数", "得分率 (%)", "满分率 (%)"),
        [(point, questions, len(tasks), count, len(students), pct(earned, possible), pct(full, count))
         for point, (questions, tasks, earned, possible, count, full, students) in sorted(knowledge.items())],
    )}
    if not totals_only:
        sheets["作业汇总"] = (("作业", "发布日期", "应交", "已交", "已判", "满分单位", "平均得分率 (%)"), assignments)
        sheets["逐题分析"] = (("作业", "题号", "题干", "满分单位", "已判作答", "得分率 (%)", "满分率 (%)"), questions)
    return sheets


def snapshot(row, budget):
    filters = row.filters
    class_id = filters["classId"]
    if class_id and not db.session.scalar(select(ClassRoom.id).where(ClassRoom.id == class_id, ClassRoom.owner_id == row.owner_id)):
        raise JobError("EXPORT_ACCESS_DENIED", retryable=False)
    start, end = date_range(filters["fromDate"], filters["toDate"])
    kind = filters["kind"]
    if kind == "class":
        sheets = class_sheets(class_id, limit=MAX_ROWS)
    elif kind == "grades":
        assignment = db.session.get(Assignment, filters["assignmentId"])
        if assignment is None or assignment.owner_id != row.owner_id or assignment.deleted_at:
            raise JobError("EXPORT_ACCESS_DENIED", retryable=False)
        query = roster_rows(assignment.id, class_id, start, end).limit(MAX_ROWS + 1).execution_options(yield_per=128)
        rows = db.session.execute(query).all()
        if len(rows) > MAX_ROWS:
            raise JobError("EXPORT_LIMIT", retryable=False)
        sheets = grade_sheets(assignment, rows, include_details=filters["details"], limit=MAX_ROWS)
    elif kind == "bank":
        return bank_sheets(row.owner_id, filters, budget)
    else:
        data = facts(row.owner_id, class_id=class_id, start=start, end=end, max_rows=MAX_ROWS)
        sheets = learning_sheets(data, kind == "knowledge" or not filters["details"])
    return {name: budget.sheet(headers, rows) for name, (headers, rows) in sheets.items()}


def process(content):
    db.session.connection().exec_driver_sql("BEGIN")
    export_id = content["exportId"]
    row = db.session.get(SpreadsheetExport, export_id)
    if row is None or row.expires_at <= now():
        return None
    owner = db.session.get(User, row.owner_id)
    if not owner.active or owner.role != "teacher":
        raise JobError("EXPORT_ACCESS_DENIED", retryable=False)
    budget = WorkbookBudget()
    try:
        sheets = snapshot(row, budget)
    except ApiError as error:
        raise JobError(error.code, retryable=False) from None
    sheets["生成信息"] = budget.sheet(("生成时间 (UTC)", "口径", "筛选范围"), [
        (iso(now()), "100 单位等于 1 分。未判分不计入得分率。",
         json.dumps({key: value for key, value in row.filters.items() if value is not None}, ensure_ascii=False)),
    ])
    db.session.remove()
    output = WorkbookOutput()
    write_workbook(sheets, output)
    workbook = output.getvalue()

    def save():
        current = db.session.get(SpreadsheetExport, export_id)
        if current and current.expires_at > now():
            current.workbook = workbook

    return save


handler = Handler(process)
expiry_handler = Handler(lambda _: expire)
