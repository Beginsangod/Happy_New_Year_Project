import hmac
import json
import os

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.group_directory import decode_value, iter_group_codes
from app.redis_client import redis


router = APIRouter()


class AdminReview(BaseModel):
    reviewId: str
    groupCode: str
    groupName: str
    pseudo: str
    review: str
    imageId: str = ""
    createdAt: str


class AdminStatsResponse(BaseModel):
    totalUsers: int
    totalGroups: int
    totalReviews: int
    reviews: list[AdminReview]


@router.get("/api/admin/stats", response_model=AdminStatsResponse)
def get_admin_stats(authorization: str | None = Header(default=None)):
    admin_token = os.getenv("ADMIN_TOKEN")
    if not admin_token:
        raise HTTPException(status_code=503, detail="Administration non configurée")
    scheme, separator, supplied_token = (authorization or "").partition(" ")
    if (
        not separator
        or scheme.lower() != "bearer"
        or not hmac.compare_digest(supplied_token, admin_token)
    ):
        raise HTTPException(
            status_code=401,
            detail="Accès administrateur non autorisé",
            headers={"WWW-Authenticate": "Bearer"},
        )

    group_codes = list(iter_group_codes())
    unique_users = set()
    reviews = []
    total_groups = 0

    for offset in range(0, len(group_codes), 50):
        batch = group_codes[offset:offset + 50]
        pipeline = redis.pipeline()
        for code in batch:
            group_key = f"group:{code}"
            pipeline.hgetall(group_key)
            pipeline.lrange(f"{group_key}:reviews", 0, -1)
        results = pipeline.exec()

        for index, code in enumerate(batch):
            group = results[index * 2]
            group_reviews = results[index * 2 + 1]
            if not group:
                continue
            total_groups += 1
            members = decode_value(group.get("members", "")) or ""
            unique_users.update(member for member in members.split(",") if member)
            group_name = decode_value(group.get("name", "")) or ""
            for raw_review in group_reviews:
                review = json.loads(decode_value(raw_review))
                reviews.append(AdminReview(
                    reviewId=review.get("reviewId", ""),
                    groupCode=code,
                    groupName=group_name,
                    pseudo=review.get("pseudo", ""),
                    review=review.get("review", ""),
                    imageId=review.get("imageId", ""),
                    createdAt=review.get("createdAt", ""),
                ))

    reviews.sort(key=lambda review: review.createdAt, reverse=True)
    return AdminStatsResponse(
        totalUsers=len(unique_users),
        totalGroups=total_groups,
        totalReviews=len(reviews),
        reviews=reviews,
    )
