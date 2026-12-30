import io
import json
from datetime import timedelta
from zipfile import ZipFile

from conftest import ROOT, TEST_PASSWORD, account, change, sign_in
from sqlalchemy import func, inspect, select, text

from banira.common import now
from banira.models import Assignment, ClassMember, Grade, GradingLog, Submission, User, db
from banira.resources import create_resource_app

NATIVE = (ROOT / "examples" / "native-hwf.json").read_bytes()
TEACHER = "/teacher"
STUDENT = "/student/assignments"


def create_class(client, name):
    response = change(client, "POST", f"{TEACHER}/classes", json={"name": name, "grade": "高一"})
    assert response.status_code == 201, response.json
    return response.json["id"]


def enroll(app, class_id, student_id):
    with app.app_context():
        db.session.add(ClassMember(class_id=class_id, student_id=student_id))
        db.session.commit()


def local_import(client, body=NATIVE, name="homework.json", template=None, extra=None):
    path = f"{TEACHER}/homeworks/{template}/versions/import" if template else f"{TEACHER}/homeworks/import"
    data = {"file": (io.BytesIO(body), name)}
    if extra:
        data["questionsFile"] = (io.BytesIO(extra), "questions.json")
    return change(client, "POST", path, data=data)


def publish(client, version, classes, **options):
    due = (now() + timedelta(hours=8, days=2)).isoformat(timespec="minutes")
    body = {"versionId": version, "classIds": classes, "deadlineLocal": due, **options}
    preview = change(client, "POST", f"{TEACHER}/assignments/preview", json=body)
    assert preview.status_code == 200, preview.json
    response = change(
        client,
        "POST",
        f"{TEACHER}/assignments",
        json={**body, "expectedAudienceCount": preview.json["audienceCount"]},
    )
    assert response.status_code == 201, response.json
    return response.json


def sample_zip(extra=None):
    contents = io.BytesIO()
    root = ROOT / "examples" / "html"
    with ZipFile(contents, "w") as archive:
        for item in root.rglob("*"):
            if item.is_file():
                archive.write(item, item.relative_to(root).as_posix())
        if extra:
            archive.writestr(extra, "test fixture")
    return contents.getvalue()


def test_auth_roster_and_permissions(app):
    teacher_id = account(app, "class-teacher", "teacher")
    account(app, "other-teacher", "teacher")
    teacher = sign_in(app, "class-teacher")
    stranger = sign_in(app, "other-teacher")
    assert (
        teacher.post(f"/api/v1{TEACHER}/classes", json={"name": "missing CSRF"}).json["error"]["code"]
        == "CSRF_FAILED"
    )
    class_id = create_class(teacher, "高一一班")
    assert stranger.get(f"/api/v1{TEACHER}/classes/{class_id}").status_code == 404
    failed = change(
        teacher,
        "POST",
        f"{TEACHER}/classes/{class_id}/students/batch",
        data={"file": (io.BytesIO(b"username,displayName\nfixture-a,A\nFIXTURE-A,B"), "students.csv")},
    )
    assert failed.status_code == 422
    assert teacher.get(f"/api/v1{TEACHER}/classes/{class_id}").json["classInfo"]["memberCount"] == 0
    added = change(
        teacher,
        "POST",
        f"{TEACHER}/classes/{class_id}/students/batch",
        data={
            "file": (
                io.BytesIO("username,displayName\nfixture-a,测试甲\nfixture-b,测试乙".encode()),
                "students.csv",
            )
        },
    )
    assert added.status_code == 201
    assert [entry["temporaryPassword"] for entry in added.json["credentials"]] == ["123456", "123456"]
    password = "123456"
    student = sign_in(app, "fixture-a", password)
    old_session = sign_in(app, "fixture-a", password)
    assert student.get(f"/api/v1{STUDENT}").status_code == 200
    assert not student.get("/api/v1/auth/me").json["mustChangePassword"]
    response = change(
        student, "POST", "/me/password", json={"currentPassword": password, "newPassword": TEST_PASSWORD}
    )
    assert response.status_code == 200
    assert old_session.get("/api/v1/auth/me").json == {"viewer": None}
    assert student.get(f"/api/v1{TEACHER}/classes").status_code == 403
    student_id = response.json["id"]
    assert change(stranger, "POST", f"{TEACHER}/students/{student_id}/reset-password").status_code == 404
    assert change(teacher, "POST", f"{TEACHER}/students/{student_id}/reset-password").status_code == 200
    assert student.get(f"/api/v1{STUDENT}").status_code == 401
    assert sign_in(app, "fixture-a", "123456").get(f"/api/v1{STUDENT}").status_code == 200
    assert change(teacher, "POST", f"{TEACHER}/students/{student_id}/deactivate").status_code == 200
    with app.app_context():
        target = db.session.get(User, student_id)
        assert not target.active and target.created_by == teacher_id
    assert change(teacher, "POST", "/auth/logout").status_code == 200
    assert teacher.get(f"/api/v1{TEACHER}/classes").status_code == 401


