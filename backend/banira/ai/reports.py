"""Build the exact anonymous teaching payload again at each authorization boundary."""

import re
from collections import defaultdict
from hashlib import sha256

from sqlalchemy import and_, func, select

from ..common import ApiError, date_range, not_found
from ..hwf import canonical, strict_json
from ..jobs import JobError
from ..models import (
    Answer,
    Assignment,
    AssignmentStudent,
    AssignmentStudentClass,
    ClassRoom,
    Grade,
    Question,
    Submission,
    User,
    db,
)
from ..queries import attempted_answer, version_stats
from .teaching import checked_learning_text

ANALYSIS = (
    "你是信息技术教师的教研助手。只依据提供的匿名统计，用中文纯文本给出学情概况、"
    "薄弱点、下一课的具体练习和如何验证效果。区分缺交、未判分和已评分，样本少时明确局限。"
    "不得猜测学生身份、成绩原因或知识点内容。K1 等代号代表知识点，引用时保留原代号。"
)
COMMENTS = (
    "你是信息技术课教师助手。只根据每份匿名答卷的数据，以第二人称写简短、鼓励性的中文评语。"
    "指出一个做得好的地方和一个可操作的下一步。不要猜测原因、排名、姓名、知识点内容或提供答案。"
    "K1 等是知识点代号，引用时保留原代号。只返回 JSON 对象，comments 数组中每个元素"
    "含原 index 整数和不超过 120 字的 comment 字符串，每份一项，不能跨答卷比较。"
)
TOKEN = re.compile(r"K[0-9]+")


def rate(value, maximum):
    return round(value * 100 / maximum, 1) if maximum else None


def roster(owner, params):
    scope = AssignmentStudent
    query = select(scope.assignment_id, scope.student_id).join(
        Assignment, Assignment.id == scope.assignment_id
    ).where(Assignment.owner_id == owner, Assignment.visible())
    if group := params.get("classId"):
        if not db.session.scalar(select(ClassRoom.id).where(ClassRoom.owner_id == owner, ClassRoom.id == group)):
            not_found()
        snapshot = AssignmentStudentClass
        query = query.join(snapshot, and_(
            snapshot.assignment_id == scope.assignment_id, snapshot.student_id == scope.student_id,
        )).where(snapshot.class_id == group)
    if key := params.get("assignmentId"):
        query = query.where(Assignment.id == key)
    start, end = date_range(params.get("fromDate"), params.get("toDate"))
    if start:
        query = query.where(Assignment.published_at >= start)
    if end:
        query = query.where(Assignment.published_at <= end)
    return query.subquery()


def skills(scope, aliases, *, individual):
    query = (select(Question.kind, Question.knowledge, func.count(Grade.units),
                    func.sum(Grade.units), func.sum(Question.max_units))
             .select_from(scope).join(Submission, Submission.id == scope.c.id)
             .join(Answer, Answer.submission_id == Submission.id)
             .join(Grade, Grade.answer_id == Answer.id)
             .join(Question, Question.id == Answer.question_id)
             .where(Grade.units.is_not(None), attempted_answer()))
    if individual:
        query = query.add_columns(Submission.id).group_by(Submission.id)
    tally = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    for kind, topics, count, earned, maximum, *key in db.session.execute(query.group_by(Question.id).order_by(Question.id)):
        summary = tally[key[0] if key else "all"]
        for topic in dict.fromkeys(topics or []):
            alias = aliases.setdefault(topic, f"K{len(aliases) + 1}")
            values = summary[alias]
            values[0] += count
            values[1] += earned
            values[2] += maximum
        values = summary[kind]
        values[0] += count
        values[1] += earned
        values[2] += maximum
    result = {}
    for key, items in tally.items():
        rows = [{"skill": name, "answers": count, "percent": rate(earned, maximum)}
                for name, (count, earned, maximum) in items.items()]
        rows.sort(key=lambda row: (row["percent"] or 0, row["skill"]))
        limit = 6 if individual else 24
        result[key] = rows if len(rows) <= limit else rows[:limit - 2] + rows[-2:]
    return result


def scope_label(owner, scope):
    """Identify the current report locally without disclosing class or assignment names upstream."""
    group, assignment = "全部班级", "全部作业"
    if scope.get("classId"):
        group = db.session.scalar(select(ClassRoom.name).where(
            ClassRoom.id == scope["classId"], ClassRoom.owner_id == owner,
        ))
    if scope.get("assignmentId"):
        assignment = db.session.scalar(select(Assignment.title).where(
            Assignment.id == scope["assignmentId"], Assignment.owner_id == owner, Assignment.visible(),
        ))
    if not group or not assignment:
        not_found()
    parts = [group, assignment]
    if scope.get("fromDate") or scope.get("toDate"):
        parts.append(f"{scope.get('fromDate', '最早')} 至 {scope.get('toDate', '今天')} 发布")
    return " · ".join(parts)


