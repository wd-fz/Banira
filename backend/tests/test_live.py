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
    {"id": "one", "type": "true_false", "content": "课堂第一题", "maxScoreUnits": 100, "grading": {"answer": True}},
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
    questions = list(QUESTIONS)
    if include_unopened:
        questions.append({**QUESTIONS[1], "id": "three", "content": "课堂中没有开放的第三题"})
    document = {"schemaVersion": 1, "renderer": "native", "title": "合成课堂题目", "questions": questions}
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
    assert student.get(f"/api/v1{path}/state").status_code == 404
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
