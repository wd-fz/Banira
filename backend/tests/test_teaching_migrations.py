"""A rejected downgrade must leave all teaching revisions usable."""

from conftest import change, sign_in
from sqlalchemy import select, text
from test_live import classroom
from test_programs import program
from test_publication_policy import attempt, offer

from banira.models import (
    Answer,
    Assignment,
    Draft,
    Grade,
    LiveRound,
    Question,
    StudentSuspension,
    Submission,
    db,
)


def schema(app):
    with app.app_context():
        assert not db.session.execute(text("PRAGMA foreign_key_check")).all()
        return (
            db.session.scalar(text("SELECT version_num FROM alembic_version")),
            db.session.execute(text("SELECT name, sql FROM sqlite_schema ORDER BY name")).all(),
        )


def rejected(app, target):
    original = schema(app)
    result = app.test_cli_runner().invoke(args=["db", "downgrade", target])
    assert result.exit_code != 0
    assert schema(app) == original


def test_publication_guard_rolls_back_earlier_ddl_and_revision_changes(app):
    # This guard runs after the live and suspension downgrades. Checking only
    # that the assignment survived would miss the two partially applied steps.
    teacher, student, _, work = offer(app, allowRetry=True)
    rejected(app, "b9a43c5072ed")
    assert student.get("/api/v1" + work).json["assignment"]["allowRetry"]
    assert teacher.get("/api/v1/teacher/live-quizzes").status_code == 200


def test_deleted_assignments_cannot_reappear_on_downgrade(app):
    teacher, student, key, work = offer(app)
    target = "/teacher/assignments/" + key
    assert change(teacher, "DELETE", target).status_code == 200
    rejected(app, "34eac2374bd1")
    assert student.get("/api/v1" + work).status_code == 404
    assert change(teacher, "POST", target + "/restore").status_code == 200
    assert student.get("/api/v1" + work).status_code == 200


def test_suspension_guard_preserves_the_authorized_teacher(app):
    teacher, student, _, _ = offer(app)
    user_id = student.get("/api/v1/auth/me").json["id"]
    route = f"/teacher/students/{user_id}"
    assert change(teacher, "POST", route + "/deactivate").status_code == 200
    rejected(app, "ab85239fd121")
    with app.app_context():
        assert db.session.get(StudentSuspension, user_id) is not None
    assert change(teacher, "POST", route + "/reactivate").status_code == 200


def test_lesson_guard_preserves_frozen_explanations(app):
    _, _, quiz, _, _ = classroom(app)
    rejected(app, "7ee521f01b86")
    with app.app_context():
        first = db.session.scalar(select(LiveRound).filter_by(quiz_id=quiz, position=0))
        assert first.explanation == "**私有讲解**"
        assert first.explanation_format == "markdown"
        assert first.projection_mode == "hidden"

        first.explanation = None
        first.explanation_format = None
        first.projection_mode = "answer"
        db.session.commit()
    rejected(app, "7ee521f01b86")


def test_conflict_during_upgrade_can_be_fixed_and_retried(app):
    runner = app.test_cli_runner()
    assert runner.invoke(args=["db", "downgrade", "b9a43c5072ed"]).exit_code == 0
    # An unexpected table causes the second teaching revision to fail after
    # the publication columns have already been added.
    with app.app_context():
        db.session.execute(text("CREATE TABLE student_suspensions (legacy TEXT)"))
        db.session.execute(text("INSERT INTO student_suspensions VALUES ('kept')"))
        db.session.commit()
    original = schema(app)
    assert runner.invoke(args=["db", "upgrade"]).exit_code != 0
    assert schema(app) == original
    with app.app_context():
        assert db.session.scalar(text("SELECT legacy FROM student_suspensions")) == "kept"
        db.session.execute(text("DROP TABLE student_suspensions"))
        db.session.commit()
    result = runner.invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    offer(app, allowRetry=True)


def test_passed_programs_upgrade_resolves_pending_papers_and_locked_drafts(app, monkeypatch):
    teacher, student, assignment, path = offer(app, extra_student=True, questions=[program(), {**program(), "id": "p2"}])
    answers = {"p": {"x": "2 - 1"}, "p2": {"x": "1"}}
    receipt = change(student, "POST", path + "/submit", json=attempt(0, answers)).json
    other = sign_in(app, "also-enrolled")
    assert change(other, "POST", path + "/questions/p/submit", json=attempt(0, answers)).status_code == 200

    runner = app.test_cli_runner()
    assert runner.invoke(args=["db", "downgrade", "8f0bdc69e4af"]).exit_code == 0
    with app.app_context():
        record = db.session.get(Submission, receipt["id"])
        record.status, record.total_units, record.objective_units = "PENDING_REVIEW", None, 125
        grades = dict(db.session.execute(
            select(Question.key, Grade).join(Answer, Answer.question_id == Question.id)
            .join(Grade, Grade.answer_id == Answer.id).where(Answer.submission_id == record.id)
        ).all())
        evidence = {**grades["p"].detail, "equivalent": True, "suggestedUnits": 100}
        grades["p"].units, grades["p"].detail = None, evidence
        grades["p2"].units, grades["p2"].feedback = 125, "保留历史评分"
        grades["p2"].grader_id = db.session.get(Assignment, assignment).owner_id
        draft = db.session.scalar(select(Draft).where(Draft.assignment_id == assignment))
        draft.confirmed = {"p": {**draft.confirmed["p"], "mark": [None, evidence]}}
        db.session.commit()

    def no_run(*args, **kwargs):
        raise AssertionError("Upgrading must not run student code")

    monkeypatch.setattr("banira.scoring.run", no_run)
    result = runner.invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, (result.output, result.exception)
    url = "/api/v1/teacher/submissions/" + receipt["id"]
    review = teacher.get(url).json
    assert review["score"]["totalScoreUnits"] == review["score"]["objectiveScoreUnits"] == 325
    assert review["answers"][0]["scoreUnits"] == 200
    assert "equivalent" not in review["answers"][0]["detail"]
    assert review["answers"][1]["feedback"] == "保留历史评分"
    assert teacher.get("/api/v1/teacher/submissions?status=PENDING_REVIEW").json["rows"]["items"] == []
    locked = other.get("/api/v1" + path + "/draft").json["confirmed"][0]
    assert locked["scoreUnits"] == 200
    assert locked["tests"] == {"passed": 1, "total": 1}
