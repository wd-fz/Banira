import json
import time

from test_flows import NATIVE, account, local_import, sign_in

from banira import sandbox
from banira.models import Question
from banira.scoring import assemble, grade_program


def program(code="print({{x}})", blanks=None, tests=None, units=None):
    blanks = blanks or {"x": {"accepted": ["1"], "scoreUnits": 100}}
    tests = tests if tests is not None else [{"input": "", "output": "1\n", "scoreUnits": 100}]
    total = sum(part["scoreUnits"] for part in blanks.values()) + sum(test["scoreUnits"] for test in tests)
    return {
        "id": "p",
        "type": "programming",
        "content": "补全程序。",
        "code": code,
        "blanks": [{"id": key} for key in blanks],
        "maxScoreUnits": units or total,
        "grading": {"blanks": blanks, "tests": tests},
    }


def homework(*questions):
    return json.dumps({"schemaVersion": 1, "title": "编程", "renderer": "native", "questions": list(questions)}).encode()


def test_question_types_and_program_definitions(app):
    account(app, "teacher-programs", "teacher")
    teacher = sign_in(app, "teacher-programs")
    for kind in ("short_answer", "essay"):
        old = {"id": "q", "type": kind, "content": "旧题型", "maxScoreUnits": 100}
        assert local_import(teacher, homework(old)).status_code == 422
    assert local_import(teacher, homework(program())).status_code == 201
    # Each blank appears once in the code, and nothing else is a placeholder.
    for code in ("print(1)", "print({{x}}, {{x}})", "print({{x}}, {{y}})"):
        response = local_import(teacher, homework(program(code)))
        assert response.status_code == 422 and response.json["error"]["details"]["issues"][0]["path"] == "questions[0].code"
    assert local_import(teacher, homework(program(units=999))).status_code == 422
    assert local_import(teacher, homework({**program(), "samples": [{"input": "", "output": "1"}]})).status_code == 201
    choice = json.loads(NATIVE)["questions"][0]
    assert local_import(teacher, homework({**choice, "code": "print(1)"})).status_code == 422


def test_sandbox_isolation_limits_and_grading(app, tmp_path):
    with app.app_context():
        assert sandbox.available()
        ok = sandbox.run("n = int(input())\nprint(sum(range(n)))", "10\n")
        assert (ok.status, ok.stdout) == ("ok", "45\n")
        # Nothing on the server is visible: not even a file made for this test.
        secret = tmp_path / "secret.txt"
        secret.write_text("never readable")
        leaked = sandbox.run(f"print(open({str(secret)!r}).read())")
        assert leaked.status == "error" and "never readable" not in leaked.stdout
        assert sandbox.run("import os\nprint(os.listdir('/'))").status == "error"
        started = time.monotonic()
        assert sandbox.run("while True:\n    pass", seconds=.5).status == "timeout"
        assert time.monotonic() - started < 3
        assert sandbox.run("x = bytearray(512 * 1024 * 1024)", memory_mb=32).status == "error"
        flood = sandbox.run("while True:\n    print('x' * 1000)", seconds=.5, output_limit=4096)
        assert flood.status == "output_limit" and len(flood.stdout) == 4096
        assert sandbox.same_output("55  \n\n", "55\n") and not sandbox.same_output("5 5", "55")

        definition = program(
            "n = int(input())\nwhile {{cond}}:\n    pass\nprint(n)",
            {"cond": {"accepted": ["False"], "scoreUnits": 100}},
            [{"input": "3\n", "output": "3\n", "scoreUnits": 100}],
        )
        question = Question(key="p", kind="programming", position=0, public={"code": definition["code"]}, max_units=200)
        rule = definition["grading"]
        assert assemble(definition["code"], {"cond": "True"}).splitlines()[1] == "while True:"
        assert grade_program(question, rule, {"cond": "False"}) == (
            200,
            {"blanks": {"cond": True}, "tests": [{"passed": True, "status": "ok", "verdict": "AC"}]},
        )
        # A program that never ends loses its tests, not the server's time.
        app.config["PYTHON_TIMEOUT"] = .5
        score, detail = grade_program(question, rule, {"cond": "True"})
        assert score == 0 and detail["tests"] == [{"passed": False, "status": "timeout", "verdict": "TLE"}]
        # Unfilled blanks are not run at all.
        assert grade_program(question, rule, {})[1]["tests"] == [{"passed": False, "status": "skipped"}]
        # Without the runtime the program waits for the teacher.
        app.config["PYTHON_WASM"] = tmp_path / "missing.wasm"
        assert grade_program(question, rule, {"cond": "False"})[0] is None


def test_all_passed_is_full_credit_with_or_without_legacy_flag(app):
    from banira.hwf import validate_program

    definition = program()
    question = Question(key="p", kind="programming", position=0, public={"code": definition["code"]}, max_units=200)
    rule = definition["grading"]
    with app.app_context():
        alternative = {"x": "2 - 1"}
        assert grade_program(question, rule, alternative)[0] == 200
        rule["fullCreditOnPass"] = True
        validate_program(definition, "questions[0]")
        assert grade_program(question, rule, alternative)[0] == 200
        assert grade_program(question, rule, {"x": "0"})[0] == 0
    account(app, "full-credit", "teacher")
    teacher = sign_in(app, "full-credit")
    assert local_import(teacher, homework(definition)).status_code == 201
    rule["tests"] = []
    definition["maxScoreUnits"] = 100
    assert local_import(teacher, homework(definition)).status_code == 422


def test_tested_program_uses_only_pass_count_and_rounds_once(app):
    tests = [{"input": "", "output": str(n), "scoreUnits": units} for n, units in [(1, 1), (2, 2), (3, 97)]]
    rule = program(tests=tests)["grading"]
    question = Question(key="p", kind="programming", position=0, public={"code": "print({{x}})"}, max_units=200)
    with app.app_context():
        assert grade_program(question, rule, {"x": "1"})[0] == 67
        assert grade_program(question, rule, {"x": "3"})[0] == 67
        assert grade_program(question, rule, {})[0] == 0
        rule["tests"] = tests[:2]
        question.max_units = 103
        assert grade_program(question, rule, {"x": "1"})[0] == 52
        rule["tests"] = []
        question.max_units = 100
        assert grade_program(question, rule, {"x": "1"})[0] == 100
        assert grade_program(question, rule, {"x": "2-1"})[0] == 0


def test_quiet_input_keeps_source_lines_and_normal_prints_in_guest_only(app):
    with app.app_context():
        code = "x = input('第一行：')\ny = input('第二行：')\nprint('结果：' + x + y)"
        quiet = sandbox.run(code, "a\nb\n", ignore_prompts=True)
        assert quiet.status == "ok" and quiet.stdout == "结果：ab\n"
        assert sandbox.run(code, "a\nb\n").stdout == "第一行：第二行：结果：ab\n"
        broken = sandbox.run("x = input('提示')\nif :", "a", ignore_prompts=True)
        assert broken.status == "error" and "line 2" in broken.stderr and "SyntaxError" in broken.stderr
