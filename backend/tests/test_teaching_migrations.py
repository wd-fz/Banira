"""A rejected downgrade must leave all teaching revisions usable."""

from conftest import change
from sqlalchemy import select, text
from test_live import classroom
from test_publication_policy import offer

from banira.models import LiveRound, StudentSuspension, db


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
