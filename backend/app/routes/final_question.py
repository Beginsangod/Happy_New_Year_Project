import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.redis_client import redis


router = APIRouter()


class FinalQuestionRequest(BaseModel):
    groupCode: str = Field(..., min_length=6, max_length=6)
    pseudo: str = Field(..., min_length=2, max_length=20)
    question: str = Field(..., min_length=10, max_length=200)
    answer: str = Field("", max_length=200)


class FinalQuestionResponse(BaseModel):
    questionId: str
    shareLink: str
    points: int


@router.post("/api/final-question", response_model=FinalQuestionResponse)
def submit_final_question(payload: FinalQuestionRequest):
    code = payload.groupCode.upper()
    if redis.exists(f"group:{code}") == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    existing = redis.hget(f"group:{code}:friendQuestion", "question")
    if isinstance(existing, bytes):
        existing = existing.decode()
    if existing:
        raise HTTPException(status_code=409, detail="Question bonus déjà enregistrée")

    question_id = str(uuid.uuid4())
    redis.hset(f"group:{code}:friendQuestion", values={
        "questionId": question_id,
        "author": payload.pseudo,
        "question": payload.question,
        "answer": payload.answer,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    })
    redis.zincrby(f"group:{code}:scores", 4, payload.pseudo)

    base_url = os.getenv("FRONTEND_URL", "https://happy-new-year-project-tau.vercel.app").rstrip("/")
    return FinalQuestionResponse(
        questionId=question_id,
        shareLink=f"{base_url}/?ref={code}",
        points=4,
    )