def test_native_version_drafts_grades_and_analytics(app):
    teacher_id = account(app, "teacher-mvp", "teacher")
    student_id = account(app, "=check-csv", "student", teacher_id)
    late = account(app, "late-student", "student", teacher_id)
    account(app, "teacher-other", "teacher")
    teacher = sign_in(app, "teacher-mvp")
    student = sign_in(app, "=check-csv")
    other = sign_in(app, "teacher-other")
    one, two = create_class(teacher, "一班"), create_class(teacher, "二班")
    enroll(app, one, student_id)
    enroll(app, two, student_id)
    template = local_import(teacher)
    assert template.status_code == 201, template.json
    listed = teacher.get(f"/api/v1{TEACHER}/homeworks/{template.json['templateId']}/versions").json
    assert set(listed["versions"][0]["explanations"]) == {q["id"] for q in json.loads(NATIVE)["questions"]}
    released = publish(teacher, template.json["versionId"], [one, two])
    assert released["audienceCount"] == 1
    assert teacher.get("/api/v1/teacher/dashboard").json["counts"] == {
        "classes": 2,
        "students": 1,
        "publications": 1,
        "review": 0,
    }
    work = f"{STUDENT}/{released['id']}"
    for term, total in [("pYtHoN", 1), ("基础", 1), ("%", 0), ("_", 0)]:
        result = student.get(f"/api/v1{STUDENT}", query_string={"q": term}).json
        assert result["assignments"]["total"] == total
        assert result["counts"]["todo"] == 1
    enroll(app, one, late)
    assert sign_in(app, "late-student").get(f"/api/v1{work}").status_code == 404
    new = json.loads(NATIVE)
    new["title"] = "新版本"
    assert (
        local_import(teacher, json.dumps(new).encode(), template=template.json["templateId"]).status_code
        == 201
    )
    item = student.get(f"/api/v1{work}").json
    assert item["assignment"]["title"] == "Python 基础练习"
    assert all("grading" not in question and "answer" not in question for question in item["questions"])
    assert (
        other.get(f"/api/v1{TEACHER}/homeworks/{template.json['templateId']}/versions").status_code == 404
    )
    assert student.get(f"/api/v1{STUDENT}").json["counts"]["todo"] == 1

    answers = {
        "output": "a",
        "types": ["b", "a"],
        "strings": False,
        "length": {"length": " len ", "text": "str"},
        "sum": {"start": "1", "step": " i "},
        # ">" misses the blank and fails the test where the score is exactly 60.
        "pass": {"compare": ">", "other": "'不及格'"},
    }
    invalid = change(student, "PUT", work + "/draft", json={"baseRevision": 0, "answers": {"strings": 0}})
    assert invalid.status_code == 422
    saved = change(student, "PUT", work + "/draft", json={"baseRevision": 0, "answers": answers})
    assert saved.status_code == 200
    revision = saved.json["revision"]
    conflict = change(student, "PUT", work + "/draft", json={"baseRevision": 0, "answers": {"output": "b"}})
    assert conflict.status_code == 409 and conflict.json["error"]["details"]["answers"]["strings"] is False
    assert student.get(f"/api/v1{STUDENT}").json["assignments"]["items"][0]["answeredCount"] == 6
    body = {"baseRevision": revision, "answers": answers, "requestId": "pytest-idempotent-0001"}
    response = change(student, "POST", work + "/submit", json=body)
    assert response.status_code == 201, response.json
    receipt = response.json
    # Choices 4000; sum: both blanks and both tests 2000; pass: one blank 500, two of three tests 2000.
    assert receipt["status"] == "GRADED"
    assert receipt["objectiveScoreUnits"] == 8667 and receipt["totalScoreUnits"] == 8667
    assert change(student, "POST", work + "/submit", json=body).json == receipt
    assert (
        change(
            student, "POST", work + "/submit", json={**body, "requestId": "pytest-idempotent-0002"}
        ).json["error"]["code"]
        == "ALREADY_SUBMITTED"
    )
    assert (
        change(
            student, "PUT", work + "/draft", json={"baseRevision": revision, "answers": answers}
        ).status_code
        == 409
    )
    assert student.get(f"/api/v1{work}/draft").json["answers"] == {}
    review = f"{TEACHER}/submissions/{receipt['id']}"
    assert other.get(f"/api/v1{review}").status_code == 404
    assert (
        teacher.get(f"/api/v1{TEACHER}/assignments/{released['id']}/submissions").json["rows"]["total"] == 1
    )
    marked = teacher.get(f"/api/v1{review}").json["answers"]
    assert [item["editable"] for item in marked] == [False] * 4 + [True, True]
    program = marked[5]
    assert program["scoreUnits"] == 2667
    assert program["detail"]["blanks"] == {"compare": False, "other": True}
    assert [test["passed"] for test in program["detail"]["tests"]] == [True, True, False]
    assert program["tests"][2] == {"input": "60\n", "output": "及格\n", "scoreUnits": 1000}
    scores = {
        "revision": 0,
        "grades": [{"questionId": "pass", "scoreUnits": 3000, "feedback": "注意 60 分也算及格"}],
    }
    assert not program["manuallyGraded"]
    for bad in (None, 4001):
        invalid = {**scores, "grades": [{"questionId": "pass", "scoreUnits": bad}]}
        assert change(teacher, "PUT", review + "/grades", json=invalid).status_code == 422
    assert change(other, "PUT", review + "/grades", json=scores).status_code == 404
    assert change(teacher, "PUT", review + "/grades", json=scores).json["status"] == "GRADED"
    assert change(teacher, "PUT", review + "/grades", json=scores).status_code == 409
    adjusted = teacher.get(f"/api/v1{review}").json["answers"]
    assert adjusted[5]["manuallyGraded"] and adjusted[5]["detail"]["autoScoreUnits"] == 2667
    assert adjusted[5]["detail"]["tests"] == program["detail"]["tests"]
    assert not adjusted[4]["manuallyGraded"]
    # Locked answers are available immediately even before the deadline.
    early = student.get(f"/api/v1{work}/result").json["answers"]
    assert early[0]["solution"] == "a" and early[0]["explanation"].startswith("print()")
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(GradingLog)) == 1
        assert db.session.scalar(select(func.count()).select_from(Submission)) == 1
        db.session.get(Assignment, released["id"]).deadline_at = now() - timedelta(minutes=1)
        db.session.commit()
    outcome = student.get(f"/api/v1{work}/result").json
    assert outcome["totalScoreUnits"] == outcome["objectiveScoreUnits"] == 9000
    assert outcome["answers"][5]["feedback"] == "注意 60 分也算及格"
    # After the deadline: each question's score, standard answer and the teacher's explanation.
    assert outcome["answers"][0]["scoreUnits"] == 1000 and outcome["answers"][0]["solution"] == "a"
    assert outcome["answers"][0]["explanation"].startswith("print()")
    assert [item.get("solution") for item in outcome["answers"][1:4]] == [
        ["a", "b"],
        False,
        {"length": "len", "text": "str"},
    ]
    assert outcome["answers"][5]["solution"] == {"compare": ">=", "other": '"不及格"'}
    assert "range(1, n + 1)" in outcome["answers"][4]["explanation"]
    # Students see how many tests passed, never the hidden tests themselves.
    assert outcome["answers"][5]["tests"] == {"passed": 2, "total": 3}
    assert "code" in outcome["answers"][5]["question"] and "grading" not in outcome["answers"][5]["question"]
    result = student.get("/api/v1/student/grades").json
    # Programs count as objective now: five of the six questions are fully right.
    assert result["metrics"][1]["value"] == "83.3%"
    # The overview lists every class with its students and every assignment, without choosing first.
    board = teacher.get("/api/v1/teacher/analytics").json["overview"]
    assert [group["name"] for group in board["classes"]] == ["一班", "二班"]
    first = board["classes"][0]["students"]
    assert {entry["name"]: entry["submitted"] for entry in first} == {"=check-csv": 1, "late-student": 0}
    assert next(entry for entry in first if entry["id"] == student_id)["average"] == 90
    assert board["assignments"][0] | {"deadlineAt": None} == {
        "id": released["id"],
        "title": "Python 基础练习",
        "deadlineAt": None,
        "audience": 1,
        "submitted": 1,
        "average": 90,
        "pending": 0,
    }
    assert other.get("/api/v1/teacher/analytics").json["overview"] == {"classes": [], "assignments": []}
    stats = teacher.get(f"/api/v1/teacher/analytics/assignments/{released['id']}?class={two}").json
    assert stats["metrics"][0]["description"] == "1 / 1 人"
    assert stats["chart"]["points"][0]["value"] == 0
    assert (
        teacher.get(f"/api/v1/teacher/analytics/students/{student_id}?class={one}").json["metrics"][0][
            "value"
        ]
        == "100%"
    )
    assert "'=check-csv" in teacher.get(stats["exportUrl"]).text

    # Knowledge points: from the file, shown while assigning, editable, and in the analytics dataset.
    listed = teacher.get(f"/api/v1{TEACHER}/homeworks/{template.json['templateId']}/versions").json["versions"]
    original = next(item for item in listed if item["id"] == template.json["versionId"])
    assert original["knowledge"]["sum"] == ["循环", "输入输出"]
    assigning = teacher.get(f"/api/v1{TEACHER}/assignments").json
    assert assigning["versionQuestions"][template.json["versionId"]][0]["knowledge"] == ["输入输出", "内置函数"]
    assert assigning["knowledgeSuggestions"][0] == "输入输出"
    tagging = f"{TEACHER}/versions/{template.json['versionId']}/knowledge"
    tagged = change(teacher, "PUT", tagging, json={"questions": {"output": [" 输出 ", "输出", "", "print"]}})
    assert tagged.status_code == 200 and tagged.json["knowledge"]["output"] == ["输出", "print"]
    assert change(teacher, "PUT", tagging, json={"questions": {"nope": ["x"]}}).status_code == 422
    assert change(teacher, "PUT", tagging, json={"questions": {"output": ["x" * 41]}}).status_code == 422
    assert change(other, "PUT", tagging, json={"questions": {"output": []}}).status_code == 404
    data = teacher.get("/api/v1/teacher/analytics").json["facts"]
    assert [item["title"] for item in data["assignments"]] == ["Python 基础练习"]
    assert [data["questions"][index]["knowledge"] for index in data["assignments"][0]["questions"]][0] == ["输出", "print"]
    assert data["submissions"] == [[0, data["students"].index(next(s for s in data["students"] if s["id"] == student_id)),
                                    data["submissions"][0][2], "GRADED", 9000]]
    assert sorted(units for _, _, units in data["answers"]) == sorted([1000, 1000, 1000, 1000, 2000, 3000])
    assert {tuple(row[1:]) for row in data["recipients"]} == {(0, 0), (0, 1)} or len(data["recipients"]) == 2
    assert other.get("/api/v1/teacher/analytics").json["facts"]["answers"] == []


