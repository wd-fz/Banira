from flask import current_app
from sqlalchemy import select

from .common import ApiError
from .hwf import PLACEHOLDER, SUBJECTIVE
from .models import Question, db
from .sandbox import run, test_result


def questions_for(version_id):
    return list(
        db.session.scalars(
            select(Question).where(Question.version_id == version_id).order_by(Question.position)
        )
    )


def public_question(question):
    return {
        "id": question.key,
        "type": question.kind,
        "maxScoreUnits": question.max_units,
        **question.public,
    }


def question_from_public(snapshot):
    structure = {key: value for key, value in snapshot.items() if key not in {"id", "type", "maxScoreUnits"}}
    return Question(key=snapshot["id"], kind=snapshot["type"], max_units=snapshot["maxScoreUnits"], public=structure)


def solution(question, rule):
    """The standard answer, in the same shape as a student's answer, or None when there is none."""
    rule = rule or {}
    if question.kind in ("single_choice", "true_false"):
        return rule.get("answer")
    if question.kind == "multiple_choice":
        return rule.get("answers")
    if question.kind in ("fill_blank", "programming"):
        parts = rule.get("blanks") or {}
        return {key: part["accepted"][0] for key, part in parts.items() if part.get("accepted")} or None
    if question.kind == "programming_full" and rule.get("releaseReference"):
        return rule.get("referenceCode")
    return None


def normalize_answers(questions, answers):
    by_id = {question.key: question for question in questions}
    if set(answers) - set(by_id):
        raise ApiError(422, "INVALID_ANSWER", "答卷包含未知题目。")
    limit = current_app.config["MAX_ANSWER_CHARS"]
    result = {}
    for key, value in answers.items():
        question = by_id[key]
        kind = question.kind
        valid = True
        if value is None:
            pass
        elif kind == "single_choice":
            valid = isinstance(value, str) and value in {
                option["id"] for option in question.public["options"]
            }
        elif kind == "multiple_choice":
            options = {option["id"] for option in question.public["options"]}
            valid = (
                isinstance(value, list)
                and len(value) <= len(options)
                and all(isinstance(item, str) and item in options for item in value)
                and len(value) == len(set(value))
            )
            if valid:
                value = sorted(value)
        elif kind == "true_false":
            valid = type(value) is bool
        elif kind in {"fill_blank", "programming"}:
            valid = (
                isinstance(value, dict)
                and set(value) <= {blank["id"] for blank in question.public["blanks"]}
                and all(isinstance(item, str) and len(item) <= limit for item in value.values())
            )
        elif kind in SUBJECTIVE or kind == "programming_full":
            valid = (
                isinstance(value, str) and len(value) <= limit
                and (kind != "programming_full" or "\0" not in value)
            )
        else:
            valid = False
        if not valid:
            raise ApiError(
                422,
                "INVALID_ANSWER",
                "有作答内容不符合题型要求。",
                {
                    "issues": [{"path": f"answers.{key}", "message": "检查答案类型、选项或长度。"}],
                },
            )
        result[key] = value
    return result


def answered(question, value):
    if value is None:
        return False
    if question.kind in {"fill_blank", "programming"}:
        return all(value.get(blank["id"], "").strip() for blank in question.public["blanks"])
    if question.kind == "true_false":
        return True
    if isinstance(value, str):
        return bool(value.strip())
    return bool(value)


def blank_matches(part, given):
    """Whether one filled blank is an accepted answer, under that blank's matching options."""

    def normalized(text):
        result = text.strip() if part.get("trim", True) else text
        if part.get("ignoreSpaces", False):
            result = "".join(result.split())
        return result if part.get("caseSensitive", True) else result.casefold()

    return bool(given.strip()) and normalized(given) in {normalized(text) for text in part["accepted"]}


def assemble(code, value):
    """The student's program: the template with each {{blank}} replaced by what they wrote."""
    return PLACEHOLDER.sub(lambda match: (value or {}).get(match.group(1), ""), code)


