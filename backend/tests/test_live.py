import json
from datetime import timedelta

from conftest import account, change, sign_in
from sqlalchemy import func, select
from test_flows import create_class, enroll, local_import

from banira.api import live
from banira.common import now
from banira.models import LiveResponse, Submission, db

TEACHER = "/teacher/live-quizzes"
STUDENT = "/student/live-quizzes"
QUESTIONS = [
    {"id": "one", "type": "true_false", "content": "课堂第一题", "maxScoreUnits": 100,
     "explanation": "**私有讲解**", "grading": {"answer": True}},
    {"id": "two", "type": "true_false", "content": "尚未开放的第二题", "maxScoreUnits": 100, "grading": {"answer": False}},
]


def classroom(app, *, allow_changes=True, include_unopened=False):
    owner = account(app, "live-teacher", "teacher")
    account(app, "live-other-teacher", "teacher")
    learner = account(app, "live-student", "student", owner)
    account(app, "live-stranger", "student")
    teacher = sign_in(app, "live-teacher")
    room = create_class(teacher, "合成课堂")
    enroll(app, room, learner)
    questions = [{**QUESTIONS[0], "explanationFormat": "markdown"}, QUESTIONS[1]]
    if include_unopened:
        questions.append({**QUESTIONS[1], "id": "three", "content": "课堂中没有开放的第三题"})
    document = {"schemaVersion": 2, "renderer": "native", "title": "合成课堂题目", "questions": questions}
    imported = local_import(teacher, json.dumps(document).encode())
    assert imported.status_code == 201
    version = imported.json["versionId"]
    options = teacher.get(f"/api/v1{TEACHER}/questions", query_string={"version": version})
    assert options.json["total"] == len(questions) and b"grading" not in options.data
    created = change(teacher, "POST", TEACHER, json={
        "title": "随堂练习", "classIds": [room], "source": "version", "sourceId": version,
        "questionIds": [question["id"] for question in questions], "durationSeconds": 5, "allowChanges": allow_changes,
    })
    assert created.status_code == 201, created.json
    return teacher, sign_in(app, "live-student"), created.json["id"], room, owner


def command(teacher, quiz, revision, action):
    return change(teacher, "POST", f"{TEACHER}/{quiz}/control", json={"revision": revision, "action": action})


def test_live_round_resumes_and_reveals_only_authorized_data(app, monkeypatch):
    teacher, student, quiz, room, owner = classroom(app)
    path = f"{STUDENT}/{quiz}"
    lobby = student.get(f"/api/v1{path}/state").json
    assert lobby["state"] == "LOBBY" and not lobby["joined"] and not lobby["round"]
    clock = now()
    monkeypatch.setattr(live, "now", lambda: clock)
    started = command(teacher, quiz, 0, "start")
    assert started.status_code == 200, started.json
    assert command(teacher, quiz, 0, "next").status_code == 409
    assert command(teacher, quiz, 1, "reveal").status_code == 409
    new_student = account(app, "joined-class-late", "student", owner)
    enroll(app, room, new_student)
    for username in ("live-stranger", "joined-class-late"):
        other = sign_in(app, username)
        assert change(other, "POST", path + "/join").status_code == 404
    other_teacher = sign_in(app, "live-other-teacher")
    assert other_teacher.get(f"/api/v1{TEACHER}/{quiz}/projection").status_code == 404
    joined = change(student, "POST", path + "/join")
    assert joined.json["joinedCount"] == 1
    current = joined.json["round"]
    assert "solution" not in current and "distribution" not in current
    assert "尚未开放的第二题" not in joined.get_data(as_text=True)
    args = {"answer": False, "requestId": "live-respond-one", "baseRevision": 0}
    answer = path + f"/rounds/{current['id']}/response"
    first = change(student, "PUT", answer, json=args)
    assert first.status_code == 200 and first.json["revision"] == 1
    assert change(student, "PUT", answer, json=args).json == first.json
    assert change(student, "PUT", answer, json={**args, "requestId": "live-stale-answer"}).status_code == 409
    patch = {**args, "answer": True, "baseRevision": 1, "requestId": "live-updated-answer"}
    assert change(student, "PUT", answer, json=patch).json["revision"] == 2
    reconnected = sign_in(app, "live-student").get(f"/api/v1{path}/state").json
    assert reconnected["round"]["receipt"]["answer"] is True
    clock += timedelta(seconds=5)
    late = change(student, "PUT", answer, json={**patch, "baseRevision": 2, "requestId": "live-late-answer"})
    assert late.status_code == 409
    revealed = command(teacher, quiz, 1, "reveal")
    assert revealed.json["round"]["distribution"] is None
    result = student.get(f"/api/v1{path}/state").json["round"]
    assert result["solution"] is True and result["scoreUnits"] == 100
    projector = teacher.get(f"/api/v1{TEACHER}/{quiz}/projection")
    assert not {"solution", "receipt", "scoreUnits"} & projector.json["round"].keys()
    assert b"live-student" not in projector.data
    assert command(teacher, quiz, 2, "next").json["round"]["number"] == 2
    assert command(teacher, quiz, 3, "end").json["state"] == "ENDED"
    assert student.get(f"/api/v1{path}/state").json["results"][0]["scoreUnits"] == 100
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Submission)) == 0
        assert db.session.scalar(select(func.count()).select_from(LiveResponse)) == 1