def test_import_isolation_backup_and_restore(app, tmp_path):
    teacher_id = account(app, "teacher-resources", "teacher")
    student_id = account(app, "student-resources", "student", teacher_id)
    teacher = sign_in(app, "teacher-resources")
    student = sign_in(app, "student-resources")
    classroom = create_class(teacher, "技术一班")
    enroll(app, classroom, student_id)

    bad = json.loads(NATIVE)
    bad["questions"][3]["grading"]["blanks"]["length"]["scoreUnits"] = 200
    assert local_import(teacher, json.dumps(bad).encode()).status_code == 422
    assert local_import(teacher, sample_zip("public/../invalid.css"), "invalid.zip").status_code == 422
    assert teacher.get("/api/v1/teacher/homeworks").json["templates"]["total"] == 0
    html = local_import(teacher, sample_zip(), "interactive.zip")
    assert html.status_code == 201, html.json
    extra = {"questions": json.loads(NATIVE)["questions"], "title": "单页作业"}
    assert (
        local_import(
            teacher, b"<!doctype html><title>Test</title>", "test.html", extra=json.dumps(extra).encode()
        ).status_code
        == 201
    )
    release = publish(teacher, html.json["versionId"], [classroom])["id"]
    work = f"{STUDENT}/{release}"
    detail = student.get(f"/api/v1{work}").json
    resource = create_resource_app(app.config).test_client()
    url = detail["html"]["url"]
    public = resource.get(url)
    assert public.status_code == 200
    assert "sandbox allow-scripts" in public.headers["Content-Security-Policy"]
    assert public.headers["Cache-Control"] == "no-store" and "Set-Cookie" not in public.headers
    assert resource.get(url.rsplit("/", 1)[0] + "/questions.json").status_code == 404
    assert resource.get("http://127.0.0.1:5001/api/v1/auth/me").status_code == 404
    assert all("grading" not in item for item in detail["questions"])
    receipt = change(
        student,
        "POST",
        work + "/submit",
        json={
            "baseRevision": 0,
            "answers": {"branch": "no", "value": {"result": "False"}},
            "requestId": "pytest-resource-0001",
        },
    ).json
    assert receipt["objectiveScoreUnits"] == 10000 and receipt["status"] == "GRADED"
    archive = tmp_path / "snapshot.zip"
    backup = app.test_cli_runner().invoke(args=["backup", str(archive)])
    assert backup.exit_code == 0, repr(backup.exception) + backup.output
    with app.app_context():
        submission = db.session.get(Submission, receipt["id"])
        submission.objective_units = 333
        db.session.commit()
    restore = app.test_cli_runner().invoke(args=["restore", str(archive), "--yes"])
    assert restore.exit_code == 0, repr(restore.exception) + restore.output
    assert app.test_cli_runner().invoke(args=["check-data"]).exit_code == 0
    assert student.get(f"/api/v1{work}/result").json["objectiveScoreUnits"] == 10000
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Grade)) == 2


