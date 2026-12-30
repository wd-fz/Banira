"""Regenerate the checked-in HTTP contract with `uv run --project backend python scripts/openapi.py`."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S = {"type": "string"}
I = {"type": "integer"}
B = {"type": "boolean"}
D = {"type": "string", "format": "date-time"}
NULL_INT = {"type": ["integer", "null"]}


def ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def array(item):
    return {"type": "array", "items": item}


def nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


def obj(optional=(), **fields):
    return {"type": "object", "properties": fields, "required": [name for name in fields if name not in optional]}


def page(item):
    return obj(items=array(item), page=I, pageSize=I, total=I)


def merge(schema, **fields):
    return obj(**schema["properties"], **fields)


def content(schema, mime="application/json"):
    return {mime: {"schema": schema}}


def specification():
    from banira.api.account import Appearance, Login, PasswordChange, Profile, StudentActivity
    from banira.api.admin import Authorize, NewTeacher, SettingsInput
    from banira.api.admin_updates import (
        UpdateCancelInput,
        UpdateCheckInput,
        UpdateRequestInput,
    )
    from banira.api.ai import (
        AcceptInput,
        ConversationInput,
        GenerationInput,
        LearningInput,
        LearningSettings,
    )
    from banira.api.ai_admin import AIProbe, AIUpdate
    from banira.api.ai_reports import EditComment, PublishComments, ReportPreview, ReportRequest
    from banira.api.bank import (
        AddToDraft,
        AssemblyInput,
        BankEdit,
        BankInput,
        ImportVersion,
        TagQuestions,
    )
    from banira.api.classes import ClassInput, ClassUpdate, StudentInput, StudentTransfer
    from banira.api.editor import CommitDraft, CreateDraft, DraftRevision, EditDraft
    from banira.api.exports import ExportAuthorization, ExportInput
    from banira.api.homework import CloudImport, CreateHomework, KnowledgeInput
    from banira.api.live import LiveAnswerInput, LiveQuizControl, LiveQuizInput
    from banira.api.practice import PracticeAnswers, PracticeInput, ReviewStatus
    from banira.api.schedule import (
        ScheduleEdit,
        ScheduleInput,
        ScheduleRevision,
        SupplementInput,
        SupplementPreview,
    )
    from banira.api.spreadsheet import CommitImport
    from banira.api.student import DraftInput, SubmitInput
    from banira.api.teacher import Deadline, GradeSet, PublishInput, RenameInput, StopInput

    from banira.mcp.account import Access, Decision

    schemas = {}
    for model in (Access, Decision, AIProbe, AIUpdate, EditComment, PublishComments, ReportPreview, ReportRequest,
                  Appearance, Login, PasswordChange, Profile, StudentActivity, ClassInput, ClassUpdate, StudentInput, StudentTransfer, CloudImport,
                  CreateHomework, DraftInput, SubmitInput, Deadline, GradeSet, PublishInput, RenameInput, StopInput, KnowledgeInput,
                  CommitDraft, CreateDraft, DraftRevision, EditDraft, AddToDraft, AssemblyInput, BankEdit,
                  BankInput, ImportVersion, TagQuestions, ScheduleEdit, ScheduleInput, ScheduleRevision,
                  SupplementInput, SupplementPreview, CommitImport, Authorize, NewTeacher, SettingsInput,
                  UpdateCheckInput, UpdateRequestInput, UpdateCancelInput,
                  PracticeAnswers, PracticeInput, ReviewStatus, LiveAnswerInput, LiveQuizControl, LiveQuizInput,
                  AcceptInput, ConversationInput, GenerationInput, LearningInput, LearningSettings, ExportAuthorization, ExportInput):
        schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
        schemas.update(schema.pop("$defs", {}))
        schemas[model.__name__] = schema

    # Password policy is checked in auth.hash_password after current-password verification.
    schemas["PasswordChange"]["properties"]["newPassword"]["minLength"] = 4
    answers = {"type": "object", "additionalProperties": ref("AnswerValue")}
    for name in ("DraftInput", "SubmitInput"):
        schemas[name]["properties"]["answers"] = answers

    status = {"type": "string", "enum": ["NOT_STARTED", "IN_PROGRESS", "PENDING_JUDGE", "PENDING_REVIEW", "GRADED", "EXPIRED"]}
    score = obj(objectiveScoreUnits=I, objectiveMaxUnits=I, totalScoreUnits=NULL_INT, maxScoreUnits=I)
    student_score = obj(objectiveScoreUnits=NULL_INT, objectiveMaxUnits=I, totalScoreUnits=NULL_INT, maxScoreUnits=I, scoresWithheld=B)
    policy = {"enum": ["question", "submission", "deadline"]}
    verdicts = array({"enum": ["AC", "WA", "CE", "RE", "TLE", "OLE", "SKIPPED"]})
    matches = {"type": "object", "additionalProperties": B}
    graded = obj(("scoreUnits", "feedback", "withheld", "firstScoreUnits", "tests", "verdicts", "blankMatches", "judgeOnHandIn",
                  "solution", "explanation", "explanationFormat"), question=ref("PublicQuestion"),
                 verdicts=verdicts, blankMatches=matches, judgeOnHandIn=B, withheld=B, firstScoreUnits=NULL_INT,
                 answer=ref("AnswerValue"), scoreUnits=NULL_INT, feedback=S, tests=obj(passed=I, total=I),
                 solution=ref("AnswerValue"), explanation=S, explanationFormat=ref("ContentFormat"))
    sample = obj(input=S, output=S)
    check = obj(("verdict", "stdout", "stderr", "truncated"), stdout=S, stderr=S, truncated=B, passed=B, status={"enum": ["ok", "error", "timeout", "output_limit", "skipped"]},
                verdict={"enum": ["AC", "WA", "CE", "RE", "TLE", "OLE"]})
    token = {"type": "string", "format": "uri"}
    summaries = obj(id=S, title=S, renderer=ref("Renderer"), versionCount=I, updatedAt=D)
    schemas.update({
        "Error": obj(error=obj(code=S, message=S, details={"type": "object"}, requestId=S)),
        "Message": obj(message=S),
        "StudentSession": obj(key={"type": "string", "pattern": "^[0-9a-f]{64}$"},
                              remainingMs={"type": "integer", "minimum": 0}),
        "Viewer": obj(id=S, username=S, role={"enum": ["teacher", "student", "admin"]}, displayName=S,
                      avatarUrl=nullable(S), mustChangePassword=B, appearance=ref("Appearance"), schoolTimeZone=S,
                      personalDraftsAllowed=B, studentSession=nullable(ref("StudentSession"))),
        "Renderer": {"enum": ["native", "html"]},
        "ContentFormat": {"enum": ["plain", "markdown"]},
        "Option": obj(("textFormat",), id=S, text=S, textFormat=ref("ContentFormat")),
        "AssignmentStatus": status,
        "AnswerValue": {"oneOf": [S, B, array(S), {"type": "object", "additionalProperties": S}, {"type": "null"}]},
        "PublicQuestion": obj(("options", "blanks", "code", "samples", "contentFormat", "language", "starterCode", "ignoreInputPrompts"), id=S, content=S, maxScoreUnits=I,
                              contentFormat=ref("ContentFormat"),
                              type={"enum": ["single_choice", "multiple_choice", "true_false", "fill_blank", "programming", "programming_full", "short_answer", "essay"]},
                              options=array(ref("Option")), blanks=array(obj(("label",), id=S, label=S)),
                              code=S, samples=array(sample), language={"const": "python"}, starterCode=S, ignoreInputPrompts=B),
        "StudentAssignment": obj(id=S, versionId=S, title=S, description=S, descriptionFormat=ref("ContentFormat"),
                                 classLabel=nullable(S), renderer=ref("Renderer"),
                                 status=status, publishedAt=D, deadlineAt=nullable(D), solutionPolicy=policy, allowRetry=B, stoppedAt=nullable(D), questionCount=I, answeredCount=NULL_INT, maxScoreUnits=I),
        "HtmlResource": obj(url=token, status={"enum": ["loading", "ready"]}),
        "Draft": obj(answers=answers, revision=I, updatedAt=nullable(D), confirmed=array(graded),
                     retries=array(obj(("hint",), questionId=S, pending=B, unavailable=B, hint=S))),
        "Receipt": merge(student_score, id=S, submittedAt=D, status={"enum": ["PENDING_JUDGE", "PENDING_REVIEW", "GRADED"]}),
        "StudentResult": merge(student_score, teacherComment=S, assignment=ref("StudentAssignment"), submittedAt=D, answers=array(graded)),
        "History": merge(student_score, id=S, title=S, classLabel=nullable(S), submittedAt=D, status=status),
        "Class": obj(id=S, name=S, grade=nullable(S), memberCount=I, archivedAt=nullable(D), deletedAt=nullable(D)),
        "Student": obj(id=S, username=S, displayName=S, active=B, managed=B, canReactivate=B),
        "Credentials": obj(("message",), message=S, credentials=array(obj(username=S, temporaryPassword=S))),
        "Template": summaries,
        "ImportResult": obj(templateId=S, versionId=S, message=S),
        "Source": obj(id=S, name=S),
        "SourceFiles": obj(sourceId=S, path=S, files=array(obj(id=S, name=S, directory=B)), nextCursor=nullable(S)),
        "TeacherVersion": obj(id=S, version=I, title=S, renderer=ref("Renderer"), createdAt=D,
                              description=S, descriptionFormat=ref("ContentFormat"),
                              questions=array(ref("PublicQuestion")), grading={"type": "object"}, explanations={"type": "object", "additionalProperties": S},
                              explanationFormats={"type": "object", "additionalProperties": ref("ContentFormat")},
                              knowledge={"type": "object", "additionalProperties": array(S)}, html=nullable(ref("HtmlResource"))),
        "Publication": obj(id=S, title=S, publishedAt=D, deadlineAt=nullable(D), classLabel=S,
                           audienceCount=I, submittedCount=I, reviewCount=I, solutionPolicy=policy, allowRetry=B,
                           canWithdraw=B, stoppedAt=nullable(D), withdrawnAt=nullable(D), hideUnstarted=B),
        "Submissions": obj(assignments=array(ref("Option")), classes=array(ref("Option")), rows=page(obj(
            id=nullable(S), studentName=S, studentId=S, username=S, assignmentId=S, classLabel=S, assignmentTitle=S, status=status, submittedAt=nullable(D),
            totalScoreUnits=NULL_INT, maxScoreUnits=I, confirmedCount=I, questionCount=I))),
        "Review": obj(id=S, assignmentId=S, draftVersionId=nullable(S), assignmentTitle=S, studentName=S, studentId=S, username=S, classLabel=S,
                      previousId=nullable(S), nextId=nullable(S), revision=I, submittedAt=D,
                      score=score, teacherComment=S, answers=array(obj(
                          ("scoreUnits", "feedback", "detail", "tests", "solution", "accepted"), question=ref("PublicQuestion"),
                          solution=ref("AnswerValue"), accepted={"type": "object", "additionalProperties": array(S)},
                          answer=ref("AnswerValue"), scoreUnits=NULL_INT, firstScoreUnits=NULL_INT, feedback=S, editable=B, manuallyGraded=B,
                          detail=nullable(obj(("unavailable", "blanks", "error", "autoScoreUnits", "adoptedBlanks"),
                                              adoptedBlanks=array(S),
                                              blanks={"type": "object", "additionalProperties": B},
                                              tests=array(check), unavailable=B, error=S, autoScoreUnits=I)),
                          tests=array(obj(input=S, output=S, scoreUnits=I))))),
        "Metric": obj(("description",), label=S, value=nullable(S), description=S),
        "AnalyticsFacts": obj(
            generatedAt=D,
            classes=array(obj(id=S, name=S, archived=B, deleted=B)),
            students=array(obj(id=S, name=S, username=S, active=B)),
            questions=array(obj(key=S, type=S, maxUnits=I, knowledge=array(S), content=S)),
            assignments=array(obj(id=S, title=S, publishedAt=D, deadlineAt=nullable(D), stoppedAt=nullable(D), questions=array(I))),
            unanswered=array(I),
            recipients={"type": "array", "description": "[assignment, student, class] indexes",
                        "items": {"type": "array", "items": I, "minItems": 3, "maxItems": 3}},
            members={"type": "array", "description": "[class, student] indexes",
                     "items": {"type": "array", "items": I, "minItems": 2, "maxItems": 2}},
            submissions={"type": "array", "description": "[assignment, student, submittedAt, status, totalUnits|null]",
                         "items": {"type": "array", "minItems": 5, "maxItems": 5}},
            answers={"type": "array", "description": "[submission, question, units|null]",
                     "items": {"type": "array", "minItems": 3, "maxItems": 3}}),
        "Analytics": obj(("chart", "breakdown", "exportUrl", "exportPath", "overview", "facts"), assignments=array(ref("Option")),
                         classes=array(ref("Option")), students=array(ref("Option")), metrics=array(ref("Metric")),
                         chart=obj(title=S, unit={"enum": ["%", "分"]}, points=array(obj(label=S, value={"type": ["number", "null"]}))),
                         breakdown=array(ref("Metric")), exportUrl=S, exportPath=S,
                         overview=obj(
                             classes=array(obj(id=S, name=S, average={"type": ["number", "null"]}, students=array(obj(
                                 id=S, name=S, assigned=I, submitted=I, pending=I, average={"type": ["number", "null"]})))),
                             assignments=array(obj(id=S, title=S, deadlineAt=nullable(D), audience=I, submitted=I, pending=I,
                                                   average={"type": ["number", "null"]}))),
                         facts=ref("AnalyticsFacts")),
    })

    paths = {}

    def add(method, path, title, response, *, body=None, upload=None, role=None, status=200, parameters=(), mime="application/json"):
        parameters = list(parameters)
        parameters.extend((name[1:-1], S, "path") for name in path.split("/") if name.startswith("{"))
        verb = method.lower()
        write = method not in {"GET", "HEAD"}
        operation = {
            "summary": title,
            "tags": [role or "account"],
            "security": [
                {**({cookie: []} if role else {}), **({"csrf": []} if write else {})}
                for cookie in (["session", "localSession"] if role else [""])
            ] if (role or write) else [],
            "responses": {str(status): {"description": "成功", "content": content(response, mime)}},
        }
        if role in {"teacher", "student", "admin"}:
            operation["x-role"] = role
        operation["responses"]["default"] = {"description": "统一错误响应", "content": content(ref("Error"))}
        if parameters:
            operation["parameters"] = [
                {"name": name, "in": where, "required": where == "path" or any(required), "schema": schema}
                for name, schema, where, *required in parameters
            ]
        if body or upload:
            schema = ref(body) if body else obj(
                ("questionsFile",), **{name: {"type": "string", "format": "binary"} for name in upload})
            operation["requestBody"] = {"required": True, "content": content(schema, "multipart/form-data" if upload else "application/json")}
        paths.setdefault(f"/api/v1{path}", {})[verb] = operation

    pg = (("page", I, "query"), ("pageSize", I, "query"))
    scope = (("class", S, "query"), ("from", {"type": "string", "format": "date"}, "query"),
             ("to", {"type": "string", "format": "date"}, "query"))
    state = (("status", S, "query"),)
    teacher = {"role": "teacher"}
    student = {"role": "student"}
    account = {"role": "account"}
    add("GET", "/health", "服务健康状态", obj(status={"const": "ok"}))
    add("GET", "/python-runner", "独立资源端 Python 运行入口", obj(url=token), role="account")
    add("GET", "/auth/csrf", "获取 CSRF 令牌", obj(csrfToken=S))
    add("POST", "/auth/login", "登录并轮换会话", ref("Viewer"), body="Login")
    add("POST", "/auth/activity", "根据学生实际操作延长当前会话，后台轮询不会续期",
        ref("StudentSession"), body="StudentActivity", **student)
    add("POST", "/auth/logout", "撤销当前会话", ref("Message"), **account)
    add("GET", "/auth/me", "查看当前账号", {"oneOf": [ref("Viewer"), obj(viewer={"type": "null"})]})
    add("PATCH", "/me", "修改昵称", ref("Viewer"), body="Profile", **account)
    add("POST", "/me/avatar", "上传头像", ref("Viewer"), upload=("file",), **account)
    add("GET", "/me/avatar/{asset}", "读取自己的头像", {"type": "string", "format": "binary"}, mime="image/webp", **account)
    add("POST", "/me/password", "修改密码并撤销旧会话", ref("Viewer"), body="PasswordChange", **account)
    add("GET", "/me/preferences", "查看界面引擎、动态配色、字号和动画设置", ref("Appearance"), **account)
    add("PUT", "/me/preferences", "保存界面引擎、动态配色、字号和动画设置，省略的扩展选项保留原值", ref("Appearance"), body="Appearance", **account)

    mcp = "/me/mcp"
    consent = obj(id=S, name=S, callback=S, scope=S)
    connection = obj(id=S, name=S, tools=array(S), fullAccess=B, oauth=B, scope=S, expiresAt=D, lastUsed=nullable(D))
    tool = obj(name=S, label=S, mode={"enum": ["read", "write", "confirm"]})
    pending = obj(id=S, name=S, tool=S, targets=array(S), arguments={"type": "object"}, expiresAt=D)
    event = obj(at=D, action=S, client=S, tool=nullable(S))
    add("GET", mcp, "教师本人查看 MCP 授权、待确认操作和访问历史",
        obj(url=token, consent=nullable(consent), tools=array(tool), connections=array(connection),
            pending=array(pending), events=array(event)), parameters=(("flow", S, "query"),), **account)
    add("POST", mcp, "教师本人签发凭证或处理 OAuth 授权",
        {"oneOf": [obj(token=S, id=S), obj(redirect=token)]}, body="Access", **account)
    add("PUT", mcp + "/connections/{key}", "教师本人修改工具权限", ref("Message"), body="Access", **account)
    add("DELETE", mcp + "/connections/{key}", "教师本人撤销连接", ref("Message"), **account)
    add("POST", mcp + "/pending/{key}", "教师本人确认或拒绝操作",
        obj(("result",), message=S, result={}), body="Decision", **account)

    admin = {"role": "admin"}
    admin_user = obj(id=S, username=S, displayName=S, role={"enum": ["teacher", "student", "admin"]}, active=B, mustChangePassword=B)
    admin_settings = obj(schoolName=S, personalDrafts=B, classroomLimit=I, aiEnabled=B, revision=I)
    admin_job = obj(id=S, kind=S, state=S, attempts=I, maxAttempts=I, availableAt=D, updatedAt=D, errorCode=nullable(S))
    count_map = {"type": "object", "additionalProperties": I}
    add("GET", "/admin/overview", "系统运行概况", obj(database=S, migration=S, users=count_map,
        classCount=I, jobs=count_map, sandboxInstalled=B, freeBytes=I,
        releaseVersion=nullable(S), serverNow=D, schoolTimeZone=S, workerLastSeen=nullable(D), workerOnline=B, lastBackupAt=nullable(D),
        ai=obj(configured=B, enabled=B, learningEnabled=B, monthRequests=I, monthLimit=I)), **admin)
    add("GET", "/admin/users", "查询账号", page(admin_user),
        parameters=(*pg, ("q", S, "query"), ("role", S, "query")), **admin)
    add("POST", "/admin/users", "创建教师账号", ref("Credentials"), body="NewTeacher", status=201, **admin)
    add("POST", "/admin/users/{user_id}/{operation}", "停用、重新启用学生、重置密码或撤销会话",
        {"anyOf": [ref("Message"), ref("Credentials")]}, body="Authorize", **admin)
    add("GET", "/admin/settings", "读取非秘密系统设置", admin_settings, **admin)
    add("PATCH", "/admin/settings", "保存系统设置", merge(admin_settings, message=S), body="SettingsInput", **admin)
    add("GET", "/admin/jobs", "查询任务元数据", page(admin_job), parameters=pg + state, **admin)
    add("POST", "/admin/jobs/{job_id}/retry", "重新排队失败的备份任务", obj(id=S, message=S), body="Authorize", status=202, **admin)
    add("GET", "/admin/audit", "分页查看操作日志",
        page(obj(id=S, actorId=nullable(S), action=S, targetType=S, targetId=S, createdAt=D, detail=nullable({"type": "object"}))),
        parameters=pg, **admin)
    add("GET", "/admin/backups", "查看备份记录与校验值",
        page(merge(admin_job, cleanupAfter=nullable(D), sha256=nullable(S))), parameters=pg, **admin)
    add("POST", "/admin/backups", "排队执行受控备份", obj(id=S, message=S), body="Authorize", status=202, **admin)
    update_request = obj(requestId=S, revision=I, state=S, phase=nullable(S), targetVersion=nullable(S),
                         notBefore=nullable(D), expiresAt=nullable(D), updatedAt=nullable(D), errorCode=nullable(S))
    add("GET", "/admin/updates/status", "查看运行版本与维护代理状态",
        obj(schemaVersion=I, currentVersion=nullable(S), currentDigest=nullable(S), mode=S, schoolTimeZone=S,
            schemaRevision=nullable(S), agent=S, agentLastSeenAt=nullable(D), checkedAt=nullable(D),
            components=nullable(obj(cli=S, agent=S, compatible=B, sampledAt=D)),
            checkErrorCode=nullable(S), phase=S, backupAt=nullable(D), canRequest=B, activeRequest=nullable(update_request),
            candidate=nullable(obj(version=S, digest=nullable(S), schemaRevision=S, notes=S))), **admin)
    add("POST", "/admin/updates/check", "请求维护代理检查正式版本", obj(id=S, message=S),
        body="UpdateCheckInput", status=202, **admin)
    add("GET", "/admin/updates/requests", "查询更新历史", page(update_request), parameters=pg, **admin)
    add("POST", "/admin/updates/requests", "申请维护窗口并等待宿主机审批", obj(id=S, message=S),
        body="UpdateRequestInput", status=202, **admin)
    add("GET", "/admin/updates/requests/{identity}", "查询更新申请及撤销状态",
        merge(update_request, cancelPending=B, cancelErrorCode=nullable(S)), **admin)
    add("POST", "/admin/updates/requests/{identity}/cancel", "申请撤销尚未执行的更新", obj(id=S, message=S),
        body="UpdateCancelInput", status=202, **admin)

    classes = "/teacher/classes"
    roster = classes + "/{class_id}/students"
    roster_filters = pg + (("q", S, "query"),)
    add("GET", classes, "教师的班级列表", page(ref("Class")),
        parameters=pg + (("deleted", {"enum": ["0", "1"]}, "query"),), **teacher)
    add("POST", classes, "新建班级", ref("Class"), body="ClassInput", status=201, **teacher)
    add("GET", classes + "/{class_id}", "班级与学生", obj(
        classInfo=ref("Class"), students=page(ref("Student")), transferTargets=array(ref("Option")),
    ), parameters=roster_filters, **teacher)
    add("PATCH", classes + "/{class_id}", "编辑或归档班级", ref("Class"), body="ClassUpdate", **teacher)
    add("POST", classes + "/{class_id}/restore", "取消归档班级", ref("Message"), **teacher)
    add("DELETE", classes + "/{class_id}", "删除班级并保留名单和历史记录", ref("Message"), **teacher)
    add("POST", classes + "/{class_id}/recover", "恢复已删除班级", ref("Message"), **teacher)
    add("GET", roster, "学生名单", page(ref("Student")), parameters=roster_filters, **teacher)
    add("POST", roster + "/transfer", "将一名或多名学生调到本人管理的其他班级",
        ref("Message"), body="StudentTransfer", **teacher)
    add("POST", roster, "创建学生并使用统一初始密码，首次登录无需改密", ref("Credentials"), body="StudentInput", status=201, **teacher)
    add("POST", roster + "/batch", "批量创建学生并使用统一初始密码，首次登录无需改密", ref("Credentials"), upload=("file",), status=201, **teacher)
    add("DELETE", roster + "/{student_id}", "移出班级", ref("Message"), **teacher)
    add("POST", "/teacher/students/{student_id}/reset-password", "重置学生为初始密码，撤销旧会话且不强制改密", ref("Credentials"), **teacher)
    add("POST", "/teacher/students/{student_id}/deactivate", "停用学生账号", ref("Message"), **teacher)

    add("POST", "/teacher/students/{student_id}/reactivate", "重新启用本人停用的学生账号", ref("Message"), **teacher)
    templates = "/teacher/homeworks"
    sources = "/teacher/storage"
    add("GET", templates, "作业模板列表", obj(templates=page(ref("Template")), sources=array(ref("Source"))), parameters=pg, **teacher)
    add("POST", templates, "创建空模板", ref("Template"), body="CreateHomework", status=201, **teacher)
    for path in (templates + "/import", templates + "/{homework_id}/versions/import"):
        add("POST", path, "上传并校验作业版本", ref("ImportResult"), upload=("file", "questionsFile"), status=201, **teacher)
    add("GET", templates + "/{homework_id}/versions", "模板历史与教师预览", obj(
        template=ref("Template"), versions=array(ref("TeacherVersion")), sources=array(ref("Source"))), **teacher)
    draft_summary = obj(id=S, title=S, revision=I, updatedAt=D, templateId=nullable(S),
                        baseVersionId=nullable(S), versionId=nullable(S))
    draft_detail = merge(draft_summary, document={"type": "object"})
    author = "/teacher/homework-drafts"
    draft_route = author + "/{draft_id}"
    add("GET", author, "教师作业草稿", page(draft_summary), parameters=pg, **teacher)
    add("POST", author, "创建作业草稿", draft_detail, body="CreateDraft", status=201, **teacher)
    add("POST", author + "/import", "导入原生作业草稿", draft_detail, upload=("file",), status=201, **teacher)
    add("POST", author + "/from-version/{version_id}", "复制原生版本为草稿，可附带指定答卷已采纳的写法", draft_detail,
        parameters=(("adoptedFrom", S, "query"),), status=201, **teacher)
    add("GET", draft_route, "读取作业草稿与本人的常用知识点", merge(draft_detail, knowledgeSuggestions=array(S)), **teacher)
    add("PUT", draft_route, "按修订保存作业草稿", draft_detail, body="EditDraft", **teacher)
    add("DELETE", draft_route, "归档作业草稿", ref("Message"), body="DraftRevision", **teacher)
    add("POST", draft_route + "/validate", "验证完整作业草稿",
        obj(message=S, totalScoreUnits=I), body="EditDraft", **teacher)
    add("POST", draft_route + "/commit", "冻结为正式模板版本", ref("ImportResult"), body="CommitDraft", status=201, **teacher)
    paths["/api/v1" + draft_route + "/commit"]["post"]["responses"]["200"] = {
        "description": "幂等重试", "content": content(ref("ImportResult")),
    }
    add("GET", draft_route + "/export", "导出 HWF 草稿", {"type": "object"}, **teacher)
    version_export = "/teacher/versions/{version_id}/export"
    add("GET", version_export, "导出原生 JSON 或 HTML ZIP", {"type": "object"}, **teacher)
    paths["/api/v1" + version_export]["get"]["responses"]["200"]["content"].update(
        content({"type": "string", "format": "binary"}, "application/zip")
    )
    bank = "/teacher/question-bank"
    bank_item = bank + "/{question_id}"
    bank_revision = obj(revisionId=S, revision=I, question={"type": "object"}, chapter=S, difficulty=I, createdAt=D)
    bank_card = merge(bank_revision, id=S, archivedAt=nullable(D))
    add("GET", bank, "检索私人题库", page(bank_card),
        parameters=(*pg, *((field, S, "query") for field in ("q", "kind", "knowledge", "chapter", "difficulty", "status"))),
        **teacher)
    add("POST", bank, "收录题目", merge(bank_card, duplicate=B, message=S), body="BankInput", status=201, **teacher)
    add("GET", bank_item, "读取题库题目", bank_card, **teacher)
    add("PATCH", bank_item, "保存题目新版本", merge(bank_card, message=S), body="BankEdit", **teacher)
    add("DELETE", bank_item, "归档题库题目", ref("Message"), **teacher)
    add("GET", bank_item + "/revisions", "题目版本历史", page(bank_revision), parameters=pg, **teacher)
    add("POST", bank + "/tag", "批量追加知识点", ref("Message"), body="TagQuestions", **teacher)
    add("POST", bank + "/import-version", "从原生版本批量收录题目",
        obj(items=array(bank_card), message=S), body="ImportVersion", status=201, **teacher)
    add("POST", bank + "/add-to-draft", "向编辑草稿加入题目快照", draft_detail, body="AddToDraft", **teacher)
    assemblies = "/teacher/assemblies"
    add("POST", assemblies + "/preview", "预览随机组卷",
        obj(seed=S, algorithmVersion=I, groups=array(array(bank_revision))), body="AssemblyInput", **teacher)
    add("POST", assemblies, "保存组卷为编辑草稿", obj(id=S, seed=S, draft=draft_detail),
        body="AssemblyInput", status=201, **teacher)
    add("GET", assemblies + "/{assembly_id}", "查询组卷来源",
        obj(id=S, draftId=S, seed=S, algorithmVersion=I, rules={"type": "object"},
            selectedRevisionIds=array(S), createdAt=D), **teacher)
    add("GET", sources + "/providers", "已配置的来源", obj(items=array(ref("Source"))), **teacher)
    add("GET", sources + "/{source_id}/files", "云端列表", ref("SourceFiles"), parameters=(("path", S, "query"), ("cursor", S, "query")), **teacher)
    add("POST", sources + "/{source_id}/import", "导入云端作业", ref("ImportResult"), body="CloudImport", status=201, **teacher)

    assign = "/teacher/assignments"
    add("GET", "/teacher/dashboard", "教师概况", obj(counts=obj(classes=I, students=I, publications=I, review=I), recent=array(ref("Publication"))), **teacher)
    add("GET", assign, "发布记录与选项", obj(
        assignments=page(ref("Publication")), versions=array(ref("Option")), classes=array(ref("Option")),
        versionQuestions={"type": "object", "additionalProperties": array(obj(id=S, type=S, content=S, knowledge=array(S)))},
        knowledgeSuggestions=array(S)), parameters=(*pg, ("deleted", {"type": "string", "enum": ["1"]}, "query")),
        **teacher)
    add("PUT", "/teacher/versions/{version_id}/knowledge", "标注题目知识点",
        obj(knowledge={"type": "object", "additionalProperties": array(S)}, message=S), body="KnowledgeInput", **teacher)
    add("POST", assign, "发布版本并冻结学生", obj(id=S, audienceCount=I, message=S), body="PublishInput", status=201, **teacher)
    add("POST", assign + "/preview", "核对作业版本、名单、分值与答案公开规则",
        obj(audienceCount=I, title=S, versionTitle=S, versionNumber=I, classNames=array(S), questionCount=I,
            maxScoreUnits=I, deadlineAt=nullable(D), solutionPolicy=policy, allowRetry=B), body="PublishInput", **teacher)
    add("POST", assign + "/{assignment_id}/withdraw", "撤回无人作答的发布", ref("Message"), **teacher)
    add("POST", assign + "/{assignment_id}/stop", "停止收题并保留答卷", ref("Message"), body="StopInput", **teacher)
    add("PATCH", assign + "/{assignment_id}/title", "修改作业显示名称", ref("Message"), body="RenameInput", **teacher)
    add("GET", assign + "/{assignment_id}", "发布详情", ref("Publication"), **teacher)
    add("PATCH", assign + "/{assignment_id}", "设置、延长或取消截止时间", obj(deadlineAt=nullable(D), message=S), body="Deadline", **teacher)
    add("DELETE", assign + "/{assignment_id}", "删除已发布作业并保留答卷", ref("Message"), **teacher)
    add("POST", assign + "/{assignment_id}/restore", "恢复回收站中的作业", ref("Message"), **teacher)
    plans = "/teacher/scheduled-publications"
    plan = obj(id=S, title=S, versionId=S, classIds=array(S), releaseAt=D, deadlineAt=nullable(D), solutionPolicy=policy, allowRetry=B,
               state={"enum": ["SCHEDULED", "PUBLISHED", "CANCELLED", "FAILED"]},
               assignmentId=nullable(S), revision=I, errorCode=nullable(S), publishedAt=nullable(D))
    add("GET", plans, "发布计划与可用选项", obj(plans=page(plan), classes=array(ref("Option")), versions=array(ref("Option"))),
        parameters=pg, **teacher)
    add("POST", plans, "创建发布计划", plan, body="ScheduleInput", status=201, **teacher)
    add("GET", plans + "/{plan_id}", "读取发布计划", plan, **teacher)
    add("PATCH", plans + "/{plan_id}", "编辑发布计划", plan, body="ScheduleEdit", **teacher)
    add("POST", plans + "/{plan_id}/cancel", "取消发布计划", plan, body="ScheduleRevision", **teacher)
    add("POST", plans + "/{plan_id}/publish-now", "立即执行发布计划", plan, body="ScheduleRevision", **teacher)
    add("POST", plans + "/{plan_id}/retry", "重新安排失败计划", plan, body="ScheduleEdit", **teacher)
    supplements = assign + "/{assignment_id}/supplement"
    supplemented = obj(id=S, addedCount=I, previousCount=I, createdAt=D)
    add("GET", supplements, "读取补发候选和操作记录",
        obj(available=B, students=page(obj(id=S, displayName=S, username=S)), history=array(supplemented)),
        parameters=pg, **teacher)
    add("POST", supplements + "/preview", "核对补发名单",
        obj(addedCount=I, students=array(obj(id=S, classIds=array(S)))), body="SupplementPreview", **teacher)
    add("POST", supplements, "冻结追加的作业名单", supplemented, body="SupplementInput", status=201, **teacher)
    paths["/api/v1" + supplements]["post"]["responses"]["200"] = {
        "description": "幂等重试", "content": content(supplemented),
    }
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    file_schema = {"type": "string", "format": "binary"}
    add("GET", "/teacher/import-templates/{kind}", "下载 Excel 模板", file_schema, mime=xlsx, **teacher)
    import_kind = {"enum": ["students", "school-students", "homework", "question-bank"]}
    schemas["SpreadsheetPreview"] = obj(
        ("school",), id=S, kind=import_kind, validCount=I, errorCount=I,
        issues=array(obj(path=S, message=S)), expiresAt=D, committed=B,
        school=obj(state={"enum": ["PREVIEW", "RUNNING", "COMPLETED", "FAILED"]},
                   processed=I, classCount=I, newClassCount=I, error=nullable(S)),
    )
    school_result = obj(spreadsheet=ref("SpreadsheetPreview"))
    add("POST", "/teacher/imports/preview", "校验并暂存 Excel 或全校学生 CSV", ref("SpreadsheetPreview"),
        upload=("file",), status=201, **teacher)
    paths["/api/v1/teacher/imports/preview"]["post"]["requestBody"]["content"] = content(
        obj(("classId",), file=file_schema, kind=import_kind, classId=S), "multipart/form-data",
    )
    add("GET", "/teacher/imports/school", "查看全校导入进度，未指定 id 时返回最近的后台任务",
        obj(spreadsheet=nullable(ref("SpreadsheetPreview"))), parameters=(("id", S, "query"),), **teacher)
    add("POST", "/teacher/imports/{import_id}/commit", "确认导入已校验的表格",
        {"anyOf": [ref("Credentials"), obj(message=S, draftId=nullable(S)), school_result]}, body="CommitImport", **teacher)
    paths["/api/v1/teacher/imports/{import_id}/commit"]["post"]["responses"]["202"] = {
        "description": "已加入全校导入队列", "content": content(school_result),
    }
    paths["/api/v1/teacher/imports/{import_id}/commit"]["post"]["responses"]["201"] = {
        "description": "已创建学生账号", "content": content(ref("Credentials")),
    }
    add("GET", "/teacher/imports/{import_id}/errors", "下载 Excel 校验报告", file_schema, mime=xlsx, **teacher)
    add("GET", "/teacher/classes/{class_id}/students.xlsx", "导出班级名单", file_schema, mime=xlsx, **teacher)
    exports = "/teacher/exports"
    workbook = obj(id=S, kind=S, state=S, errorCode=nullable(S), createdAt=D, expiresAt=D)
    add("GET", exports, "查看本人的导出任务", obj(items=page(workbook), classes=array(ref("Option")),
        assignments=array(ref("Option"))), parameters=pg, **teacher)
    add("POST", exports, "排队生成 Excel 工作簿", workbook, body="ExportInput", status=202, **teacher)
    add("GET", exports + "/{export_id}", "读取导出状态", workbook, **teacher)
    add("POST", exports + "/{export_id}/download", "用当前密码下载工作簿", file_schema, mime=xlsx,
        body="ExportAuthorization", **teacher)
    add("GET", assign + "/{assignment_id}/export.xlsx", "导出作业成绩与题目得分", file_schema,
        parameters=scope, mime=xlsx, **teacher)
    grading_filters = state + (("class", S, "query"), ("q", S, "query"))
    add("GET", assign + "/{assignment_id}/submissions", "本作业提交记录", ref("Submissions"), parameters=pg + grading_filters, **teacher)
    add("GET", "/teacher/submissions", "提交记录", ref("Submissions"), parameters=pg + grading_filters + (("assignment", S, "query"),), **teacher)
    add("GET", "/teacher/submissions/{submission_id}", "查阅答卷与当前筛选内的相邻答卷", ref("Review"), parameters=grading_filters, **teacher)
    add("PUT", "/teacher/submissions/{submission_id}/grades", "保存指定题目的分数与评语，已计分的编程题不允许清空得分", obj(message=S, status=status, revision=I), body="GradeSet", **teacher)
    add("POST", "/teacher/submissions/{submission_id}/rejudge", "完整程序重判", obj(message=S, status=status), status=202, **teacher)
    add("GET", "/teacher/analytics", "学情总览", ref("Analytics"), **teacher)
    warning = obj(
        id=S, displayName=S, username=S, grade=S, classIds=array(S), assigned=I, submitted=I, graded=I,
        average=nullable({"type": "number"}), completion={"type": "number"}, averageRank=NULL_INT,
        completionRank=I, lowAverage=B, lowCompletion=B,
    )
    add("GET", "/teacher/analytics/warnings", "学情预警，按年级排名后筛选班级", obj(
        classes=array(obj(id=S, text=S, grade=nullable(S))),
        cohorts=array(obj(grade=S, students=I, averageCount=I, completionCount=I)),
        counts=obj(total=I, average=I, completion=I, both=I), rows=page(warning),
    ), parameters=pg + scope + (("kind", {"enum": ["average", "completion", "both"]}, "query"),), **teacher)
    add("GET", "/teacher/analytics/assignments/{assignment_id}", "作业学情", ref("Analytics"), parameters=scope, **teacher)
    discussion_question = obj(
        number=I, type=S, content=S, contentFormat=ref("ContentFormat"), code=nullable(S),
        explanation=nullable(S), explanationFormat=ref("ContentFormat"), submitted=I, graded=I, empty=I,
        rate={"type": ["number", "null"]},
        choices=array(obj(text=S, format=ref("ContentFormat"), correct=B, count=I)),
        blanks=array(obj(label=S, wrong=array(obj(text=S, count=I)), empty=I, other=I)),
        verdicts=array(obj(category={"enum": ["AC", "WA", "CE", "RE", "TLE", "OLE", "SKIPPED", "NO_TESTS"]}, count=I)),
    )
    add("GET", "/teacher/analytics/assignments/{assignment_id}/discussion", "作业匿名讲评与作答分布",
        obj(questions=array(discussion_question)),
        parameters=scope + (("basis", {"enum": ["published", "submitted"]}, "query"),), **teacher)
    add("GET", "/teacher/analytics/students/{student_id}", "学生学情", ref("Analytics"), parameters=scope, **teacher)
    add("GET", assign + "/{assignment_id}/export", "导出成绩", S, mime="text/csv", parameters=scope, **teacher)

    work = "/student/assignments"
    add("GET", work, "分配给自己的作业", obj(assignments=page(ref("StudentAssignment")),
        counts=obj(todo=I, pending=I, graded=I), dueReviewCount=I, nextAssignment=nullable(ref("StudentAssignment"))), parameters=pg + state + (("q", S, "query"),), **student)
    add("GET", work + "/{assignment_id}", "作业公开题目", obj(assignment=ref("StudentAssignment"),
        questions=array(ref("PublicQuestion")), editable=B, html=nullable(ref("HtmlResource"))), **student)
    add("GET", work + "/{assignment_id}/draft", "恢复草稿", ref("Draft"), **student)
    add("PUT", work + "/{assignment_id}/draft", "保存带版本草稿", ref("Draft"), body="DraftInput", **student)
    single = work + "/{assignment_id}/questions/{question_id}/submit"
    add("POST", single, "逐题提交，按发布规则提供重试和解析，最后一题锁定后自动交卷",
        {"oneOf": [ref("Draft"), ref("Receipt")]}, body="SubmitInput", **student)
    for code in ("201", "202"):
        paths["/api/v1" + single]["post"]["responses"][code] = {
            "description": "最后一题交卷成功", "content": content(ref("Receipt")),
        }
    add("POST", work + "/{assignment_id}/submit", "正式交卷；相同请求重试返回原收据", ref("Receipt"), body="SubmitInput", status=201, **student)
    paths["/api/v1" + work + "/{assignment_id}/submit"]["post"]["responses"]["200"] = {
        "description": "幂等重试", "content": content(ref("Receipt")),
    }
    paths["/api/v1" + work + "/{assignment_id}/submit"]["post"]["responses"]["202"] = {
        "description": "答卷已持久保存并加入判分队列", "content": content(ref("Receipt")),
    }
    add("GET", work + "/{assignment_id}/result", "个人答卷与成绩", ref("StudentResult"), **student)
    add("GET", "/student/grades", "历史成绩与完成率", merge(page(ref("History")), metrics=array(ref("Metric"))), parameters=pg, **student)
    review_items = "/student/review-items"
    review_item = obj(("verdicts", "blankMatches", "tests"), id=S, assignmentId=S, assignmentTitle=S, submittedAt=D,
        question=ref("PublicQuestion"), knowledge=array(S), verdicts=verdicts, blankMatches=matches, tests=obj(passed=I, total=I),
        answer=ref("AnswerValue"), scoreUnits=I, solution=ref("AnswerValue"), explanation=nullable(S),
        explanationFormat=ref("ContentFormat"), state=S, reviewCount=I, reviewedAt=nullable(D), due=B)
    add("GET", review_items, "读取已公开的个人错题", page(review_item), parameters=(
        *pg, *((field, S, "query") for field in ("knowledge", "kind", "assignment", "status", "due")),
    ), **student)
    add("PATCH", review_items + "/{answer_id}", "更新个人复习状态",
        obj(message=S, state=S, reviewCount=I), body="ReviewStatus", **student)
    add("GET", "/student/practice/recommendations", "按已判分样本推荐知识点",
        obj(items=array(obj(topic=S, sampleSize=I, missed=I))), **student)
    sets = "/student/practice/sets"
    practice_set = obj(("questions",), id=S, title=S, createdAt=D, questionCount=I, questions=array(ref("PublicQuestion")))
    attempt = obj(("answers",), id=S, setId=S, title=S, state=status, submittedAt=D,
                  scoreUnits=NULL_INT, maxScoreUnits=I, answers=array(graded))
    add("GET", sets, "个人练习集", page(practice_set), parameters=pg, **student)
    add("POST", sets, "生成授权题目的练习集", practice_set, body="PracticeInput", status=201, **student)
    add("GET", sets + "/{set_id}", "读取练习题目快照", practice_set, **student)
    add("POST", sets + "/{set_id}/attempts", "提交练习", attempt, body="PracticeAnswers", status=201, **student)
    for status_code, description in (("200", "幂等重试"), ("202", "已接收，程序判分中")):
        paths["/api/v1" + sets + "/{set_id}/attempts"]["post"]["responses"][status_code] = {
            "description": description, "content": content(attempt),
        }
    add("GET", "/student/practice/attempts", "个人练习记录", page(attempt), parameters=pg, **student)
    add("GET", "/student/practice/attempts/{attempt_id}", "个人练习结果", attempt, **student)

    live = "/teacher/live-quizzes"
    classroom = "/student/live-quizzes"
    quiz_item = obj(id=S, title=S, state={"enum": ["LOBBY", "ACTIVE", "ENDED", "CANCELLED"]},
        revision=I, createdAt=D, startedAt=nullable(D), endedAt=nullable(D))
    live_receipt = obj(revision=I, answer=ref("AnswerValue"), receivedAt=D)
    counts = array(obj(id=S, label=S, count=I))
    explanation = {"explanation": S, "explanationFormat": ref("ContentFormat")}
    live_round = obj(("solution", "distribution", "receipt", "scoreUnits", "projectionMode", *explanation), id=S, number=I,
        state={"enum": ["OPEN", "CLOSED", "REVEALED"]}, question=ref("PublicQuestion"), closesAt=D,
        responseCount=I, solution=ref("AnswerValue"), distribution=nullable(counts),
        receipt=live_receipt, scoreUnits=I, projectionMode={"enum": ["hidden", "answer", "explanation"]}, **explanation)
    live_state = obj(("results",), **quiz_item["properties"], round=nullable(live_round), serverNow=D,
        roundCount=I, unrevealedCount=I, joinedCount=I, audienceCount=I, allowChanges=B, joined=B,
        results=array(obj(tuple(explanation), number=I, question=ref("PublicQuestion"), answer=ref("AnswerValue"),
                          scoreUnits=I, solution=ref("AnswerValue"), **explanation)))
    live_report = obj(members=array(obj(id=S, displayName=S, username=S, joined=B)),
        rounds=array(obj(number=I, question=ref("PublicQuestion"), opened=B, responseCount=I, correctCount=I,
                         correctRate=nullable({"type": "number"}), distribution=counts, missing=array(S))))
    add("GET", live, "教师课堂列表", obj(quizzes=page(quiz_item), classes=array(ref("Option")), versions=array(ref("Option"))),
        parameters=pg, **teacher)
    add("GET", live + "/questions", "可用于课堂的客观题", page(obj(id=S, text=S, kind=S)),
        parameters=(*pg, ("q", S, "query"), ("version", S, "query")), **teacher)
    add("POST", live, "从已授权题目创建课堂", quiz_item, body="LiveQuizInput", status=201, **teacher)
    add("GET", live + "/{quiz_id}", "读取课堂控制台", live_state, **teacher)
    add("GET", live + "/{quiz_id}/projection", "读取匿名投影结果", live_state, **teacher)
    add("GET", live + "/{quiz_id}/report", "读取课后逐题报告与未参与名单", live_report, **teacher)
    add("POST", live + "/{quiz_id}/control", "变更课堂轮次状态", live_state, body="LiveQuizControl", **teacher)
    add("GET", classroom, "学生参加的课堂", page(quiz_item), parameters=pg + state, **student)
    add("POST", classroom + "/{quiz_id}/join", "进入候场或加入已开始的课堂", live_state, **student)
    add("GET", classroom + "/{quiz_id}/state", "读取学生课堂状态", live_state, **student)
    add("PUT", classroom + "/{quiz_id}/rounds/{round_id}/response", "按修订提交课堂作答",
        live_receipt, body="LiveAnswerInput", **student)
    add("GET", "/ai/status", "当前账号的 AI 服务状态", obj(("canEnable",), enabled=B, canEnable=B), **account)
    generation = "/teacher/ai/generations"
    conversation = "/student/ai/conversations"
    ai_job = obj(id=S, state=S, createdAt=D, expiresAt=D, errorCode=nullable(S))
    ai_generation = merge(ai_job, topic=S, draftId=nullable(S))
    ai_conversation = obj(id=S, context=S, contextId=nullable(S), createdAt=D, expiresAt=D)
    learning_preview = obj(
        revision=S, context=obj(("topic", "questionType"), topic=array(S), questionType=S),
        attachments=obj(("question", "answer", "explanation"), question=S, answer=S, explanation=S),
        history=array(obj(question=S, reply=S)),
    )
    ai_message = merge(ai_job, text=nullable(S), mode=nullable(S), step=nullable(S), reply=nullable(obj(text=S, unverifiedExample=B)))
    add("GET", generation, "教师私有生成任务", obj(enabled=B, items=page(ai_generation)), parameters=pg, **teacher)
    add("POST", generation, "排队生成作业候选", ai_generation, body="GenerationInput", status=202, **teacher)
    add("GET", generation + "/{task_id}", "预览生成结果", merge(ai_generation, document=nullable({"type": "object"})), **teacher)
    add("POST", generation + "/{task_id}/cancel", "取消生成", ai_generation, **teacher)
    add("POST", generation + "/{task_id}/accept", "审核选题并创建草稿", obj(draftId=S), body="AcceptInput", **teacher)
    add("PATCH", "/student/ai/settings", "开启或关闭个人 AI 学习助手", obj(allowed=B),
        body="LearningSettings", **student)
    add("GET", conversation, "本人的学习记录", obj(enabled=B, allowed=B, items=page(ai_conversation)),
        parameters=pg, **student)
    add("POST", conversation, "开启指定上下文的学习会话", ai_conversation, body="ConversationInput", status=201, **student)
    add("GET", conversation + "/{conversation_id}", "读取本人学习会话",
        merge(ai_conversation, enabled=B, preview=nullable(learning_preview), messages=page(ai_message)), parameters=pg, **student)
    add("DELETE", conversation + "/{conversation_id}", "清除会话内容", ref("Message"), **student)
    add("POST", conversation + "/{conversation_id}/messages", "请求学习提示", ai_message, body="LearningInput", status=202, **student)
    add("POST", conversation + "/{conversation_id}/practice-drafts", "请求未判分的变式练习", ai_message,
        body="LearningInput", status=202, **student)
    add("POST", conversation + "/{conversation_id}/messages/{task_id}/cancel", "取消学习请求", ai_message, **student)

    # Model administration and teacher reports share the existing AI job and classroom contracts.
    for key in ("apiKey", "proxyPassword"):
        schemas["ModelProfile"]["properties"][key]["writeOnly"] = True
    counters = obj(requests=I, succeeded=I, failed=I, pending=I, cancelled=I, calls=I, moderation=I,
                   inputTokens=I, outputTokens=I, unmetered=I)
    usage = obj(month=S, schoolRequests=I, days=array(merge(counters, day=S)),
                rows=array(merge(counters, profileId=S, model=S, feature=S, currency=S, cost={"type": "number"})))
    profile = obj(**{k: v for k, v in schemas["ModelProfile"]["properties"].items()
                     if k not in {"apiKey", "proxyPassword"}}, hasApiKey=B, hasProxyPassword=B, locked=B)
    school = obj(**{**schemas["School"]["properties"], "profiles": array(profile)}, managed=B)
    add("GET", "/admin/ai", "模型设置和用量统计，不返回密钥或代理密码",
        obj(revision=I, enabled=B, school=school, usage=usage), parameters=(("month", S, "query"),), **admin)
    add("PUT", "/admin/ai", "保存学校 AI 模型、推理强度、路由、额度和价格", ref("Message"), body="AIUpdate", **admin)
    add("POST", "/admin/ai/test", "用合成内容测试推理强度、模型与审核服务", ref("Message"), body="AIProbe", **admin)

    reports = "/teacher/ai/reports"
    report = merge(ai_job, kind=S, count=I)
    comments = array(obj(submissionId=S, name=S, username=S, title=S, previous=S, suggestion=S))
    report_detail = obj(("text", "comments", "scope", "scopeLabel"), **report["properties"],
                        text=S, comments=comments, scope=ref("ReportScope"), scopeLabel=S)
    add("GET", reports, "列出学情分析或批量评语任务", obj(enabled=B, items=page(report)),
        parameters=(*pg, ("kind", {"enum": ["analytics", "comments"]}, "query", True)), **teacher)
    skill = obj(skill=S, answers=I, percent=nullable({"type": "number"}))
    stats = obj(expected=I, submitted=I, graded=I, averagePercent={"type": "number"}, skills=array(skill))
    papers = obj(papers=array(obj(index=I, percent=nullable({"type": "number"}), skills=array(skill))))
    add("POST", reports + "/preview", "预览匿名学情统计或评语依据", obj(
        content={"oneOf": [stats, papers]}, revision=S, labels={"type": "object", "additionalProperties": S}),
        body="ReportPreview", **teacher)
    add("POST", reports, "生成学情分析或批量评语草稿", report, status=202, body="ReportRequest", **teacher)
    add("GET", reports + "/{task_id}", "查看教师本人生成的学情报告或评语建议", report_detail, **teacher)
    add("POST", reports + "/{task_id}/cancel", "取消学情或评语任务", report, **teacher)
    add("POST", reports + "/{task_id}/publish", "发布教师选定的答卷评语", ref("Message"), body="PublishComments", **teacher)
    add("PUT", "/teacher/submissions/{submission_id}/comment", "修改或清除答卷评语，不改分",
        ref("Message"), body="EditComment", **teacher)

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Banira API", "version": "1.0.0",
            "description": "同源 Cookie 会话。写请求需先获取 X-CSRF-Token，传输错误使用统一 Error 信封。"
                           "时间为 ISO 8601 UTC，deadlineLocal 使用账号返回的 schoolTimeZone。",
        },
        "paths": paths,
        "components": {
            "securitySchemes": {
                "session": {"type": "apiKey", "in": "cookie", "name": "__Host-banira_session"},
                "localSession": {"type": "apiKey", "in": "cookie", "name": "banira_session", "description": "仅限 HTTP 开发环境"},
                "csrf": {"type": "apiKey", "in": "header", "name": "X-CSRF-Token"},
            },
            "schemas": schemas,
        },
    }


def operations_specification():
    user = obj(id=S, username=S, role={"enum": ["viewer", "operator", "owner"]})
    session = obj(user=nullable(user), csrfToken=S, fresh=B)
    stage = obj(stage={"enum": ["login", "enroll", "reauth"]}, methods=array({"enum": ["totp", "webauthn"]}))
    credential = obj(id=S, rawId=S, type={"const": "public-key"}, response={"type": "object"})
    auth = "/api/v1/ops/auth"
    paths = {}

    def add(method, path, title, response, body=None, cookie=None):
        security = {} if cookie is None else {cookie: []}
        if method == "post":
            security["opsCsrf"] = []
        operation = {
            "summary": title,
            "security": [security] if security else [],
            "responses": {
                "200": {"description": "成功", "content": content(response)},
                "default": {"description": "错误", "content": content(obj(errorCode=S))},
            },
        }
        if body:
            operation["requestBody"] = {"required": True, "content": content(body)}
        parameters = [
            {"name": part[1:-1], "in": "path", "required": True, "schema": S}
            for part in path.split("/") if part.startswith("{")
        ]
        if parameters:
            operation["parameters"] = parameters
        paths.setdefault(path, {})[method] = operation

    add("get", "/api/v1/ops/health", "管理服务健康检查", obj(status={"const": "ok"}))
    add("get", "/api/v1/python-runner", "Owner 通过独立资源站运行教学 Python", obj(url=S), cookie="opsSession")
    add("get", auth + "/session", "读取当前运维会话与 CSRF 令牌", session)
    add("post", auth + "/login", "校验独立运维密码", stage, obj(username=S, password=S))
    add("post", auth + "/reauth", "发起敏感操作再次认证", stage, obj(password=S), "opsSession")
    add("post", auth + "/totp/enroll", "获取本站 TOTP 注册信息", obj(secret=S, uri=S), cookie="opsPending")
    add("post", auth + "/totp/verify", "校验一次性验证码", session, obj(code=S), "opsPending")
    add("post", auth + "/webauthn/options", "获取 WebAuthn 选项", {"type": "object"}, cookie="opsPending")
    add("post", auth + "/webauthn/verify", "验证 WebAuthn 签名", session, credential, "opsPending")
    add("post", auth + "/logout", "撤销当前独立会话", obj(ok=B), cookie="opsSession")
    state = {"enum": ["current", "stale", "unavailable"]}
    add("get", "/api/v1/ops/status", "查看脱敏宿主状态", obj(
        state=state, sampledAt=nullable(D), source=nullable(S), version=nullable(S), desiredVersion=nullable(S),
        uptimeSeconds=nullable(I), candidate=nullable(obj(
            version=nullable(S), digest=nullable(S), checkedAt=nullable(D), errorCode=nullable(S),
        )),
        services=nullable(array(obj(name=S, state=S, health=nullable(S)))), database=nullable({"type": "object"}),
        jobs=nullable({"type": "object"}), backup=nullable({"type": "object"}),
        transaction=nullable({"type": "object"}), network=nullable({"type": "object"}),
        lifecycle=nullable(obj(state=nullable(S), version=nullable(S), errorCode=nullable(S))),
        logs=nullable(array({"type": "object"})),
    ), cookie="opsSession")
    capacity = obj(freeBytes=I, totalBytes=I)
    add("get", "/api/v1/ops/metrics", "有界宿主资源采样历史", obj(
        state=state, sampledAt=nullable(D), source=nullable(S), samples=array(
            obj(at=D, cpuPercent=nullable({"type": "number"}), memory=nullable(capacity), disk=nullable(capacity)),
        ),
    ), cookie="opsSession")
    add("get", "/api/v1/ops/audit", "最近的独立认证与业务代管审计记录", obj(items=array(
        obj(id=I, at=I, actor=nullable(S), event=S, result=S),
    ), business=array(obj(id=S, at=I, actor=S, teacher=nullable(S), method=S, path=S, reason=S,
                          status=nullable(I), changes=nullable(I)))), cookie="opsSession")
    add("get", "/api/v1/ops/requests", "读取宿主队列记录与动作权限", obj(
        items=array({"type": "object"}), actions=array({"type": "object"}),
    ), cookie="opsSession")
    add("post", "/api/v1/ops/requests", "提交类型化维护申请", obj(requestId=S, state=S),
        obj(requestId=S, action=S, params={"type": "object"}), "opsSession")
    add("post", "/api/v1/ops/requests/{request_id}/cancel", "申请取消本人待执行请求",
        obj(requestId=S, state=S), cookie="opsSession")
    for route in ("/api/v1/ops/requests", "/api/v1/ops/requests/{request_id}/cancel"):
        replies = paths[route]["post"]["responses"]
        replies["202"] = replies["200"].copy()
    return {
        "openapi": "3.1.0",
        "info": {"title": "Banira Operations API", "version": "1.0.0", "description": "独立管理 HTTPS Origin"},
        "paths": paths,
        "components": {"securitySchemes": {
            "opsSession": {"type": "apiKey", "in": "cookie", "name": "__Host-banira_ops"},
            "opsPending": {"type": "apiKey", "in": "cookie", "name": "__Host-banira_ops_pending"},
            "opsCsrf": {"type": "apiKey", "in": "header", "name": "X-CSRF-Token"},
        }},
    }


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "backend"))
    output = ROOT / "specifications" / "openapi.json"
    # Keep operation schemas readable without expanding identical common response objects.
    data = specification()
    output.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    operations = output.with_name("operations-openapi.json")
    operations.write_text(json.dumps(operations_specification(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
