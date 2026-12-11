"""Seed or fingerprint a synthetic class in the CI Compose instance."""

import io
import json
import os
import sys
from datetime import timedelta
from time import monotonic, sleep
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from sqlalchemy import select, text
from werkzeug.security import generate_password_hash

from banira import create_app
from banira.common import now
from banira.maintenance import check_data
from banira.models import Answer, Asset, AssignmentStudent, Grade, Submission, User, Version, db

USERNAMES = ("lifecycle-ci-teacher", "lifecycle-ci-student")
PASSWORD = "Synthetic-deployment-fixture-only"


def seed(app, program=False):
    origin = app.config["APP_ORIGIN"]
    teacher, pupil = (app.test_client() for _ in USERNAMES)
    forwarded = {}
    if token_file := os.getenv("BANIRA_EXTERNAL_PROXY_TOKEN_FILE"):
        site = urlsplit(origin)
        forwarded = {
            "X-Banira-Proxy-Token": Path(token_file).read_text().strip(),
            "X-Forwarded-Host": site.netloc,
            "X-Forwarded-Port": str(site.port or 443),
            "X-Forwarded-Proto": "https",
            "X-Forwarded-For": "192.0.2.41",
        }

    def request(client, route, *, data=None, files=None, status=200):
        url = "/api/v1" + route
        token = client.get("/api/v1/auth/csrf", base_url=origin, headers=forwarded).json["csrfToken"]
        reply = client.post(url, base_url=origin, json=data, data=files,
                            headers={**forwarded, "X-CSRF-Token": token, "Referer": origin + "/", "Origin": origin})
        assert reply.status_code == status, (route, reply.status_code, reply.json.get("error", {}).get("code"))
        return reply.json

    with app.app_context():
        assert db.session.scalar(select(User.id).limit(1)) is None, "Fixture requires a fresh test database"
        db.session.add(User(username=USERNAMES[0], username_key=USERNAMES[0], display_name="合成教师",
                            role="teacher", password_hash=generate_password_hash(PASSWORD), must_change_password=False))
        db.session.commit()

    request(teacher, "/auth/login", data={"username": USERNAMES[0], "password": PASSWORD})
    classroom = request(teacher, "/teacher/classes", data={"name": "部署验收班"}, status=201)["id"]
    credential = request(teacher, f"/teacher/classes/{classroom}/students",
                         data={"displayName": "合成学生", "username": USERNAMES[1]}, status=201)["credentials"][0]
    initial = credential["temporaryPassword"]
    request(pupil, "/auth/login", data={"username": USERNAMES[1], "password": initial})
    request(pupil, "/me/password", data={"currentPassword": initial, "newPassword": PASSWORD})

    questions = [{"id": "answer", "type": "true_false", "content": "测试题", "maxScoreUnits": 100,
                  "grading": {"answer": True}}]
    submitted = {"answer": True}
    native_questions = list(questions)
    if program:
        native_questions.append({
            "id": "python", "type": "programming_full", "content": "输出输入整数的两倍。", "maxScoreUnits": 200,
            "language": "python", "starterCode": "", "grading": {"tests": [
                {"input": "7\n", "output": "14\n", "scoreUnits": 100},
                {"input": "-31\n", "output": "-62\n", "scoreUnits": 100},
            ]},
        })
        submitted["python"] = "print(2 * int(input()))"
    native = {"schemaVersion": 2, "title": "部署验收题", "renderer": "native", "questions": native_questions}
    imported = request(teacher, "/teacher/homeworks/import", status=201,
                       files={"file": (io.BytesIO(json.dumps(native).encode()), "fixture.json")})
    fragment = b"<!doctype html><meta charset=utf-8><p>Fixture</p><script src=/sdk/banira.js></script>"
    request(teacher, "/teacher/homeworks/import", status=201, files={
        "file": (io.BytesIO(fragment), "fixture.html"),
        "questionsFile": (io.BytesIO(json.dumps({"title": "合成附件", "questions": questions}).encode()), "questions.json"),
    })
    assignment = request(teacher, "/teacher/assignments", status=201, data={
        "versionId": imported["versionId"], "classIds": [classroom], "expectedAudienceCount": 1,
        "deadlineLocal": (now() + timedelta(days=3)).isoformat(timespec="minutes"),
    })
    result = request(pupil, f"/student/assignments/{assignment['id']}/submit", status=202 if program else 201, data={
        "baseRevision": 0, "requestId": "lifecycle-ci-fixture", "answers": submitted,
    })
    if not program:
        assert result["totalScoreUnits"] == 100, result
        return
    deadline = monotonic() + 90
    while monotonic() < deadline:
        with app.app_context():
            score = db.session.get(Submission, result["id"]).total_units
            if score is not None:
                assert score == 300, score
                return
        sleep(1)
    raise AssertionError("The production worker did not grade the synthetic Python submission")


def snapshot(app):
    with app.app_context():
        sessions = {}
        for label, columns in {
            "accounts": (User.id, User.username, User.role, User.active),
            "versions": (Version.id, Version.content_hash, Version.renderer),
            "audience": (AssignmentStudent.assignment_id, AssignmentStudent.student_id),
            "submissions": (Submission.id, Submission.assignment_id, Submission.payload_hash, Submission.total_units),
            "answers": (Answer.id, Answer.value),
            "grades": (Grade.answer_id, Grade.units, Grade.feedback),
            "assets": (Asset.id, Asset.path, Asset.sha256),
        }.items():
            rows = [list(row) for row in db.session.execute(select(*columns).order_by(*columns[:1]))]
            assert rows, label
            sessions[label] = rows
        sessions["checkedAssets"] = check_data()
        assert sessions["checkedAssets"] > 0
        schema = db.session.scalar(text("select version_num from alembic_version"))
        return {"schema": schema, "fixture": sessions}


mode, = sys.argv[1:]
application = create_app()
if mode in {"seed", "seed-program"}:
    seed(application, program=mode == "seed-program")
elif mode != "snapshot":
    raise SystemExit("Expected seed or snapshot")
print(json.dumps(snapshot(application), ensure_ascii=False, sort_keys=True))
