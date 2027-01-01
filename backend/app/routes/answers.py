import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.group_questions import normalize_group_questions
from app.auth import require_session
from app.redis_client import redis


router = APIRouter()

QUESTIONS_PATH = Path(__file__).parent.parent / "data" / "questions.json"
with open(QUESTIONS_PATH, encoding="utf-8") as questions_file:
    QUESTIONS_DATA = json.load(questions_file)

QUESTIONS_INDEX = {}
for level_name, questions in QUESTIONS_DATA["Questions"]["level"].items():
    for question_key, question in questions.items():
        normalized_level = "facile" if level_name.lower() == "facile" else "medium"
        question_id = f"{normalized_level}_{question_key}"
        QUESTIONS_INDEX[question_id] = {
            **question,
            "level": normalized_level,
            "questionId": question_id,
        }
        QUESTIONS_INDEX[question_key] = QUESTIONS_INDEX[question_id]


class AnswerRequest(BaseModel):
    groupCode: str = Field(..., min_length=6, max_length=6)
    pseudo: str = Field(..., min_length=2, max_length=20)
    questionId: str
    answer: int | None = Field(None, ge=0, le=3)
    answerText: str | None = Field(None, max_length=200)
    level: str


class AnswerResponse(BaseModel):
    correct: bool | None
    correctAnswer: int | str
    explanation: str
    score: int


def decode_value(value):
    return value.decode() if isinstance(value, bytes) else value


@router.post("/api/answers", response_model=AnswerResponse)
def submit_answer(payload: AnswerRequest, request: Request):
    require_session(request, payload.pseudo)
    code = payload.groupCode.upper()
    question_id = payload.questionId
    is_group_question = question_id.startswith("group_")
    group_key = f"group:{code}"
    answers_key = f"{group_key}:answers:{payload.pseudo}"
    scores_key = f"{group_key}:scores"

    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hget(group_key, "members")
    pipeline.hget(answers_key, question_id)
    pipeline.zscore(scores_key, payload.pseudo)
    if is_group_question:
        pipeline.hget(f"{group_key}:friendQuestionAnswers", question_id[len("group_"):])
    results = pipeline.exec()

    if results[0] == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    members_raw = decode_value(results[1]) or ""
    members = [member for member in members_raw.split(",") if member]
    if payload.pseudo not in members:
        raise HTTPException(status_code=403, detail="Pseudo non membre du groupe")

    if is_group_question:
        expected_answer_raw = decode_value(results[4])
        if expected_answer_raw is not None:
            expected_answer = str(expected_answer_raw).strip()
        else:
            legacy_pipeline = redis.pipeline()
            legacy_pipeline.lrange(f"{group_key}:friendQuestions", 0, -1)
            legacy_pipeline.hgetall(f"{group_key}:friendQuestion")
            group_questions_raw, legacy_question_raw = legacy_pipeline.exec()
            group_questions = normalize_group_questions(group_questions_raw, legacy_question_raw)
            question = next(
                (item for item in group_questions if f"group_{item['questionId']}" == question_id),
                None,
            )
            if question is not None:
                expected_answer = question["answer"].strip()
                redis.hset(
                    f"{group_key}:friendQuestionAnswers",
                    question["questionId"],
                    expected_answer,
                )
            else:
                raise HTTPException(status_code=404, detail="Question introuvable")
        submitted_answer = (payload.answerText or "").strip()
        correct = (
            submitted_answer.casefold() == expected_answer.casefold()
            if expected_answer
            else None
        )
        correct_answer: int | str = expected_answer
        explanation = (
            f"Réponse attendue : {expected_answer}"
            if expected_answer
            else "Cette question n’a pas de réponse attendue."
        )
        stored_answer = submitted_answer
    else:
        normalized_id = question_id
        if "_" not in normalized_id:
            level_prefix = "facile" if payload.level.lower() == "facile" else "medium"
            normalized_id = f"{level_prefix}_{normalized_id}"
        question = QUESTIONS_INDEX.get(normalized_id)
        if question is None:
            raise HTTPException(status_code=404, detail="Question introuvable")
        if payload.answer is None:
            raise HTTPException(status_code=422, detail="Une réponse est requise")
        correct = payload.answer == question["answer"]
        correct_answer = question["answer"]
        explanation = question.get(
            "explanation",
            question["proposition"][question["answer"]],
        )
        stored_answer = str(payload.answer)

    existing = decode_value(results[2])
    current_score = int(float(results[3] or 0))
    if existing is not None:
        if is_group_question and expected_answer:
            correct = str(existing).strip().casefold() == expected_answer.casefold()
        elif not is_group_question:
            correct = int(existing) == correct_answer
        return AnswerResponse(
            correct=correct,
            correctAnswer=correct_answer,
            explanation=explanation,
            score=current_score,
        )

    write_pipeline = redis.pipeline()
    write_pipeline.hset(answers_key, question_id, stored_answer)
    if correct:
        write_pipeline.zincrby(scores_key, 1, payload.pseudo)
    elif results[3] is None:
        write_pipeline.zadd(scores_key, {payload.pseudo: 0})
    write_results = write_pipeline.exec()
    score = int(float(write_results[1])) if correct else current_score

    return AnswerResponse(
        correct=correct,
        correctAnswer=correct_answer,
        explanation=explanation,
        score=score,
    )
