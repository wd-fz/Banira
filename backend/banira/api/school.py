"""School-wide imports share the spreadsheet preview store and durable worker."""

import csv
from collections import Counter
from datetime import timedelta
from io import StringIO

from sqlalchemy import insert, select

from ..auth import STUDENT_INITIAL_PASSWORD, hash_password, normalize_username, require_teaching_writer
from ..common import ApiError, audit, iso, not_found, now, write
from ..jobs import Handler, JobError, enqueue
from ..models import BackgroundJob, ClassMember, ClassRoom, SpreadsheetImport, User, db, identifier
from ..ops_permit import actor as ops_actor
from ..ops_permit import owner_id as teaching_owner_id
from ..spreadsheets import fail, read, schedule_expiry
from .classes import ClassInput, StudentInput

KIND = "school-students"
COLUMNS = ("年级", "班级", "姓名", "学号")
MAX_ROWS = 10_000
INLINE_LIMIT = 20
HASH_BATCH = 64
JOB = "school_import"
CONFLICT = "学号或班级在预览后发生变化，未导入任何学生。请重新预览。"


def csv_rows(data):
    try:
        reader = csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if tuple(next(reader, [])) != COLUMNS:
            fail("file", "请按顺序提供年级、班级、姓名、学号四列表头。")
        for number, values in enumerate(reader, 2):
            if number > MAX_ROWS + 1:
                fail("file", f"全校名单最多支持 {MAX_ROWS} 行。", status=413)
            if not any(values):
                continue
            yield number, dict(zip(COLUMNS, values, strict=True)) if len(values) == len(COLUMNS) else {}
    except (UnicodeError, csv.Error):
        fail("file", "请使用逗号分隔的 UTF-8 CSV。")


def cell(value):
    # Excel stores numeric IDs with only 15 significant digits. Never round an ID.
    if type(value) is int and 0 <= value < 10**15:
        return str(value)
    if isinstance(value, str) and value.strip() and value.strip().isprintable():
        return value.strip()
    raise ValueError


def classes(owner):
    result = {}
    for room in db.session.scalars(select(ClassRoom).where(ClassRoom.owner_id == owner, ClassRoom.deleted_at.is_(None))):
        key = (room.grade, room.name)
        # Never pick an arbitrary match or silently reopen an archived class.
        if key in result or room.archived_at:
            result[key] = False
        else:
            result[key] = room.id
    return result


def occupied(keys):
    keys = list(keys)
    taken = set()
    for start in range(0, len(keys), 500):
        taken.update(db.session.scalars(
            select(User.username_key).where(User.username_key.in_(keys[start:start + 500]))
        ))
    return taken


def prepare(data, extension):
    if extension == ".csv":
        rows = csv_rows(data)
    else:
        sheets = read(data, set(), single_header=COLUMNS, max_rows=MAX_ROWS)
        rows = next(iter(sheets.values()))
    rooms = classes(teaching_owner_id())
    issues, candidates = [], []
    for number, row in rows:
        try:
            grade, name, display, username = (cell(row[column]) for column in COLUMNS)
            ClassInput(grade=grade, name=name)
            StudentInput(username=username, displayName=display)
            key = normalize_username(username)
            if not key or len(key) > 100 or not key.isprintable() or any(c.isspace() for c in key):
                raise ValueError
        except (ValueError, KeyError):
            issues.append({"path": f"第 {number} 行", "message": "请核对四列必填值和长度，学号请用无空格的文本。"})
            continue
        candidates.append((number, {
            "grade": grade, "name": name, "username": username, "key": key, "display": display,
            "classId": rooms.get((grade, name)),
        }))

    counts = Counter(row["key"] for _, row in candidates)
    taken = occupied(counts)
    students, targets = [], {}
    for number, row in candidates:
        if row["key"] in taken or counts[row["key"]] > 1:
            message = "学号已有账号或在名单中重复。请核对后再导入。"
        elif row["classId"] is False:
            message = "本年级的同名班级已归档或不唯一。请检查班级名称。"
        else:
            students.append(row)
            targets[(row["grade"], row["name"])] = row["classId"]
            continue
        issues.append({"path": f"第 {number} 行", "message": message})
    if not candidates and not issues:
        fail("file", "名单为空。")
    return {
        "rows": students, "hashes": [], "state": "PREVIEW", "processed": 0, "total": len(students),
        "classCount": len(targets), "newClassCount": sum(value is None for value in targets.values()),
    }, issues


