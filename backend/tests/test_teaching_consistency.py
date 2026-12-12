"""Cross-check the browser fixtures against real workbooks and frozen rosters."""

import json
from datetime import timedelta

import pytest
from conftest import ROOT, account, change, sign_in
from openpyxl import load_workbook
from test_flows import STUDENT, create_class, enroll, local_import, publish

from banira.api.exports import learning_sheets
from banira.common import now
from banira.models import Assignment, db
from banira.spreadsheets import make

EXAMPLES = json.loads((ROOT / "frontend/tests/fixtures/scoring.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("example", EXAMPLES)
def test_workbook_uses_dashboard_precision(example):
    scores = example["scores"]
    data = {
        "assignments": [{"title": "单元练习", "publishedAt": "2026-01-01", "questions": [0]}],
        "questions": [{"maxUnits": example["maximum"], "knowledge": ["计算"], "content": "平方"}],
        "recipients": [[0, i, 0] for i in range(max(1, len(scores)))],
        "submissions": [[0, i, "", "GRADED" if score is not None else "PENDING_JUDGE", score]
                        for i, score in enumerate(scores)],
        "answers": [[i, 0, score] for i, score in enumerate(scores)],
    }
    book = load_workbook(make(learning_sheets(data, False)), data_only=True)
    expected = float(example["display"][:-1]) if example["display"] != "—" else None
    for sheet, cell in [("作业汇总", "G2"), ("知识点汇总", "F2"), ("逐题分析", "F2")]:
        assert book[sheet][cell].value == expected
    assert book["作业汇总"]["E2"].value == sum(x is not None for x in scores)
    book.close()


def test_published_classes_do_not_follow_later_membership(app):
    owner = account(app, "multi-teacher", "teacher")
    pupil = account(app, "multi-pupil", "student", owner)
    teacher, student = sign_in(app, "multi-teacher"), sign_in(app, "multi-pupil")
    first, second = create_class(teacher, "一班"), create_class(teacher, "二班")
    enroll(app, first, pupil)
    document = {"schemaVersion": 2, "renderer": "native", "title": "归属测试", "questions": [
        {"id": "q", "type": "true_false", "content": "判断", "maxScoreUnits": 100,
         "knowledgePoints": ["逻辑"], "grading": {"answer": True}},
    ]}
    version = local_import(teacher, json.dumps(document).encode()).json["versionId"]
    work = publish(teacher, version, [first])
    assert change(student, "POST", f"{STUDENT}/{work['id']}/submit", json={
        "baseRevision": 0, "requestId": "class-membership-1", "answers": {"q": True},
    }).status_code == 201
    assert app.test_cli_runner().invoke(args=["add-class-member", second, "multi-pupil"]).exit_code == 0
    newer = publish(teacher, version, [second])
    assert change(student, "POST", f"{STUDENT}/{newer['id']}/submit", json={
        "baseRevision": 0, "requestId": "class-membership-2", "answers": {"q": False},
    }).status_code == 201
    data = teacher.get("/api/v1/teacher/analytics").json
    by_class = {group["id"]: group for group in data["overview"]["classes"]}
    assert len(data["facts"]["members"]) == 2
    for key, score in ((first, 100), (second, 0)):
        group = by_class[key]
        assert group["average"] == score
        assert group["students"][0]["assigned"] == group["students"][0]["submitted"] == 1


def test_practice_retains_different_choices_and_merges_rekeyed_duplicates(app):
    owner = account(app, "choice-teacher", "teacher")
    pupil = account(app, "choice-pupil", "student", owner)
    teacher, student = sign_in(app, "choice-teacher"), sign_in(app, "choice-pupil")
    classroom = create_class(teacher, "专项练习")
    enroll(app, classroom, pupil)
    questions = [{
        "id": f"q{i}", "type": "single_choice", "maxScoreUnits": 100, "content": "下列哪个是偶数？",
        "knowledgePoints": ["奇偶"], "options": [
            {"id": f"a{i}", "text": str(even)}, {"id": f"b{i}", "text": str(even + 1)},
        ], "grading": {"answer": f"a{i}"},
    } for i, even in enumerate([2, 2, 4, 6, 8, 10])]
    doc = {"schemaVersion": 2, "renderer": "native", "title": "练习集", "questions": questions}
    imported = local_import(teacher, json.dumps(doc).encode())
    assert imported.status_code == 201, imported.json
    assignment = publish(teacher, imported.json["versionId"], [classroom])["id"]
    result = change(student, "POST", f"{STUDENT}/{assignment}/submit", json={
        "baseRevision": 0, "requestId": "choice-practice-01",
        "answers": {q["id"]: q["options"][1]["id"] for q in questions},
    })
    assert result.status_code == 201, result.json
    with app.app_context():
        db.session.get(Assignment, assignment).deadline_at = now() - timedelta(seconds=1)
        db.session.commit()
    for count in (5, 10):
        response = change(student, "POST", "/student/practice/sets", json={"topic": "奇偶", "count": count})
        assert response.status_code == 201, response.json
        assert response.json["questionCount"] == 5
        assert sorted(int(q["options"][0]["text"]) for q in response.json["questions"]) == [2, 4, 6, 8, 10]
        assert b"grading" not in response.data


def test_practice_shape_normalizes_placeholder_ids_without_mutating_content():
    from types import SimpleNamespace

    from banira.api.practice import practice_shape

    def shape(key, label="数字", code="print", sample="4"):
        task = SimpleNamespace(kind="programming", public={
            "content": "补全", "code": code + "({{" + key + "}})", "samples": [{"input": "2", "output": sample}],
            "blanks": [{"id": key, "label": label}],
        })
        value = practice_shape(task)
        assert task.public["blanks"][0]["id"] == key
        return value

    assert shape("x") == shape("new_id")
    assert shape("x", " ") == shape("y", "")
    assert len({shape("x"), shape("x", "变量"), shape("x", code="int"), shape("x", sample="5")}) == 4