def test_teacher_can_publish_closed_rounds_after_skipping_reveal(app):
    teacher, student, quiz, _, _ = classroom(app, include_unopened=True)
    path = f"{STUDENT}/{quiz}"
    assert command(teacher, quiz, 0, "start").status_code == 200
    first = change(student, "POST", path + "/join").json["round"]["id"]
    answered = change(student, "PUT", path + f"/rounds/{first}/response", json={
        "answer": True, "baseRevision": 0, "requestId": "class-later-reveal",
    })
    assert answered.status_code == 200
    assert command(teacher, quiz, 1, "close").status_code == 200
    assert command(teacher, quiz, 2, "next").status_code == 200
    assert command(teacher, quiz, 3, "reveal-all").status_code == 409
    assert command(teacher, quiz, 3, "end").json["unrevealedCount"] == 2
    waiting = student.get(f"/api/v1{path}/state").json
    assert waiting["unrevealedCount"] == 2 and waiting["results"] == [] and "solution" not in waiting["round"]
    assert command(sign_in(app, "live-other-teacher"), quiz, 4, "reveal-all").status_code == 404
    assert command(teacher, quiz, 3, "reveal-all").status_code == 409
    assert command(teacher, quiz, 4, "reveal-all").json["unrevealedCount"] == 0
    assert command(teacher, quiz, 5, "reveal-all").status_code == 409
    results = student.get(f"/api/v1{path}/state").json["results"]
    assert [(item["number"], item["answer"], item["solution"], item["scoreUnits"]) for item in results] == [
        (1, True, True, 100), (2, None, False, 0),
    ]
    projector = teacher.get(f"/api/v1{TEACHER}/{quiz}/projection").json
    assert "results" not in projector and "solution" not in projector["round"]


def test_waiting_room_is_live_until_start_and_never_shows_questions(app, monkeypatch):
    teacher, student, quiz, room, owner = classroom(app)
    path = f"{STUDENT}/{quiz}"
    teacher_path = f"/api/v1{TEACHER}/{quiz}"
    clock = now()
    monkeypatch.setattr(live, "now", lambda: clock)
    outsider = sign_in(app, "live-stranger")
    assert change(outsider, "POST", path + "/join").status_code == 404
    assert outsider.get("/api/v1" + STUDENT).json["total"] == 0
    assert student.get("/api/v1" + STUDENT + "?status=active").json["items"][0]["state"] == "LOBBY"
    for _ in range(2):
        joined = change(student, "POST", path + "/join")
        assert joined.status_code == 200 and joined.json["joinedCount"] == 1 and joined.json["joined"]
        assert not joined.json["round"] and "课堂第一题" not in joined.get_data(as_text=True)
    clock += timedelta(minutes=5)
    assert teacher.get(teacher_path).json["joinedCount"] == 1
    assert teacher.get(teacher_path + "/projection").json["round"] is None
    late = account(app, "waiting-for-start", "student", owner)
    enroll(app, room, late)
    waiting = sign_in(app, "waiting-for-start")
    assert change(waiting, "POST", path + "/join").json["joinedCount"] == 2
    assert change(teacher, "DELETE", f"/teacher/classes/{room}/students/{late}").status_code == 200
    assert teacher.get(teacher_path).json["joinedCount"] == 1
    assert waiting.get(f"/api/v1{path}/state").status_code == 404
    assert waiting.get("/api/v1" + STUDENT).json["total"] == 0
    enroll(app, room, account(app, "added-before-start", "student", owner))
    current = command(teacher, quiz, 0, "start").json
    assert current["audienceCount"] == 2 and current["joinedCount"] == 1
    assert current["round"]["closesAt"] == live.iso(clock + timedelta(seconds=5))
    assert student.get(f"/api/v1{path}/state").json["round"]["state"] == "OPEN"
    assert change(waiting, "POST", path + "/join").status_code == 404
    late_client = sign_in(app, "added-before-start")
    assert change(late_client, "POST", path + "/join").json["joinedCount"] == 2


