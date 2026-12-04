import json
from io import BytesIO

from conftest import TEST_PASSWORD, account, change, sign_in
from openpyxl import load_workbook
from test_flows import STUDENT, create_class, enroll, local_import, publish

from banira.api.exports import handler
from banira.jobs import claim, finish
from banira.models import db

EXPORTS = "/teacher/exports"


def run_export(app):
    with app.app_context():
        task = claim(("spreadsheet_export",))
        assert task
        result = handler.run(task.payload)
        db.session.remove()
        assert finish(task, handler, result)


def test_export_uses_frozen_roster_and_owned_knowledge_scope(app):
    owner = account(app, "xlsx-export-teacher", "teacher")
    first = account(app, "xlsx-export-first", "student", owner)
    second = account(app, "xlsx-export-second", "student", owner)
    account(app, "xlsx-export-other", "teacher")
    teacher = sign_in(app, "xlsx-export-teacher")
    other = sign_in(app, "xlsx-export-other")
    first_client = sign_in(app, "xlsx-export-first")
    second_client = sign_in(app, "xlsx-export-second")
    first_class, second_class = [create_class(teacher, f"工作簿合成班 {number}") for number in (1, 2)]
    enroll(app, first_class, first)
    enroll(app, second_class, second)
    doc = {"schemaVersion": 2, "renderer": "native", "title": "合成计分", "questions": [{
        "id": "scope-test", "type": "true_false", "content": "=按文本保存", "maxScoreUnits": 200,
        "grading": {"answer": True}, "knowledgePoints": ["逻辑判断"],
    }]}
    imported = local_import(teacher, json.dumps(doc).encode())
    assert imported.status_code == 201, imported.json
    assignment = publish(teacher, imported.json["versionId"], [first_class, second_class])["id"]
    path = f"{STUDENT}/{assignment}/submit"
    for client, answer in ((first_client, True), (second_client, False)):
        submitted = change(client, "POST", path, json={
            "requestId": "export-scope-answer", "baseRevision": 0, "answers": {"scope-test": answer},
        })
        assert submitted.status_code == 201, submitted.json
    password = {"password": TEST_PASSWORD}
    for kind in ("analytics", "grades"):
        body = {"kind": kind, "classId": first_class, "requestId": f"test-export-{kind}"}
        if kind == "grades":
            body["assignmentId"] = assignment
        assert change(other, "POST", EXPORTS, json=body).status_code == 404
        assert change(first_client, "POST", EXPORTS, json=body).status_code == 403
        queued = change(teacher, "POST", EXPORTS, json=body)
        assert queued.status_code == 202, queued.json
        job = queued.json
        result = f"{EXPORTS}/{job['id']}"
        assert change(teacher, "POST", EXPORTS, json=body).json["id"] == job["id"]
        assert change(teacher, "POST", EXPORTS, json={**body, "classId": second_class}).status_code == 409
        assert other.get("/api/v1" + result).status_code == 404
        run_export(app)
        status = teacher.get("/api/v1" + result)
        assert status.json["state"] == "SUCCEEDED", status.json
        assert change(other, "POST", result + "/download", json=password).status_code == 404
        assert change(teacher, "POST", result + "/download", json={"password": "fictional-wrong-password"}).status_code == 403
        downloaded = change(teacher, "POST", result + "/download", json=password)
        assert downloaded.status_code == 200 and downloaded.headers["Cache-Control"] == "no-store", downloaded.json
        book = load_workbook(BytesIO(downloaded.data))
        try:
            if kind == "analytics":
                assert list(book["知识点汇总"].values)[1] == ("逻辑判断", 1, 1, 1, 1, 100, 100)
                assert book["逐题分析"]["C2"].data_type == "s"
                assert book["逐题分析"]["D2"].value == 200
            else:
                assert len(list(book["汇总"].values)) == 2
                assert book["汇总"]["A2"].value == "xlsx-export-first"
                assert book["题目得分"]["D2"].value == 200
        finally:
            book.close()


def test_bank_workbook_preserves_private_version_and_filters(app):
    account(app, "xlsx-bank-teacher", "teacher")
    account(app, "xlsx-bank-stranger", "teacher")
    teacher = sign_in(app, "xlsx-bank-teacher")
    other = sign_in(app, "xlsx-bank-stranger")
    question = {"id": "private-example", "content": "选择合成标签。", "type": "true_false",
                "maxScoreUnits": 100, "grading": {"answer": False}}
    for client, tag in ((teacher, "允许标签"), (other, "他人标签")):
        saved = change(client, "POST", "/teacher/question-bank", json={"question": {
            **question, "knowledgePoints": [tag],
        }})
        assert saved.status_code == 201, saved.json
    queued = change(teacher, "POST", EXPORTS, json={"kind": "bank", "q": "合成标签", "requestId": "xlsx-bank-export"})
    assert queued.status_code == 202, queued.json
    run_export(app)
    result = change(teacher, "POST", f"{EXPORTS}/{queued.json['id']}/download", json={"password": TEST_PASSWORD})
    assert result.status_code == 200, result.json
    book = load_workbook(BytesIO(result.data))
    try:
        metadata = list(book["题库"].values)
        assert len(metadata) == 2 and metadata[1][5] == "允许标签"
        doc = json.loads(book["题目文档"]["D2"].value)
        assert doc["grading"]["answer"] is False and doc["knowledgePoints"] == ["允许标签"]
    finally:
        book.close()
