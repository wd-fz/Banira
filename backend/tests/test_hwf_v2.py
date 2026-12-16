import json
from datetime import timedelta
from hashlib import sha256

from conftest import account, change, sign_in
from test_flows import STUDENT, create_class, enroll, local_import, publish

from banira.common import now
from banira.hwf import canonical
from banira.models import Assignment, Version, db


def test_versioned_text_formats_and_private_explanation(app):
    owner = account(app, "rich-teacher", "teacher")
    pupil = account(app, "rich-student", "student", owner)
    teacher, student = sign_in(app, "rich-teacher"), sign_in(app, "rich-student")
    group = create_class(teacher, "公式练习班")
    enroll(app, group, pupil)
    plain = {
        "schemaVersion": 1, "title": "公式", "renderer": "native", "questions": [
            {"id": "proof", "type": "true_false", "content": "**真** $2^2$", "maxScoreUnits": 200,
             "grading": {"answer": True}, "explanation": "**解析** $4$ HIDDEN_RICH_FIXTURE"},
        ],
    }
    old = local_import(teacher, json.dumps(plain).encode())
    assert old.status_code == 201, old.json
    old_hash = sha256(canonical({
        "title": plain["title"], "description": "", "renderer": "native", "questions": plain["questions"],
        "entry": None, "assets": [],
    })).hexdigest()
    with app.app_context():
        old_version = db.session.get(Version, old.json["versionId"])
        assert (old_version.schema_version, old_version.content_hash) == (1, old_hash)

    rich = {**plain, "schemaVersion": 2, "description": "- 说明", "descriptionFormat": "markdown"}
    rich["questions"][0].update(contentFormat="markdown", explanationFormat="markdown")
    bad = local_import(teacher, json.dumps({**rich, "schemaVersion": 1}).encode())
    assert bad.status_code == 422
    result = local_import(teacher, json.dumps(rich).encode(), template=old.json["templateId"])
    assert result.status_code == 201, result.json
    assigned = publish(teacher, result.json["versionId"], [group])
    path = f"{STUDENT}/{assigned['id']}"
    attempt = student.get(f"/api/v1{path}").json
    assert attempt["assignment"]["descriptionFormat"] == "markdown"
    assert attempt["questions"] == [{
        "id": "proof", "type": "true_false", "content": "**真** $2^2$", "contentFormat": "markdown",
        "maxScoreUnits": 200,
    }]
    receipt = change(student, "POST", f"{path}/submit", json={
        "baseRevision": 0, "requestId": "rich-material-fixture-1", "answers": {"proof": True},
    })
    assert receipt.status_code == 201, receipt.json
    before = student.get(f"/api/v1{path}/result")
    assert b"HIDDEN_RICH_FIXTURE" in before.data and before.json["answers"][0]["explanationFormat"] == "markdown"
    with app.app_context():
        assignment = db.session.get(Assignment, assigned["id"])
        assignment.deadline_at = now() - timedelta(seconds=1)
        db.session.commit()
    after = student.get(f"/api/v1{path}/result").json["answers"][0]
    assert after["explanationFormat"] == "markdown"
    assert after["solution"] is True and after["scoreUnits"] == 200
    assert "HIDDEN_RICH_FIXTURE" in after["explanation"]