def test_private_report_and_opt_in_projector_do_not_mix(app):
    teacher, student, quiz, room, owner = classroom(app, include_unopened=True)
    path = f"{STUDENT}/{quiz}"
    console = f"/api/v1{TEACHER}/{quiz}"
    report = console + "/report"
    view = console + "/projection"
    others = []
    for index in range(6):
        name = f"extra-live-{index}"
        enroll(app, room, account(app, name, "student", owner))
        others.append(sign_in(app, name))
    assert teacher.get(report).status_code == 409
    assert student.get(report).status_code == 403
    assert sign_in(app, "live-other-teacher").get(report).status_code == 404
    assert command(teacher, quiz, 0, "project-answer").status_code == 409
    for client in [student, *others[:-1]]:
        assert change(client, "POST", path + "/join").status_code == 200
    active = command(teacher, quiz, 0, "start").json
    url = path + "/rounds/" + active["round"]["id"] + "/response"
    for i, client in enumerate([student, *others[:4]]):
        assert change(client, "PUT", url, json={
            "answer": i % 2 == 0, "requestId": f"report-test-{i}", "baseRevision": 0,
        }).status_code == 200
    hidden = {"solution", "distribution", "explanation", "explanationFormat", "scoreUnits", "receipt"}
    for revision in (1, 2):
        assert command(teacher, quiz, revision, "project-explanation").status_code == 409
        before = teacher.get(view)
        assert before.json["round"]["responseCount"] == 5
        assert not hidden.intersection(before.json["round"])
        assert "私有讲解" not in before.get_data(as_text=True)
        assert "私有讲解" not in student.get(f"/api/v1{path}/state").get_data(as_text=True)
        if revision == 1:
            assert command(teacher, quiz, revision, "close").status_code == 200
    revealed = command(teacher, quiz, 2, "reveal").json["round"]
    assert revealed["projectionMode"] == "hidden"
    assert [item["count"] for item in revealed["distribution"]] == [3, 2]
    result = student.get(f"/api/v1{path}/state").json["round"]
    assert result["explanation"] == "**私有讲解**" and result["explanationFormat"] == "markdown"
    projected = teacher.get(view).json["round"]
    assert "solution" not in projected and "explanation" not in projected
    assert command(teacher, quiz, 3, "project-answer").status_code == 200
    projected = teacher.get(view).json["round"]
    assert projected["solution"] is True and "explanation" not in projected
    assert command(teacher, quiz, 4, "project-explanation").status_code == 200
    assert teacher.get(view).json["round"]["explanation"] == "**私有讲解**"
    assert command(teacher, quiz, 5, "hide-answer").status_code == 200
    assert "solution" not in teacher.get(view).json["round"]
    assert command(teacher, quiz, 6, "next").status_code == 200
    assert not hidden.intersection(teacher.get(view).json["round"])
    assert command(teacher, quiz, 7, "end").status_code == 200
    private = teacher.get(report)
    assert private.headers["Cache-Control"] == "no-store"
    assert [member["username"] for member in private.json["members"] if not member["joined"]] == ["extra-live-5"]
    first, second, third = private.json["rounds"]
    assert first["correctCount"] == 3 and first["responseCount"] == 5 and first["correctRate"] == 60
    assert first["distribution"] == revealed["distribution"]
    assert [m["username"] for m in private.json["members"] if m["id"] in first["missing"]] == ["extra-live-4"]
    assert second["correctRate"] is None and len(second["missing"]) == 6
    assert not third["opened"] and not third["missing"]
    assert "scoreUnits" not in private.get_data(as_text=True)
    for response in (teacher.get(view), teacher.get(console), student.get(f"/api/v1{path}/state")):
        assert "extra-live" not in response.get_data(as_text=True)
        assert not {"members", "missing", "report"}.intersection(response.json)
    assert student.get(f"/api/v1{path}/state").json["results"][0]["explanation"] == "**私有讲解**"
