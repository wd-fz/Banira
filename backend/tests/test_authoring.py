import json

import pytest
from conftest import account, change, sign_in
from sqlalchemy import func, select
from test_flows import local_import, sample_zip

from banira.common import ApiError
from banira.hwf import safe_path
from banira.models import AnswerKey, Question, QuestionOrigin, Version, db

DRAFTS = "/teacher/homework-drafts"
BANK = "/teacher/question-bank"
ASSEMBLIES = "/teacher/assemblies"


def test_homework_paths_reject_reserved_windows_devices():
    for path in ("NUL", "public/con.txt", "LPT1/file.png", "assets/COM9.svg"):
        with pytest.raises(ApiError):
            safe_path(path)
    assert safe_path("素材/console.png") == "素材/console.png"


def question(key, title, tags=()):
    return {
        "id": key, "type": "true_false", "content": title, "maxScoreUnits": 100,
        "grading": {"answer": True}, **({"knowledgePoints": list(tags)} if tags else {}),
    }


def document(questions=()):
    return {"schemaVersion": 2, "renderer": "native", "title": "合成试卷", "questions": list(questions)}


def test_drafts_authorization_revision_commit_and_export(app):
    account(app, "author", "teacher")
    account(app, "other-author", "teacher")
    account(app, "unrelated-pupil", "student")
    teacher = sign_in(app, "author")
    other = sign_in(app, "other-author")
    student = sign_in(app, "unrelated-pupil")
    created = change(teacher, "POST", DRAFTS, json={})
    assert created.status_code == 201, created.json
    draft = created.json
    path = f"{DRAFTS}/{draft['id']}"
    assert student.get(f"/api/v1{path}").status_code == 403
    assert other.get(f"/api/v1{path}").status_code == 404
    assert other.get(f"/api/v1{path}/export").status_code == 404
    invalid = change(teacher, "POST", f"{path}/commit", json={"baseRevision": 0, "requestId": "author-invalid"})
    assert invalid.status_code == 422
    body = {"baseRevision": 0, "document": document([question("logic", "选择真")])}
    assert change(teacher, "PUT", path, json=body).json["revision"] == 1
    conflict = change(teacher, "PUT", path, json={**body, "document": document()})
    assert conflict.status_code == 409
    assert conflict.json["error"]["details"]["current"]["document"] == body["document"]
    check = change(teacher, "POST", f"{path}/validate", json={**body, "baseRevision": 1})
    assert check.json["totalScoreUnits"] == 100
    exported = teacher.get(f"/api/v1{path}/export")
    assert exported.json == body["document"]
    assert exported.headers["Cache-Control"] == "no-store"

    commit = {"baseRevision": 1, "requestId": "author-commit-retry"}
    first = change(teacher, "POST", f"{path}/commit", json=commit)
    repeat = change(teacher, "POST", f"{path}/commit", json=commit)
    assert first.status_code == 201 and repeat.status_code == 200
    assert first.json["versionId"] == repeat.json["versionId"]
    assert change(teacher, "POST", f"{path}/commit", json={**commit, "requestId": "author-new-commit"}).status_code == 409
    version_id = first.json["versionId"]
    copied = change(teacher, "POST", f"{DRAFTS}/from-version/{version_id}")
    assert copied.status_code == 201 and copied.json["baseVersionId"] == version_id
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Version)) == 1
        assert db.session.scalar(select(Question).where(Question.version_id == version_id)).key == "logic"
    result = local_import(teacher, sample_zip(), name="interactive.zip")
    assert result.status_code == 201, result.json
    zip_id = result.json["versionId"]
    archive = teacher.get(f"/api/v1/teacher/versions/{zip_id}/export")
    assert archive.status_code == 200 and archive.mimetype == "application/zip"
    assert local_import(teacher, archive.data, name="roundtrip.zip").status_code == 201
    assert json.loads(teacher.get(f"/api/v1/teacher/versions/{version_id}/export").data) == body["document"] | {"description": ""}