def test_ui_engine_preference_defaults_and_survives_old_clients(app):
    account(app, "engine-teacher", "teacher")
    teacher = sign_in(app, "engine-teacher")
    assert teacher.get("/api/v1/auth/me").json["appearance"]["uiEngine"] == "md3e"
    assert teacher.get("/api/v1/me/preferences").json["uiEngine"] == "md3e"

    options = {
        "colorStyle": "vibrant", "colorSpec": "2021", "contrast": 65, "pureBlack": True,
        "miuixMonet": True, "fontScale": 115,
    }
    chosen = {"uiEngine": "miuix", "colorMode": "dark", "accent": "#ba2677", "animations": True, **options}
    saved = change(teacher, "PUT", "/me/preferences", json={**chosen, "material": "liquid"})
    assert saved.status_code == 200, saved.json
    assert saved.json == chosen
    assert teacher.get("/api/v1/auth/me").json["appearance"] == chosen

    # A client that predates engines leaves the stored engine as it was.
    legacy = change(teacher, "PUT", "/me/preferences", json={"colorMode": "light", "accent": "teal", "animations": False})
    assert legacy.json == {
        "uiEngine": "miuix", "colorMode": "light", "accent": "teal", "animations": False, **options,
    }
    assert teacher.get("/api/v1/auth/me").json["appearance"]["uiEngine"] == "miuix"

    for invalid in (
        {"uiEngine": "konsta"}, {"uiEngine": "cupertino"}, {"accent": "red"}, {"accent": "#ab3"},
        {"accent": "#013af3;display:none"}, {"accent": "#000000\n"}, {"colorStyle": "other"},
        {"colorSpec": "2026"}, {"contrast": -1}, {"contrast": 101}, {"contrast": True},
        {"fontScale": 80}, {"fontScale": 107}, {"fontScale": 130}, {"miuixMonet": 1}, {"pureBlack": "false"},
    ):
        assert change(teacher, "PUT", "/me/preferences", json={**chosen, **invalid}).status_code == 422, invalid
    assert change(teacher, "PUT", "/me/preferences", json={**chosen, "unexpected": True}).status_code == 422
    assert teacher.get("/api/v1/me/preferences").json == legacy.json

    html = change(teacher, "PUT", "/me/preferences", json={**chosen, "uiEngine": "html"})
    assert html.status_code == 200, html.json
    assert teacher.get("/api/v1/auth/me").json["appearance"]["uiEngine"] == "html"


def test_remove_retired_material_from_existing_preferences(app):
    runner = app.test_cli_runner()
    previous = runner.invoke(args=["db", "downgrade", "f6b52cc025b0"])
    assert previous.exit_code == 0, previous.output
    teacher_id = account(app, "prior-theme-teacher", "teacher")
    with app.app_context():
        db.session.execute(text("""
            INSERT INTO user_preferences (user_id, ui_engine, ui_material, color_mode, accent, animations)
            VALUES (:user, 'konsta', 'liquid', 'dark', 'teal', FALSE)
        """), {"user": teacher_id})
        db.session.commit()

    upgrade = runner.invoke(args=["db", "upgrade"])
    assert upgrade.exit_code == 0, upgrade.output
    with app.app_context():
        assert "ui_material" not in {column["name"] for column in inspect(db.engine).get_columns("user_preferences")}
    teacher = sign_in(app, "prior-theme-teacher")
    assert teacher.get("/api/v1/me/preferences").json == {
        "uiEngine": "md3e", "colorMode": "dark", "accent": "teal", "animations": False,
        "colorStyle": "tonalSpot", "colorSpec": "2025", "contrast": 0, "pureBlack": False,
        "miuixMonet": False, "fontScale": 100,
    }
