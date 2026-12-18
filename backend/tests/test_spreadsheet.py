from io import BytesIO

from conftest import account, change, sign_in
from openpyxl import Workbook, load_workbook
from test_flows import create_class

from banira.spreadsheets import HEADERS, make

PATH = "/teacher/imports"


def preview(client, contents, kind, class_id=""):
    return change(client, "POST", PATH + "/preview", data={
        "file": (BytesIO(contents), "fixture.xlsx"), "kind": kind, "classId": class_id,
    })


def test_excel_roster_preview_commit_and_safe_export(app):
    account(app, "excel-owner", "teacher")
    account(app, "excel-other", "teacher")
    teacher, stranger = sign_in(app, "excel-owner"), sign_in(app, "excel-other")
    class_id = create_class(teacher, "测试工作表班")
    data = make({"students": (HEADERS["students"], [("0013", "合成甲"), ("0029", "=合成乙")])}).getvalue()
    shown = preview(teacher, data, "students", class_id)
    assert shown.status_code == 201, shown.json
    record = shown.json
    assert record["validCount"] == 2 and record["errorCount"] == 0
    roster = f"/api/v1/teacher/classes/{class_id}/students"
    assert teacher.get(roster).json["total"] == 0
    path = f"{PATH}/{record['id']}/commit"
    assert change(stranger, "POST", path, json={}).status_code == 404
    first = change(teacher, "POST", path, json={})
    assert first.status_code == 201, first.json
    assert [entry["username"] for entry in first.json["credentials"]] == ["0013", "0029"]
    assert all(entry["temporaryPassword"] == "123456" for entry in first.json["credentials"])
    assert sign_in(app, "0013", "123456").get("/api/v1/student/assignments").status_code == 200
    assert "credentials" not in change(teacher, "POST", path, json={}).json
    assert teacher.get(roster).json["total"] == 2
    exported = teacher.get(roster + ".xlsx")
    assert exported.status_code == 200
    assert exported.headers["Cache-Control"] == "no-store"
    book = load_workbook(BytesIO(exported.data))
    assert book.active["B3"].data_type == "s" and book.active["B3"].value == "=合成乙"
    assert book.active["A2"].value == "0013"
    book.close()


def test_excel_rejects_formulas_and_previews_native_questions(app):
    account(app, "excel-author", "teacher")
    teacher = sign_in(app, "excel-author")
    class_id = create_class(teacher, "公式过滤班")
    book = Workbook()
    book.active.title = "students"
    book.active.append(list(HEADERS["students"]))
    book.active.append(["0013", "=1+1"])
    formula = BytesIO()
    book.save(formula)
    invalid = preview(teacher, formula.getvalue(), "students", class_id)
    assert invalid.status_code == 422
    assert invalid.json["error"]["details"]["issues"][0]["path"] == "students[2]"
    row = ("sample", "true_false", "测试题", 100, True, None, None, None, "知识点", 2, "章节", None)
    draft = preview(teacher, make({"questions": (HEADERS["questions"], [row])}).getvalue(), "homework")
    assert draft.status_code == 201, draft.json
    created = change(teacher, "POST", f"{PATH}/{draft.json['id']}/commit", json={})
    assert created.status_code == 200, created.json
    work = teacher.get(f"/api/v1/teacher/homework-drafts/{created.json['draftId']}").json["document"]["questions"][0]
    assert work["grading"] == {"answer": True} and work["maxScoreUnits"] == 100
