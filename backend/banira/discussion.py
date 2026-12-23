"""Teacher-only, anonymous aggregates for working through an assignment on screen."""

import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from unicodedata import normalize

from sqlalchemy import select

from .models import Answer, AnswerKey, AssignmentStudent, Grade, Question, Submission, User, db
from .scoring import public_feedback

# Short, repeated fill-in errors are useful on screen. Never project a free
# response, a program, a private test, or an identifying string as an example.
CONTACT = re.compile(
    r"(?i)https?://|www\.|@|(?:\d[\s-]*){7,}|(?:姓名|学号|身份证|电话|密码|口令|password|token)\s*[:：=]"
)


def roster_filter(assignment):
    roster = select(AssignmentStudent.student_id).where(AssignmentStudent.assignment_id == assignment.id)
    names = db.session.execute(select(User.display_name, User.username).where(
        User.id.in_(roster) | (User.id == assignment.owner_id),
    ))
    words = {word.strip() for row in names for word in row if word.strip()}
    # Literal names only. Longer overlaps must be consumed before shorter names.
    pattern = re.compile("|".join(re.escape(word) for word in sorted(words, key=len, reverse=True)), re.I)

    def clean(text):
        return pattern.sub("［已隐去］", text) if text else text

    return clean


def choices(question, rule):
    public = question.public
    if question.kind == "true_false":
        return {True: ("正确", "plain", rule.get("answer") is True),
                False: ("错误", "plain", rule.get("answer") is False)}
    correct = rule.get("answers") or [rule.get("answer")]
    return {
        option["id"]: (option["text"], option.get("textFormat", public.get("contentFormat", "plain")),
                       option["id"] in correct)
        for option in public.get("options", [])
    }


def blank_summary(blank, index, errors, clean):
    label = clean((blank.get("label") or "").strip()) or f"第 {index} 空"
    top = [{"text": value, "count": frequency}
           for value, frequency in errors.most_common() if value and frequency >= 2][:5]
    return {"label": label, "wrong": top, "empty": errors[""],
            "other": sum(errors.values()) - errors[""] - sum(item["count"] for item in top)}


def discussion_rows(assignment, included):
    clean = roster_filter(assignment)
    questions = db.session.execute(
        select(Question, AnswerKey.rule)
        .outerjoin(AnswerKey, AnswerKey.question_id == Question.id)
        .where(Question.version_id == assignment.version_id).order_by(Question.position)
    ).all()
    tasks = {q.id: (q, rule or {}) for q, rule in questions}
    selected, wrong, verdicts = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    graded, points, missing, submitted = Counter(), Counter(), Counter(), Counter()
    rows = db.session.execute(
        select(Answer.question_id, Answer.value, Grade.units, Grade.detail)
        .join(Submission, Submission.id == Answer.submission_id)
        .join(Grade, Grade.answer_id == Answer.id)
        .where(*included).execution_options(yield_per=200)
    )
    for key, value, units, detail in rows:
        if key not in tasks:
            continue
        question, rule = tasks[key]
        submitted[key] += 1
        if units is not None:
            graded[key] += 1
            points[key] += units
        if value is None or (not isinstance(value, bool) and not value):
            missing[key] += 1
        if question.kind in {"true_false", "single_choice", "multiple_choice"}:
            selected[key].update(value if isinstance(value, list) else [value])
        if question.kind in {"fill_blank", "programming", "programming_full"}:
            feedback = public_feedback(question, rule, value, detail)
            if question.kind == "fill_blank":
                for blank, matched in feedback.get("blankMatches", {}).items():
                    if matched:
                        continue
                    text = (value or {}).get(blank, "").strip()
                    if len(text) > 64 or CONTACT.search(normalize("NFKC", text)) or clean(text) != text:
                        text = None
                    wrong[key, blank][text] += 1
            else:
                # Count a student once per category even if several tests fail
                # in the same way. A partial pass should not count as an AC.
                categories = set(feedback.get("verdicts", []))
                if len(categories) > 1:
                    categories.discard("AC")
                    categories.discard("SKIPPED")
                if categories:
                    verdicts[key].update(categories)
                elif value and units is not None:
                    verdicts[key]["NO_TESTS"] += 1
    result = []
    for question, rule in questions:
        key, public = question.id, question.public
        maximum = graded[key] * question.max_units
        rate = (Decimal(points[key]) * 100 / maximum).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if maximum else None
        result.append({
            "number": question.position + 1, "type": question.kind,
            "content": clean(public["content"]), "contentFormat": public.get("contentFormat", "plain"),
            "code": clean(public.get("code") or public.get("starterCode")),
            "explanation": clean(question.explanation), "explanationFormat": question.explanation_format or "plain",
            "submitted": submitted[key], "graded": graded[key], "empty": missing[key],
            "rate": float(rate) if rate is not None else None,
            "choices": [
                {"text": clean(text), "format": fmt, "correct": correct, "count": selected[key][option]}
                for option, (text, fmt, correct) in choices(question, rule or {}).items()
            ],
            "blanks": [blank_summary(blank, index, wrong[key, blank["id"]], clean)
                       for index, blank in enumerate(public.get("blanks", []), 1)] if question.kind == "fill_blank" else [],
            "verdicts": [{"category": name, "count": value} for name, value in sorted(verdicts[key].items())],
        })
    return sorted(result, key=lambda item: item["rate"] if item["rate"] is not None else 101)
