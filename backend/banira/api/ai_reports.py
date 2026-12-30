"""Verified previews, expiring teacher suggestions and explicit, versioned feedback."""

from typing import Annotated, Literal

from flask import Blueprint, request
from pydantic import Field, StringConstraints
from sqlalchemy import select

from ..ai import reports
from ..common import ApiError, Input, audit, not_found, now, page_of, payload, role_required, write
from ..models import AiRequest, db
from ..ops_permit import owner_id
from .ai import Key, enabled, queue, request_summary, require_consent, stop_job
from .teacher import review_record

bp = Blueprint("ai_reports", __name__)
PATH = "/teacher/ai/reports"
Comment = Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)]


class ReportScope(Input):
    assignmentId: Key | None = None
    classId: Key | None = None
    fromDate: Key | None = None
    toDate: Key | None = None
    submissionIds: Annotated[list[Key], Field(max_length=20)] = []


class ReportPreview(Input):
    kind: Literal["analytics", "comments"]
    scope: ReportScope


class ReportRequest(ReportPreview):
    consent: bool
    previewRevision: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class PublishComment(Input):
    submissionId: Key
    comment: Comment


class PublishComments(Input):
    comments: Annotated[list[PublishComment], Field(min_length=1, max_length=20)]


class EditComment(Input):
    comment: Comment
    revision: Annotated[int, Field(ge=0)]


def report_params(body):
    if not enabled(body.kind):
        raise ApiError(503, "AI_DISABLED", "学校未启用这项 AI 功能。")
    scope = body.scope.model_dump(exclude_none=True)
    if (body.kind == "analytics" and scope["submissionIds"]) or (body.kind == "comments"
            and (not scope["submissionIds"] or len(scope) != 1)):
        raise ApiError(422, "AI_SCOPE", "学情分析请使用班级和作业筛选，批量评语请仅选择答卷。")
    return scope


def owned(task_id):
    item = db.session.get(AiRequest, task_id)
    if (not item or item.kind not in {"analytics", "comments"}
            or item.owner_id != owner_id() or item.expires_at <= now()):
        not_found()
    return item


def summary(item):
    return {**request_summary(item), "kind": item.kind,
            "count": len(item.request.get("scope", {}).get("submissionIds", []))}


@bp.get(PATH)
@role_required("teacher")
def history():
    kind = request.args.get("kind")
    if kind not in {"analytics", "comments"}:
        raise ApiError(422, "AI_KIND", "请选择学情分析或批量评语。")
    query = select(AiRequest).where(AiRequest.kind == kind, AiRequest.owner_id == owner_id(),
                                    AiRequest.expires_at > now()).order_by(AiRequest.created_at.desc(), AiRequest.id)
    return {"enabled": enabled(kind), "items": page_of(query, summary)}


@bp.post(PATH + "/preview")
@role_required("teacher")
def preview():
    body = payload(ReportPreview)
    return reports.project(owner_id(), body.kind, report_params(body))


@bp.post(PATH)
@write
@role_required("teacher")
def create_report():
    body = payload(ReportRequest)
    require_consent(body.consent)
    params = {"scope": report_params(body), "previewRevision": body.previewRevision}
    reports.checked_project(owner_id(), body.kind, params)
    item = queue(body.kind, params)
    audit("request_ai_" + body.kind, "ai_request", item.id)
    return summary(item), 202


@bp.get(PATH + "/<task_id>")
@role_required("teacher")
def detail(task_id):
    item = owned(task_id)
    info = summary(item)
    if not item.result:
        return info
    info["scope"] = item.request["scope"]
    if item.kind == "analytics":
        info["scopeLabel"] = reports.scope_label(owner_id(), info["scope"])
        info["text"] = item.result["text"]
        return info
    rows = reports.selected(owner_id(), item.request["scope"]["submissionIds"])
    info["comments"] = [
        {"submissionId": row.id, "name": name, "username": username, "title": title,
         "previous": row.teacher_comment, "suggestion": suggestion}
        for (row, name, username, title, _), suggestion in zip(rows, item.result["comments"], strict=True)
    ]
    return info


@bp.post(PATH + "/<task_id>/cancel")
@write
@role_required("teacher")
def cancel(task_id):
    item = owned(task_id)
    if item.state == "PENDING":
        stop_job(item)
        item.state, item.request = "CANCELLED", {}
    return summary(item)


def set_comment(paper, text):
    if paper.teacher_comment != text:
        paper.teacher_comment = text
        paper.revision += 1
        audit("teacher_comment", "submission", paper.id, detail={"revision": paper.revision})


@bp.post(PATH + "/<task_id>/publish")
@write
@role_required("teacher")
def publish(task_id):
    item = owned(task_id)
    body = payload(PublishComments)
    if item.kind != "comments" or item.state != "SUCCEEDED":
        raise ApiError(409, "AI_NOT_READY", "评语尚未生成或已发布。")
    reports.checked_project(owner_id(), item.kind, item.request)
    ids = item.request["scope"]["submissionIds"]
    comments = {entry.submissionId: entry.comment for entry in body.comments}
    if len(comments) != len(body.comments) or not set(comments) <= set(ids) or not all(comments.values()):
        raise ApiError(422, "AI_COMMENT_SELECTION", "请检查答卷范围、重复项和空白评语。")
    for row, *_ in reports.selected(owner_id(), ids):
        if row.id in comments:
            set_comment(row, comments[row.id])
    item.state = "ACCEPTED"
    audit("publish_ai_comments", "ai_request", item.id, detail={"count": len(comments)})
    return {"message": f"已保存 {len(comments)} 份评语，学生可在成绩公开后查看。"}


@bp.put("/teacher/submissions/<submission_id>/comment")
@write
@role_required("teacher")
def edit_comment(submission_id):
    paper, _, _ = review_record(submission_id)
    body = payload(EditComment)
    if paper.revision != body.revision:
        raise ApiError(409, "GRADE_CONFLICT", "答卷已更新，请刷新后重新编辑。")
    set_comment(paper, body.comment)
    return {"message": "答卷评语已保存。" if body.comment else "答卷评语已清除。"}