def view(item):
    # Explicit allowlist: neither student data nor the staged hashes leave the server.
    data = item.records
    return {
        "id": item.id, "kind": KIND, "validCount": data["total"], "errorCount": len(item.issues),
        "issues": item.issues[:100], "expiresAt": iso(item.expires_at), "committed": bool(item.committed_at),
        "school": {key: data[key] for key in ("state", "processed", "classCount", "newClassCount")}
        | {"error": data.get("error")},
    }


def status(import_id):
    query = select(SpreadsheetImport).where(
        SpreadsheetImport.owner_id == teaching_owner_id(), SpreadsheetImport.kind == KIND,
        SpreadsheetImport.expires_at > now(),
    )
    if import_id:
        item = db.session.scalar(query.where(SpreadsheetImport.id == import_id))
        if not item:
            not_found()
    else:
        item = db.session.scalar(query.where(SpreadsheetImport.result_id.is_not(None)).order_by(
            SpreadsheetImport.expires_at.desc()).limit(1))
    return {"spreadsheet": view(item) if item else None}


def hashes(count):
    return [hash_password(STUDENT_INITIAL_PASSWORD) for _ in range(count)]


def schedule(item):
    item.result_id = enqueue(JOB, f"{item.id}:{item.records['processed']}", {"importId": item.id})


def finish(item, error=None):
    data = item.records
    state = "FAILED" if error else "COMPLETED"
    item.records = {
        **{key: data[key] for key in ("total", "classCount", "newClassCount", "processed")},
        "state": state, "error": error,
    }
    if not error:
        item.committed_at = now()
    item.expires_at = now() + timedelta(hours=1)
    schedule_expiry(item.expires_at)
    detail = {"students": data["total"], "classes": data["classCount"], "state": state}
    delegated = data.get("operations")
    if delegated:
        detail["operations"] = delegated
    audit("finish_school_import", "spreadsheet_import", item.id,
          actor=None if delegated else item.owner_id, detail=detail)


def apply_roster(item, passwords):
    rows = item.records["rows"]
    rooms = classes(item.owner_id)
    if occupied(row["key"] for row in rows) or any(
        rooms.get((row["grade"], row["name"])) != row["classId"] for row in rows
    ):
        if item.records["state"] == "RUNNING":
            raise JobError("SCHOOL_CHANGED", retryable=False)
        raise ApiError(409, "SCHOOL_CHANGED", CONFLICT)
    new_rooms, users, members = [], [], []
    for row, password_hash in zip(rows, passwords, strict=True):
        key = row["grade"], row["name"]
        if key not in rooms:
            rooms[key] = identifier()
            new_rooms.append({"id": rooms[key], "owner_id": item.owner_id, "grade": key[0], "name": key[1]})
        identity = identifier()
        users.append({
            "id": identity, "created_by": item.owner_id, "role": "student", "username": row["username"],
            "username_key": row["key"], "display_name": row["display"], "password_hash": password_hash,
            "must_change_password": False,
        })
        members.append({"class_id": rooms[key], "student_id": identity})
    if new_rooms:
        db.session.execute(insert(ClassRoom), new_rooms)
    db.session.execute(insert(User), users)
    db.session.execute(insert(ClassMember), members)
    item.records = {**item.records, "processed": len(users)}
    finish(item)


