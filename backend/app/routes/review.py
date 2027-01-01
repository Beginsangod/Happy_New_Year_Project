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
    group_key = f"group:{code}"
    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    if payload.imageId:
        pipeline.lrange(f"{group_key}:images", 0, -1)
    pipeline.lrange(f"{group_key}:reviews", 0, -1)
    results = pipeline.exec()
    if results[0] == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    result_index = 1
    if payload.imageId:
        images_raw = results[result_index]
        result_index += 1
        image_exists = any(
            json.loads(raw).get("imageId") == payload.imageId
            for raw in images_raw
        )
        if not image_exists:
            raise HTTPException(status_code=404, detail="Image introuvable")

    reviews_raw = results[result_index]
    count = sum(
        1
        for raw in reviews_raw
        if json.loads(raw).get("pseudo") == payload.pseudo
    )
    if count >= 5:
        raise HTTPException(status_code=429, detail="Limite de 5 avis atteinte")

    review_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    redis.rpush(f"{group_key}:reviews", json.dumps({
        "reviewId": review_id,
        "pseudo": payload.pseudo,
        "review": payload.review,
        "imageId": payload.imageId,
        "createdAt": created_at,
    }))
    return ReviewResponse(reviewId=review_id, createdAt=created_at)