def accepted_program_rule(rule, value, adopted):
    """Extend a copy only. Never write student text into an immutable answer key."""
    if not adopted:
        return rule
    return {**rule, "blanks": {
        key: {**part, "accepted": [*part["accepted"], value[key]]} if key in adopted else part
        for key, part in rule["blanks"].items()
    }}


def public_feedback(question, rule, value, detail=None):
    """Whitelist verdict categories. Never include sandbox output or hidden cases."""
    fields = {}
    if rule and question.kind in {"programming", "fill_blank"}:
        rule = accepted_program_rule(rule, value, (detail or {}).get("adoptedBlanks"))
        fields["blankMatches"] = {
            key: blank_matches(part, (value or {}).get(key, "")) for key, part in rule["blanks"].items()
        }
    if detail and detail.get("tests"):
        checks = detail["tests"]
        fields["tests"] = {"passed": sum(1 for check in checks if check.get("passed")), "total": len(checks)}
        # Older fill-in program grades contain a sandbox status but no verdict.
        categories = {"ok": "WA", "error": "RE", "timeout": "TLE", "output_limit": "OLE", "skipped": "SKIPPED"}
        def classify(check):
            if check.get("status") == "skipped":
                return "SKIPPED"
            if check.get("passed"):
                return "AC"
            verdict = check.get("verdict")
            if verdict in {"WA", "CE", "RE", "TLE", "OLE"}:
                return verdict
            return categories.get(check.get("status"), "RE")

        fields["verdicts"] = [classify(check) for check in checks]
    return fields


def proportional_score(max_units, checks):
    """Equal weight per test, rounded once to hundredths of a point, half up."""
    passed = sum(check["passed"] for check in checks)
    return (max_units * passed + len(checks) // 2) // len(checks)


def grade_program(question, rule, value, *, capture=False):
    """Run complete programs. Only questions without tests use blank points."""
    value = value or {}
    blanks = {key: blank_matches(part, value.get(key, "")) for key, part in rule["blanks"].items()}
    tests = rule.get("tests", [])
    results = []
    complete = all(value.get(key, "").strip() for key in rule["blanks"])
    if not tests:
        units = sum(part["scoreUnits"] for key, part in rule["blanks"].items() if blanks[key])
        return units, {"blanks": blanks, "tests": []}
    if complete:
        program = assemble(question.public["code"], value)
        for test in tests:
            outcome = run(program, test.get("input", ""), ignore_prompts=question.public.get("ignoreInputPrompts", False))
            if outcome.status == "unavailable":
                return None, {"blanks": blanks, "tests": [], "unavailable": True}
            results.append(test_result(outcome, test["output"], capture=capture))
    else:
        results = [{"passed": False, "status": "skipped"} for _ in tests]
    return proportional_score(question.max_units, results), {"blanks": blanks, "tests": results}


def grade_answer(question, rule, value):
    kind = question.kind
    if kind in SUBJECTIVE:
        return None
    if kind == "programming":
        return grade_program(question, rule, value)[0]
    if kind not in {"single_choice", "true_false", "multiple_choice", "fill_blank"}:
        raise ValueError("Unexpected question type in stored version")
    if value is None:
        return 0
    if kind in {"single_choice", "true_false"}:
        return question.max_units if value == rule["answer"] else 0
    if kind == "multiple_choice":
        return question.max_units if set(value) == set(rule["answers"]) else 0
    return sum(
        part["scoreUnits"] for key, part in rule["blanks"].items() if blank_matches(part, value.get(key, ""))
    )


def score_summary(submission, questions):
    return {
        "objectiveScoreUnits": submission.objective_units,
        "objectiveMaxUnits": sum(
            question.max_units for question in questions if question.kind not in SUBJECTIVE
        ),
        "totalScoreUnits": submission.total_units,
        "maxScoreUnits": sum(question.max_units for question in questions),
    }
