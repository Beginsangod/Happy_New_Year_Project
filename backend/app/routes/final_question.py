import json
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.group_questions import load_group_questions
from app.auth import require_session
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
def submit_final_question(payload: FinalQuestionRequest, request: Request):
    require_session(request, payload.pseudo)
    code = payload.groupCode.upper()
    group_key = f"group:{code}"
    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hget(group_key, "members")
    exists, members_raw = pipeline.exec()
    if exists == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")
    if isinstance(members_raw, bytes):
        members_raw = members_raw.decode()
    if payload.pseudo not in (members_raw or "").split(","):
        raise HTTPException(status_code=403, detail="Pseudo non membre du groupe")

    question_id = str(uuid.uuid4())
    question = {
        "questionId": question_id,
        "author": payload.pseudo,
        "question": payload.question,
        "answer": payload.answer,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    pipeline = redis.pipeline()
    pipeline.rpush(f"group:{code}:friendQuestions", json.dumps(question))
    pipeline.hset(f"group:{code}:friendQuestionAnswers", question_id, payload.answer)
    pipeline.hsetnx(f"group:{code}:friendQuestionBonuses", payload.pseudo, "1")
    results = pipeline.exec()
    points = 4 if int(results[2]) == 1 else 0
    if points:
        redis.zincrby(f"group:{code}:scores", points, payload.pseudo)

    base_url = os.getenv("FRONTEND_URL", "https://happy-new-year-project-tau.vercel.app").rstrip("/")
    return FinalQuestionResponse(
        questionId=question_id,
        shareLink=f"{base_url}/?ref={code}",
        points=points,
    )
