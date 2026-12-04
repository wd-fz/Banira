"""Exercise synchronized synthetic traffic against Flask and its real database."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from statistics import median, quantiles
from threading import Barrier
from time import perf_counter, sleep

from conftest import TEST_PASSWORD, account, change, sign_in
from sqlalchemy import func, select
from test_flows import STUDENT, create_class, local_import, publish
from test_live import QUESTIONS, command
from test_spreadsheet import preview
from werkzeug.security import generate_password_hash

from banira.api import live
from banira.common import now
from banira.jobs import claim, run_job
from banira.judging import handler
from banira.models import BackgroundJob, ClassMember, LiveResponse, Submission, User, db, identifier
from banira.spreadsheets import HEADERS, make

STUDENTS = 120


def roster(app, teacher_id, classes):
    hashed = generate_password_hash(TEST_PASSWORD, method="pbkdf2:sha256:1000")
    usernames = [f"synthetic-{number:03d}" for number in range(STUDENTS)]
    with app.app_context():
        users = [User(
            id=identifier(), username=name, username_key=name, display_name=name, role="student",
            password_hash=hashed, created_by=teacher_id, must_change_password=False,
        ) for name in usernames]
        db.session.add_all(users)
        db.session.flush()
        db.session.add_all(ClassMember(class_id=classes[index % len(classes)], student_id=user.id)
                           for index, user in enumerate(users))
        db.session.commit()
    return [sign_in(app, username) for username in usernames]


def p95(values):
    return quantiles(values, n=100)[94]


def report(app, message):
    with app.app_context():
        print(f"CAPACITY {db.engine.dialect.name} {message}")


def test_full_python_capacity(app):
    owner = account(app, "python-capacity", "teacher")
    teacher = sign_in(app, "python-capacity")
    room = create_class(teacher, "并发编程交卷测试")
    clients = roster(app, owner, [room])
    question = {
        "id": "double", "type": "programming_full", "content": "输出整数的两倍。", "language": "python",
        "maxScoreUnits": 500, "starterCode": "", "grading": {"tests": [
            {"input": f"{number}\n", "output": f"{number * 2}\n", "scoreUnits": 100}
            for number in (-19, 2, 17, 34, 7001)
        ]},
    }
    uploaded = local_import(teacher, json.dumps({
        "schemaVersion": 2, "renderer": "native", "title": "并发编程", "questions": [question],
    }).encode())
    assert uploaded.status_code == 201, uploaded.json
    assignment_id = publish(teacher, uploaded.json["versionId"], [room])["id"]
    start = Barrier(STUDENTS)

    def submit(index):
        start.wait(30)
        started = perf_counter()
        response = change(clients[index], "POST", f"{STUDENT}/{assignment_id}/submit", json={
            "baseRevision": 0, "requestId": f"capacity-python-{index:03d}",
            "answers": {"double": "print(int(input()) * 2)"},
        })
        assert response.status_code == 202 and response.json["totalScoreUnits"] is None, response.json
        return response.json["id"], (perf_counter() - started) * 1000

    # Enqueue the whole class before measuring the cold queue. A wall clock starts at the
    # actual creation of each job, while a monotonic clock measures test process elapsed time.
    with ThreadPoolExecutor(max_workers=STUDENTS) as pool:
        accepted = list(pool.map(submit, range(STUDENTS)))
    assert len({item[0] for item in accepted}) == STUDENTS
    workers = 2
    started = perf_counter()

    def judge_pending():
        waits = []
        while True:
            with app.app_context():
                lease = claim(("judge",))
                if lease is None:
                    pending = db.session.scalar(select(func.count()).select_from(BackgroundJob).where(
                        BackgroundJob.kind == "judge", BackgroundJob.state.in_(("QUEUED", "RUNNING")),
                    ))
                    if not pending:
                        return waits
                else:
                    job = db.session.get(BackgroundJob, lease.job_id)
                    waits.append((job.id, (now() - job.created_at).total_seconds()))
                    assert run_job(lease, handler)
                    continue
            assert perf_counter() - started < 180, "Judge queue did not drain within the test budget"
            sleep(0.1)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        attempts = [entry for group in pool.map(lambda _: judge_pending(), range(workers)) for entry in group]
    drain = perf_counter() - started
    waits_by_job = {}
    for key, delay in attempts:
        waits_by_job[key] = min(waits_by_job.get(key, delay), delay)
    waits = list(waits_by_job.values())
    assert len(waits) == STUDENTS
    with app.app_context():
        totals = db.session.execute(select(Submission.status, Submission.total_units, func.count())
                                    .group_by(Submission.status, Submission.total_units)).all()
    assert totals == [("GRADED", 500, STUDENTS)], totals
    report(app, f"python n={STUDENTS} tests=5 workers={workers} receipt_p95_ms={p95([item[1] for item in accepted]):.1f} "
                f"wait_p50_s={median(waits):.2f} wait_p95_s={p95(waits):.2f} wait_max_s={max(waits):.2f} "
                f"drain_s={drain:.2f} retries={len(attempts) - STUDENTS} failed=0")


def test_two_simultaneous_live_rounds(app, monkeypatch):
    owner = account(app, "live-capacity", "teacher")
    teacher = sign_in(app, "live-capacity")
    classes = [create_class(teacher, f"合成测验班 {index}") for index in range(2)]
    clients = roster(app, owner, classes)
    doc = {"schemaVersion": 1, "renderer": "native", "title": "合成课堂", "questions": QUESTIONS}
    uploaded = local_import(teacher, json.dumps(doc).encode())
    assert uploaded.status_code == 201, uploaded.json
    clock = now()
    monkeypatch.setattr(live, "now", lambda: clock)
    quizzes, rounds = [], []
    for classroom, question in zip(classes, QUESTIONS, strict=True):
        quiz = change(teacher, "POST", "/teacher/live-quizzes", json={
            "title": "容量测试", "classIds": [classroom], "source": "version", "sourceId": uploaded.json["versionId"],
            "questionIds": [question["id"]], "durationSeconds": 5,
        })
        assert quiz.status_code == 201, quiz.json
        quizzes.append(quiz.json["id"])
        started = command(teacher, quiz.json["id"], 0, "start")
        assert started.status_code == 200, started.json
        rounds.append(started.json["round"]["id"])

    start = Barrier(STUDENTS)

    def respond(index):
        client = clients[index]
        room = index % 2
        path = f"/student/live-quizzes/{quizzes[room]}"
        joined = change(client, "POST", path + "/join")
        assert joined.status_code == 200 and joined.json["round"]["question"]["content"] == QUESTIONS[room]["content"], joined.json
        outsider = client.get(f"/api/v1/student/live-quizzes/{quizzes[1 - room]}/state")
        assert outsider.status_code == 404
        start.wait(45)
        began = perf_counter()
        state = client.get("/api/v1" + path + "/state")
        state_ms = (perf_counter() - began) * 1000
        assert state.status_code == 200 and "solution" not in state.json["round"]
        accepted = change(client, "PUT", path + f"/rounds/{rounds[room]}/response", json={
            "requestId": f"live-capacity-{index:03d}", "answer": room == 0, "baseRevision": 0,
        })
        assert accepted.status_code == 200, accepted.json
        return state_ms, (perf_counter() - began) * 1000

    with ThreadPoolExecutor(max_workers=STUDENTS) as pool:
        latencies = list(pool.map(respond, range(STUDENTS)))
    clock += timedelta(seconds=5)
    overdue = change(clients[0], "PUT", f"/student/live-quizzes/{quizzes[0]}/rounds/{rounds[0]}/response", json={
        "requestId": "live-late-capacity", "baseRevision": 1, "answer": False,
    })
    assert overdue.status_code == 409
    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(LiveResponse)) == STUDENTS
    for quiz in quizzes:
        revealed = command(teacher, quiz, 1, "reveal")
        assert revealed.json["round"]["responseCount"] == STUDENTS // 2
        projection = teacher.get(f"/api/v1/teacher/live-quizzes/{quiz}/projection")
        assert b"synthetic-" not in projection.data and "solution" not in projection.json["round"]
    report(app, f"live n={STUDENTS} rooms=2 simulated_window_s=5 state_p95_ms={p95([item[0] for item in latencies]):.1f} "
                f"state_and_answer_p95_ms={p95([item[1] for item in latencies]):.1f} "
                f"state_and_answer_max_ms={max(item[1] for item in latencies):.1f} missed=0")


def test_excel_thousand_row_preview(app):
    account(app, "xlsx-capacity", "teacher")
    teacher = sign_in(app, "xlsx-capacity")
    room = create_class(teacher, "表格压力测试班")
    contents = make({"students": (HEADERS["students"], [(f"{number:05d}", "合成测试") for number in range(1000)])},
                    template=True).getvalue()
    started = perf_counter()
    response = preview(teacher, contents, "students", room)
    elapsed = perf_counter() - started
    assert response.status_code == 201 and response.json["validCount"] == 1000, response.json
    report(app, f"xlsx rows=1000 bytes={len(contents)} elapsed_ms={elapsed * 1000:.1f} cpu_visible={os.cpu_count()}")
