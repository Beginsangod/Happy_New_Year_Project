import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import require_session
from app.redis_client import redis
from app.review_counts import ensure_review_count


router = APIRouter()


class ReviewRequest(BaseModel):
    groupCode: str = Field(..., min_length=6, max_length=6)
    pseudo: str = Field(..., min_length=2, max_length=20)
    review: str = Field(..., min_length=1, max_length=500)


class ReviewResponse(BaseModel):
    reviewId: str
    createdAt: str


@router.post("/api/review", response_model=ReviewResponse)
def submit_review(payload: ReviewRequest, request: Request):
    require_session(request, payload.pseudo)
    code = payload.groupCode.upper()
    group_key = f"group:{code}"
    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hget(group_key, "members")
    pipeline.hget(f"{group_key}:reviewCounts", payload.pseudo)
    exists, members_raw, stored_count = pipeline.exec()
    if exists == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")
    if isinstance(members_raw, bytes):
        members_raw = members_raw.decode()
    if payload.pseudo not in (members_raw or "").split(","):
        raise HTTPException(status_code=403, detail="Pseudo non membre du groupe")

    review_count = ensure_review_count(group_key, payload.pseudo, stored_count)
    if review_count >= 5:
        raise HTTPException(status_code=429, detail="Limite de 5 avis atteinte")

    review_count = int(redis.hincrby(f"{group_key}:reviewCounts", payload.pseudo, 1))
    if review_count > 5:
        redis.hincrby(f"{group_key}:reviewCounts", payload.pseudo, -1)
        raise HTTPException(status_code=429, detail="Limite de 5 avis atteinte")

    review_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    try:
        redis.rpush(f"{group_key}:reviews", json.dumps({
            "reviewId": review_id,
            "pseudo": payload.pseudo,
            "review": payload.review,
            "imageId": "",
            "createdAt": created_at,
        }))
    except Exception:
        redis.hincrby(f"{group_key}:reviewCounts", payload.pseudo, -1)
        raise
    return ReviewResponse(reviewId=review_id, createdAt=created_at)
