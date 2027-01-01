import json
import logging
import os
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Query
from supabase import ClientOptions, create_client

from app.group_questions import normalize_group_questions
from app.redis_client import redis


router = APIRouter()
BUCKET = "quiz"
logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise HTTPException(status_code=500, detail="Configuration Supabase manquante")
    return create_client(url, key, options=ClientOptions(storage_client_timeout=10))


@router.get("/api/gallery")
def get_gallery(
    code: str,
    offset: int = Query(0, ge=0),
    limit: int | None = Query(None, ge=1, le=24),
):
    code = code.upper()
    group_key = f"group:{code}"
    image_start = -(offset + limit) if limit is not None else 0
    image_end = -offset - 1 if limit is not None else -1
    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hgetall(group_key)
    pipeline.lrange(f"{group_key}:images", image_start, image_end)
    pipeline.llen(f"{group_key}:images")
    pipeline.lrange(f"{group_key}:reviews", 0, -1)
    pipeline.lrange(f"{group_key}:friendQuestions", 0, -1)
    pipeline.hgetall(f"{group_key}:friendQuestion")
    exists, group, images_raw, total_images, reviews_raw, questions_raw, legacy_question_raw = pipeline.exec()
    if exists == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    images = []
    if images_raw:
        supabase = get_supabase()
        valid_images = []
        image_paths = []
        for raw in images_raw:
            meta = json.loads(raw)
            meta["url"] = ""
            images.append(meta)
            if isinstance(meta.get("path"), str) and meta["path"]:
                valid_images.append(meta)
                image_paths.append(meta["path"])

        if image_paths:
            try:
                signed_urls = supabase.storage.from_(BUCKET).create_signed_urls(image_paths, 3600)
                for meta, signed in zip(valid_images, signed_urls):
                    meta["url"] = signed.get("signedURL", "")
            except Exception:
                logger.exception("Could not sign one or more gallery image URLs")

    images.sort(key=lambda item: item.get("createdAt", ""), reverse=True)
    reviews = [
        review for review in (json.loads(raw) for raw in reviews_raw)
        if not review.get("imageId")
    ]
    friend_questions = normalize_group_questions(questions_raw, legacy_question_raw)
    friend_question = friend_questions[-1] if friend_questions else None

    return {
        "groupName": group.get("name", ""),
        "images": images,
        "imagesTotal": total_images,
        "nextOffset": offset + len(images),
        "hasMore": limit is not None and offset + len(images) < total_images,
        "reviews": reviews,
        "friendQuestion": {
            "author": friend_question["author"],
            "question": friend_question["question"],
        } if friend_question else None,
        "friendQuestions": [
            {"questionId": item["questionId"], "author": item["author"], "question": item["question"]}
            for item in friend_questions
        ],
    }