def test_private_bank_revision_matching_and_frozen_origins(app):
    account(app, "bank-author", "teacher")
    account(app, "other-bank-author", "teacher")
    teacher = sign_in(app, "bank-author")
    other = sign_in(app, "other-bank-author")
    both = change(teacher, "POST", BANK, json={"question": question("a", "选项 A", ["计算", "逻辑"])}).json
    math = change(teacher, "POST", BANK, json={"question": question("b", "选项 B", ["计算"])}).json
    assert both["revision"] == math["revision"] == 1
    assert other.get(f"/api/v1{BANK}/{both['id']}").status_code == 404
    assert other.get(f"/api/v1{BANK}").json["total"] == 0
    assert teacher.get(f"/api/v1{BANK}", query_string={"q": "选项", "knowledge": "逻辑"}).json["total"] == 1
    rules = {
        "title": "组卷练习", "seed": "fixture-repeatable",
        "groups": [{"knowledge": ["计算"], "count": 1}, {"knowledge": ["逻辑"], "count": 1}],
    }
    first = change(teacher, "POST", ASSEMBLIES + "/preview", json=rules)
    second = change(teacher, "POST", ASSEMBLIES + "/preview", json=rules)
    assert first.status_code == 200, first.json
    assert first.json == second.json
    assert [group[0]["revisionId"] for group in first.json["groups"]] == [math["revisionId"], both["revisionId"]]
    insufficient = change(teacher, "POST", ASSEMBLIES, json={**rules, "groups": [*rules["groups"], {"count": 1}]})
    assert insufficient.status_code == 422
    assert sum(insufficient.json["error"]["details"]["deficits"]) == 1
    assembled = change(teacher, "POST", ASSEMBLIES, json=rules)
    assert assembled.status_code == 201, assembled.json
    assert other.get(f"/api/v1{ASSEMBLIES}/{assembled.json['id']}").status_code == 404
    draft = assembled.json["draft"]
    new = change(teacher, "PATCH", f"{BANK}/{both['id']}", json={
        "revision": 1, "question": question("a", "已经修改", ["其他"]), "difficulty": 2,
    })
    assert new.status_code == 200, new.json
    assert new.json["revision"] == 2
    assert change(teacher, "DELETE", f"{BANK}/{math['id']}").status_code == 200
    committed = change(teacher, "POST", f"{DRAFTS}/{draft['id']}/commit", json={
        "baseRevision": draft["revision"], "requestId": "assembled-test-commit",
    })
    assert committed.status_code == 201, committed.json
    with app.app_context():
        rows = db.session.execute(
            select(Question.public, QuestionOrigin.bank_revision_id)
            .join(QuestionOrigin, Question.id == QuestionOrigin.question_id)
            .where(Question.version_id == committed.json["versionId"]).order_by(Question.position)
        ).all()
        assert [(row[0]["content"], row[1]) for row in rows] == [
            ("选项 B", math["revisionId"]), ("选项 A", both["revisionId"]),
        ]

    # A derived question keeps its source while storing the draft's own wording and grading.
    modified = change(teacher, "POST", ASSEMBLIES, json={**rules, "groups": [rules["groups"][1] | {"knowledge": ["其他"]}]})
    assert modified.status_code == 201, modified.json
    edited = modified.json["draft"]
    path = f"{DRAFTS}/{edited['id']}"
    changed_question = edited["document"]["questions"][0]
    assert changed_question["grading"]["answer"] is True
    changed_question.update(content="派生题目", grading={"answer": False})
    saved = change(teacher, "PUT", path, json={"baseRevision": 0, "document": edited["document"]})
    assert saved.status_code == 200, saved.json
    published = change(teacher, "POST", f"{path}/commit", json={
        "baseRevision": saved.json["revision"], "requestId": "derived-question-commit",
    })
    assert published.status_code == 201, published.json
    with app.app_context():
        stored = db.session.scalar(select(Question).where(Question.version_id == published.json["versionId"]))
        assert stored.public["content"] == "派生题目"
        assert db.session.get(AnswerKey, stored.id).rule == {"answer": False}
        assert db.session.get(QuestionOrigin, stored.id).bank_revision_id == new.json["revisionId"]


def test_draft_suggestions_stay_private_and_validation_identifies_fields(app):
    account(app, "label-author", "teacher")
    account(app, "label-neighbor", "teacher")
    teacher = sign_in(app, "label-author")
    other = sign_in(app, "label-neighbor")
    for client, tag in [(teacher, "本人"), (other, "其他")]:
        change(client, "POST", BANK, json={"question": question("b", "真", [tag + "题库"])})
        draft = change(client, "POST", DRAFTS, json={
            "document": document([question("v", "真", [tag + "版本"])]),
        }).json
        assert change(client, "POST", f"{DRAFTS}/{draft['id']}/commit", json={
            "baseRevision": 0, "requestId": "label-commit",
        }).status_code == 201
        unsaved = document([
            question("d", "", [tag + "草稿", tag + "题库", "  ", 123]),
            {**question("e", "真"), "knowledgePoints": "并非列表"},
        ])
        change(client, "POST", DRAFTS, json={"document": unsaved})
    new_id = change(teacher, "POST", DRAFTS, json={}).json["id"]
    path = f"{DRAFTS}/{new_id}"
    result = teacher.get("/api/v1" + path).json
    assert result["knowledgeSuggestions"][0] == "本人题库"
    assert set(result["knowledgeSuggestions"]) == {"本人题库", "本人版本", "本人草稿"}

    def validate(item):
        response = change(teacher, "POST", path + "/validate", json={
            "baseRevision": 0, "document": document([item]),
        })
        assert response.status_code == 422
        return [error["path"] for error in response.json["error"]["details"]["issues"]]

    assert validate(question("empty", "")) == ["questions[0].content"]
    blank = {
        **question("a", "填空"), "type": "fill_blank", "blanks": [{"id": "word"}],
        "grading": {"blanks": {"word": {"accepted": ["对", ""], "scoreUnits": 100}}},
    }
    assert validate(blank) == ["questions[0].grading.blanks.word.accepted[1]"]
    blank["grading"]["blanks"]["word"] = {"accepted": ["对"], "scoreUnits": 0}
    assert validate(blank) == ["questions[0].grading.blanks.word.scoreUnits"]
