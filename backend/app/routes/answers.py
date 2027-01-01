import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.redis_client import redis

router = APIRouter()

# Chargement de questions.json une seule fois au démarrage
QUESTIONS_PATH = Path(__file__).parent.parent / "data" / "questions.json"
with open(QUESTIONS_PATH, encoding="utf-8") as f:
    QUESTIONS_DATA = json.load(f)

# Index {question_id: question_obj}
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
    answer: int = Field(..., ge=0, le=3)
    level: str

class AnswerResponse(BaseModel):
    correct: bool
    correctAnswer: int
    explanation: str
    score: int

@router.post("/api/answers", response_model=AnswerResponse)
def submit_answer(payload: AnswerRequest):
    code = payload.groupCode.upper()

    # 1. Vérifier que le groupe existe
    if redis.exists(f"group:{code}") == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    # 2. Vérifier que la question existe
    question_id = payload.questionId
    if "_" not in question_id:
        level_prefix = "facile" if payload.level.lower() == "facile" else "medium"
        question_id = f"{level_prefix}_{question_id}"
    question = QUESTIONS_INDEX.get(question_id)
    if not question:
        raise HTTPException(status_code=404, detail="Question introuvable")

    # 3. Vérifier que le pseudo est membre du groupe
    members_raw = redis.hget(f"group:{code}", "members") or ""
    if isinstance(members_raw, bytes):
        members_raw = members_raw.decode()
    members = [m for m in members_raw.split(",") if m]
    if payload.pseudo not in members:
        raise HTTPException(status_code=403, detail="Pseudo non membre du groupe")

    # 4. Vérifier si déjà répondu (une seule tentative)
    answers_key = f"group:{code}:answers:{payload.pseudo}"
    existing = redis.hget(answers_key, question_id)
    if existing is not None:
        # Déjà répondu : on renvoie la réponse précédente sans recalculer
        if isinstance(existing, bytes):
            existing = existing.decode()
        correct = int(existing) == question["answer"]
        score = int(redis.zscore(f"group:{code}:scores", payload.pseudo) or 0)
        return AnswerResponse(
            correct=correct,
            correctAnswer=question["answer"],
            explanation=question.get("explanation", question["proposition"][question["answer"]]),
            score=score,
        )

    # 5. Calculer la réponse
    correct = payload.answer == question["answer"]

    # 6. Enregistrer la réponse
    redis.hset(answers_key, question_id, str(payload.answer))

    # 7. Mettre à jour le score (ZSET)
    scores_key = f"group:{code}:scores"
    if correct:
        redis.zincrby(scores_key, 1, payload.pseudo)
    else:
        # S'assurer que le pseudo existe dans le ZSET même avec 0
        if redis.zscore(scores_key, payload.pseudo) is None:
            redis.zadd(scores_key, {payload.pseudo: 0})

    # 8. Récupérer le score actuel
    score = int(redis.zscore(scores_key, payload.pseudo) or 0)

    return AnswerResponse(
        correct=correct,
        correctAnswer=question["answer"],
        explanation=question.get("explanation", question["proposition"][question["answer"]]),
        score=score,
    )