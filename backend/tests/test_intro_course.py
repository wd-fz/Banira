import io
import json

from conftest import ROOT, account, change, sign_in

from banira import sandbox
from banira.scoring import assemble


def test_course_import_validation_publication_and_reference_programs(app):
    account(app, "intro-teacher", "teacher")
    teacher = sign_in(app, "intro-teacher")
    lessons = sorted((ROOT / "examples" / "python-intro").glob("*.json"))
    assert len(lessons) == 7
    drafts = "/teacher/homework-drafts"
    for path in lessons:
        raw = path.read_bytes()
        doc = json.loads(raw)
        imported = change(teacher, "POST", drafts + "/import", data={"file": (io.BytesIO(raw), path.name)})
        assert imported.status_code == 201, (path.name, imported.json)
        draft = imported.json
        assert draft["document"] == doc
        uri = drafts + "/" + draft["id"]
        result = change(teacher, "POST", uri + "/validate", json={
            "baseRevision": draft["revision"], "document": doc,
        })
        assert result.status_code == 200, (path.name, result.json)
        assert result.json["totalScoreUnits"] == 10000
        committed = change(teacher, "POST", uri + "/commit", json={
            "baseRevision": draft["revision"], "requestId": "course-" + path.stem,
        })
        assert committed.status_code == 201, (path.name, committed.json)
        assert len(doc["questions"]) == 5
        programs = []
        for question in doc["questions"]:
            assert question["knowledgePoints"] and question["explanation"].strip()
            rule = question["grading"]
            if question["type"] == "programming":
                code = assemble(question["code"], {key: value["accepted"][0] for key, value in rule["blanks"].items()})
            elif question["type"] == "programming_full":
                code = rule["referenceCode"]
            else:
                continue
            programs.append(question["type"])
            assert len(question["samples"]) == 2 and len(rule["tests"]) >= 3
            cases = question["samples"] + rule["tests"]
            assert len({case["input"] for case in cases}) == len(cases)
            with app.app_context():
                for case in cases:
                    result = sandbox.run(code, case["input"])
                    assert sandbox.test_result(result, case["output"])["passed"], (question["id"], case, result)
        assert programs == ["programming", "programming_full"]
