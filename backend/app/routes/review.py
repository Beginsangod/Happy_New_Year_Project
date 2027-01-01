import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.redis_client import redis


router = APIRouter()


class ReviewRequest(BaseModel):
    groupCode: str = Field(..., min_length=6, max_length=6)
    pseudo: str = Field(..., min_length=2, max_length=20)
    review: str = Field(..., min_length=1, max_length=500)
    imageId: str = ""


class ReviewResponse(BaseModel):
    reviewId: str
    createdAt: str


@router.post("/api/review", response_model=ReviewResponse)
def submit_review(payload: ReviewRequest):
    code = payload.groupCode.upper()
    if redis.exists(f"group:{code}") == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    if payload.imageId:
        images_raw = redis.lrange(f"group:{code}:images", 0, -1)
        image_exists = any(
            json.loads(raw).get("imageId") == payload.imageId
            for raw in images_raw
        )
        if not image_exists:
            raise HTTPException(status_code=404, detail="Image introuvable")

    reviews_raw = redis.lrange(f"group:{code}:reviews", 0, -1)
    count = sum(
        1
        for raw in reviews_raw
        if json.loads(raw).get("pseudo") == payload.pseudo
    )
    if count >= 5:
        raise HTTPException(status_code=429, detail="Limite de 5 avis atteinte")

    review_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    redis.rpush(f"group:{code}:reviews", json.dumps({
        "reviewId": review_id,
        "pseudo": payload.pseudo,
        "review": payload.review,
        "imageId": payload.imageId,
        "createdAt": created_at,
    }))
    return ReviewResponse(reviewId=review_id, createdAt=created_at)
