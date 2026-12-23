import json

from conftest import account, change, sign_in
from test_flows import NATIVE, STUDENT, create_class, enroll, local_import, publish

from banira.models import User, db


def test_discussion_exposes_aggregates_without_rosters_or_private_program_details(app):
    owner = account(app, "discussion-teacher", "teacher")
    account(app, "another-teacher", "teacher")
    teacher = sign_in(app, "discussion-teacher")
    other = sign_in(app, "another-teacher")
    first, second = create_class(teacher, "合成甲班"), create_class(teacher, "合成乙班")
    outside = create_class(other, "其他班级")
    students = []
    for i in range(3):
        learner = f"student-discussion-{i}"
        key = account(app, learner, "student", owner)
        with app.app_context():
            db.session.get(User, key).display_name = f"匿名样本{i}"
            db.session.commit()
        enroll(app, first if i < 2 else second, key)
        if i == 1:
            enroll(app, second, key)
        students.append(sign_in(app, learner))
    document = json.loads(NATIVE)
    document["questions"][0]["content"] = "匿名样本0 选哪一个？"
    document["questions"][0]["explanation"] = "student-discussion-0 学习输出函数。"
    document["title"] = "不应投屏的自定义作业标题"
    version = local_import(teacher, json.dumps(document).encode()).json["versionId"]
    key = publish(teacher, version, [first, second], deadlineLocal=None)["id"]
    for i, student in enumerate(students):
        answers = {
            "output": "b" if i < 2 else "a", "types": ["a", "c"] if i == 1 else ["a", "b"],
            "strings": False, "length": {"length": ["  size ", "size", "len"][i], "text": "匿名样本0"},
            "sum": {"start": "2" if i != 1 else "not valid!", "step": "i"},
        }
        result = change(student, "POST", f"{STUDENT}/{key}/submit", json={
            "baseRevision": 0, "requestId": f"stats-review-{i}", "answers": answers,
        })
        assert result.status_code == 201, result.json

    url = f"/api/v1/teacher/analytics/assignments/{key}/discussion"
    assert students[0].get(url).status_code == 403
    assert other.get(url).status_code == 404
    assert teacher.get(url, query_string={"class": outside}).status_code == 404
    assert teacher.get(url, query_string={"basis": "other"}).status_code == 422
    assert teacher.get(url, query_string={"from": "invalid"}).status_code == 422
    assert teacher.get(url, query_string={"to": "2000-01-01"}).json == {"questions": []}
    early = teacher.get(url, query_string={"to": "2000-01-01", "basis": "submitted"}).json
    assert early["questions"] and all(q["submitted"] == 0 and q["rate"] is None for q in early["questions"])
    response = teacher.get(url)
    assert response.status_code == 200
    for marker in ("匿名样本", "student-discussion", "不应投屏", "not valid!", "stdout", "stderr", "scoreUnits", "grading"):
        assert marker not in str(response.json)
    items = response.json["questions"]
    assert [item["rate"] for item in items] == sorted(item["rate"] for item in items)
    by_number = {item["number"]: item for item in items}
    assert [o["count"] for o in by_number[1]["choices"]] == [1, 2, 0]
    assert [o["correct"] for o in by_number[1]["choices"]] == [True, False, False]
    assert [o["count"] for o in by_number[2]["choices"]] == [3, 2, 1]
    assert [o["correct"] for o in by_number[2]["choices"]] == [True, True, False]
    assert by_number[3]["choices"][1]["correct"] and by_number[3]["choices"][1]["count"] == 3
    assert by_number[3]["empty"] == 0
    assert by_number[4]["blanks"][0]["wrong"] == [{"text": "size", "count": 2}]
    assert by_number[4]["blanks"][1]["other"] == 3
    assert by_number[5]["verdicts"] == [{"category": "CE", "count": 1}, {"category": "WA", "count": 2}]
    assert by_number[6]["empty"] == 3
    subset = teacher.get(url, query_string={"class": first}).json["questions"]
    assert all(item["submitted"] == 2 for item in subset)
    assert [o["count"] for o in next(q for q in subset if q["number"] == 1)["choices"]] == [0, 2, 0]
    second_group = teacher.get(url, query_string={"class": second}).json["questions"]
    assert next(q for q in second_group if q["number"] == 4)["blanks"][0]["wrong"] == []
    facts = teacher.get("/api/v1/teacher/analytics").json["facts"]
    assert len(facts["unanswered"]) == 3
    assert all(facts["answers"][i][1] == 5 for i in facts["unanswered"])
    assert "not valid!" not in str(facts)