def analysis(owner, params, aliases):
    roster_rows = roster(owner, params)
    totals = version_stats()
    base = select(
        roster_rows.c.assignment_id, Submission.id, Submission.total_units, totals.c.max_units,
    ).select_from(roster_rows).join(Assignment, Assignment.id == roster_rows.c.assignment_id).join(
        totals, totals.c.version_id == Assignment.version_id
    ).outerjoin(Submission, and_(Submission.student_id == roster_rows.c.student_id,
                                 Submission.assignment_id == roster_rows.c.assignment_id)).subquery()
    assigned, submitted, graded, average = db.session.execute(select(
        func.count(), func.count(base.c.id), func.count(base.c.total_units),
        func.avg(base.c.total_units * 100.0 / func.nullif(base.c.max_units, 0)),
    ).select_from(base)).one()
    if not graded:
        raise ApiError(422, "AI_NO_GRADES", "所选范围内暂无已评分答卷，请调整筛选条件。")
    graded_rows = select(base.c.id).where(base.c.total_units.is_not(None)).subquery()
    return {"expected": assigned, "submitted": submitted, "graded": graded,
            "averagePercent": round(average or 0, 1), "skills": skills(graded_rows, aliases, individual=False).get("all", [])}


def selected(owner, ids):
    totals = version_stats()
    rows = db.session.execute(
        select(Submission, User.display_name, User.username, Assignment.title, totals.c.max_units)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .join(totals, totals.c.version_id == Assignment.version_id)
        .join(User, User.id == Submission.student_id)
        .where(Assignment.owner_id == owner, Assignment.visible(), Submission.id.in_(ids),
               Submission.total_units.is_not(None), Submission.judge_pending.is_(False))
    ).all()
    if len(rows) != len(ids) or not ids:
        raise ApiError(404, "AI_SUBMISSION_UNAVAILABLE", "请选择本人已评分且正常发布的答卷，每份只能选一次。")
    by_id = {row[0].id: row for row in rows}
    return [by_id[key] for key in ids]


def project(owner, kind, params):
    aliases, versions = {}, {}
    if kind == "analytics":
        content = analysis(owner, params, aliases)
    else:
        ids = params["submissionIds"]
        records = selected(owner, ids)
        scope = select(Submission.id).where(Submission.id.in_(ids)).subquery()
        per_student = skills(scope, aliases, individual=True)
        versions = {row[0].id: row[0].revision for row in records}
        content = {"papers": [
            {"index": i, "percent": rate(paper.total_units, maximum), "skills": per_student.get(paper.id, [])}
            for i, (paper, _, _, _, maximum) in enumerate(records, 1)
        ]}
    used = {row["skill"] for section in content.get("papers", [content]) for row in section["skills"]}
    labels = {alias: name for name, alias in aliases.items() if alias in used}
    data = {"content": content, "labels": labels}
    revision = sha256(canonical([data, versions, params])).hexdigest()
    return {**data, "revision": revision}


def checked_project(owner, kind, params):
    preview = project(owner, kind, params["scope"])
    if preview["revision"] != params["previewRevision"]:
        raise ApiError(409, "AI_PREVIEW_CHANGED", "成绩或所选范围已变更，请重新预览。")
    return preview


def render(provider, kind, preview):
    context = preview["content"]
    result = provider.complete(ANALYSIS if kind == "analytics" else COMMENTS, context, structured=kind == "comments")

    def restore(text, limit, allowed):
        if not isinstance(text, str) or not text.strip() or len(text) > limit:
            raise ValueError
        if set(TOKEN.findall(text)) - allowed:
            raise ValueError
        # Teacher labels never go to the model. Display them as plain text only.
        return TOKEN.sub(lambda m: preview["labels"][m.group()], checked_learning_text(text.strip()))

    try:
        if kind == "analytics":
            return {"text": restore(result.text, 6000, set(preview["labels"]))}, result
        items = strict_json(result.text.encode(), "ai")["comments"]
        papers = context["papers"]
        if not isinstance(items, list) or len(items) != len(papers):
            raise ValueError
        by_index = {}
        for item in items:
            key = item["index"]
            if type(key) is not int or not 1 <= key <= len(papers) or key in by_index:
                raise ValueError
            allowed = {s["skill"] for s in papers[key - 1]["skills"]} & preview["labels"].keys()
            comment = restore(item["comment"], 400, allowed)
            if len(comment) > 600:
                raise ValueError
            by_index[key] = comment
        return {"comments": [by_index[i] for i in range(1, len(papers) + 1)]}, result
    except (ApiError, KeyError, TypeError, ValueError, IndexError):
        raise JobError("AI_OUTPUT_INVALID", retryable=False) from None
