import json
from typing import Any

from app.redis_client import redis


def decode_value(value: Any) -> Any:
    return value.decode() if isinstance(value, bytes) else value


def normalize_group_questions(
    questions_raw: list[Any],
    legacy_question_raw: dict[str, Any],
) -> list[dict[str, str]]:
    questions = [
        json.loads(decode_value(raw))
        for raw in questions_raw
    ]
    legacy_question = {
        key: decode_value(value)
        for key, value in legacy_question_raw.items()
    }
    if legacy_question.get("questionId") and legacy_question.get("question"):
        known_ids = {question.get("questionId") for question in questions}
        if legacy_question["questionId"] not in known_ids:
            questions.append(legacy_question)

    return [
        {
            "questionId": str(question["questionId"]),
            "author": str(question.get("author", "")),
            "question": str(question["question"]),
            "answer": str(question.get("answer", "")),
        }
        for question in questions
        if question.get("questionId") and question.get("question")
    ]


def load_group_questions(code: str) -> list[dict[str, str]]:
    pipeline = redis.pipeline()
    pipeline.lrange(f"group:{code}:friendQuestions", 0, -1)
    pipeline.hgetall(f"group:{code}:friendQuestion")
    questions_raw, legacy_question_raw = pipeline.exec()
    return normalize_group_questions(questions_raw, legacy_question_raw)