def result(item):
    return {"spreadsheet": view(item)}, 202 if item.records["state"] == "RUNNING" else 200


def submit(item, valid_only):
    if item.records["state"] != "PREVIEW":
        return result(item)
    total = item.records["total"]
    if not total or (item.issues and not valid_only):
        raise ApiError(422, "IMPORT_HAS_ERRORS", "请修正名单或确认仅导入有效行。")
    import_id, owner = item.id, item.owner_id
    # Never hold the web writer lock while generating one salted hash per account.
    db.session.rollback()
    return start(import_id, owner, hashes(total) if total <= INLINE_LIMIT else None)


@write
def start(import_id, owner, passwords):
    require_teaching_writer(owner)
    item = db.session.get(SpreadsheetImport, import_id)
    if not item or item.owner_id != owner or item.kind != KIND or item.expires_at <= now():
        not_found()
    if item.records["state"] != "PREVIEW":
        return result(item)
    running = select(SpreadsheetImport.id).join(
        BackgroundJob, BackgroundJob.id == SpreadsheetImport.result_id
    ).where(
        SpreadsheetImport.owner_id == owner, SpreadsheetImport.kind == KIND,
        SpreadsheetImport.expires_at > now(), BackgroundJob.state.in_(("QUEUED", "RUNNING")),
    )
    if db.session.scalar(running.limit(1)):
        raise ApiError(409, "IMPORT_BUSY", "已有全校名单在导入，请等待完成。")
    teacher = db.session.get(User, owner)
    if not teacher or not teacher.active or teacher.role != "teacher":
        not_found()
    if passwords is not None:
        apply_roster(item, passwords)
        return result(item)
    data = {**item.records, "state": "RUNNING", "version": teacher.session_version}
    if delegated := ops_actor():
        data["operations"] = {
            "actorId": delegated.actor, "teacherId": owner, "reason": delegated.reason,
            "requestId": delegated.nonce,
        }
    item.records = data
    item.expires_at = now() + timedelta(hours=24)
    schedule_expiry(item.expires_at)
    schedule(item)
    audit("request_school_import", "spreadsheet_import", item.id, detail={"students": data["total"]})
    return result(item)


def process(payload):
    item = db.session.get(SpreadsheetImport, payload["importId"])
    if not item or item.expires_at <= now() or item.kind != KIND:
        raise JobError("SCHOOL_EXPIRED", retryable=False)
    if item.records["state"] != "RUNNING":
        return None
    offset = item.records["processed"]
    count = min(HASH_BATCH, item.records["total"] - offset)
    db.session.remove()
    batch = hashes(count)

    def save():
        current = db.session.get(SpreadsheetImport, payload["importId"])
        if not current or current.expires_at <= now():
            raise JobError("SCHOOL_EXPIRED", retryable=False)
        data = current.records
        if data["state"] != "RUNNING" or data["processed"] != offset:
            return
        teacher = db.session.get(User, current.owner_id)
        if (not teacher or not teacher.active or teacher.role != "teacher"
                or teacher.session_version != data["version"]):
            raise JobError("SCHOOL_OWNER_CHANGED", retryable=False)
        prepared = data["hashes"] + batch
        if len(prepared) == data["total"]:
            apply_roster(current, prepared)
        else:
            current.records = {**data, "hashes": prepared, "processed": len(prepared)}
            schedule(current)

    return save


def failed(payload, code):
    item = db.session.get(SpreadsheetImport, payload["importId"])
    if item and item.kind == KIND and item.expires_at > now() and item.records["state"] == "RUNNING":
        message = {
            "SCHOOL_CHANGED": CONFLICT,
            "SCHOOL_OWNER_CHANGED": "教师账号状态已变化，未导入任何学生。请重新预览。",
        }.get(code, "后台任务失败，未导入任何学生。请联系管理员检查任务后重新导入。")
        finish(item, message)


handler = Handler(process, failed)
