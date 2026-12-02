from flask import current_app
from sqlalchemy import select

from .common import ApiError
from .hwf import SUBJECTIVE
from .models import Question, db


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
        elif kind == "fill_blank":
            valid = (
                isinstance(value, dict)
                and set(value) <= {blank["id"] for blank in question.public["blanks"]}
                and all(isinstance(item, str) and len(item) <= limit for item in value.values())
            )
        elif kind in SUBJECTIVE:
            valid = isinstance(value, str) and len(value) <= limit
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
    if question.kind == "fill_blank":
        return all(value.get(blank["id"], "").strip() for blank in question.public["blanks"])
    if question.kind == "true_false":
        return True
    if isinstance(value, str):
        return bool(value.strip())
    return bool(value)


def grade_answer(question, rule, value):
    kind = question.kind
    if kind in SUBJECTIVE:
        return None
    if kind not in {"single_choice", "true_false", "multiple_choice", "fill_blank"}:
        raise ValueError("Unexpected question type in stored version")
    if value is None:
        return 0
    if kind in {"single_choice", "true_false"}:
        return question.max_units if value == rule["answer"] else 0
    if kind == "multiple_choice":
        return question.max_units if set(value) == set(rule["answers"]) else 0
    score = 0
    for key, part in rule["blanks"].items():
        if key not in value or not value[key].strip():
            continue

        def normalized(text):
            result = text.strip() if part.get("trim", True) else text
            return result if part.get("caseSensitive", True) else result.casefold()

        if normalized(value[key]) in {normalized(text) for text in part["accepted"]}:
            score += part["scoreUnits"]
    return score


def score_summary(submission, questions):
    return {
        "objectiveScoreUnits": submission.objective_units,
        "objectiveMaxUnits": sum(
            question.max_units for question in questions if question.kind not in SUBJECTIVE
        ),
        "totalScoreUnits": submission.total_units,
        "maxScoreUnits": sum(question.max_units for question in questions),
    }
