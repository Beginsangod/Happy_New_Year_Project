import json
import logging
import os
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Query, Request
from supabase import ClientOptions, create_client

from app.auth import require_session
from app.group_questions import decode_value, normalize_group_questions
from app.redis_client import redis
from app.review_counts import ensure_review_count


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
    pseudo: str,
    request: Request,
    offset: int = Query(0, ge=0),
    limit: int = Query(12, ge=1, le=24),
    reviews_offset: int = Query(0, ge=0, alias="reviewsOffset"),
    reviews_limit: int = Query(50, ge=0, le=100, alias="reviewsLimit"),
    questions_offset: int = Query(0, ge=0, alias="questionsOffset"),
    questions_limit: int = Query(10, ge=0, le=25, alias="questionsLimit"),
):
    require_session(request, pseudo)
    code = code.upper()
    group_key = f"group:{code}"
    image_start = -(offset + limit)
    image_end = -offset - 1
    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hgetall(group_key)
    pipeline.lrange(f"{group_key}:images", image_start, image_end)
    pipeline.llen(f"{group_key}:images")
    if reviews_limit:
        pipeline.lrange(f"{group_key}:reviews", reviews_offset, reviews_offset + reviews_limit - 1)
    else:
        pipeline.hget(group_key, "name")
    pipeline.llen(f"{group_key}:reviews")
    if questions_limit:
        pipeline.lrange(
            f"{group_key}:friendQuestions",
            questions_offset,
            questions_offset + questions_limit - 1,
        )
    else:
        pipeline.hget(group_key, "name")
    pipeline.llen(f"{group_key}:friendQuestions")
    pipeline.hgetall(f"{group_key}:friendQuestion")
    pipeline.hget(f"{group_key}:reviewCounts", pseudo)
    (
        exists,
        group,
        images_raw,
        total_images,
        reviews_raw,
        total_reviews,
        questions_raw,
        total_questions,
        legacy_question_raw,
        stored_review_count,
    ) = pipeline.exec()
    if exists == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    members_raw = decode_value(group.get("members", "")) or ""
    members = list(dict.fromkeys(member for member in members_raw.split(",") if member))
    if pseudo not in members:
        raise HTTPException(status_code=403, detail="Pseudo non membre du groupe")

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
    reviews = [] if not reviews_limit else [
        review for review in (json.loads(raw) for raw in reviews_raw)
        if not review.get("imageId")
    ]
    if total_questions and questions_limit:
        friend_questions = normalize_group_questions(questions_raw, {})
    elif not total_questions and questions_offset == 0 and questions_limit:
        friend_questions = normalize_group_questions([], legacy_question_raw)
    else:
        friend_questions = []
    questions_total = total_questions or len(
        normalize_group_questions([], legacy_question_raw)
    )

    if friend_questions and members:
        for question in friend_questions:
            question["responses"] = []
        for batch_start in range(0, len(members), 50):
            member_batch = members[batch_start:batch_start + 50]
            answers_pipeline = redis.pipeline()
            for member in member_batch:
                answers_pipeline.hgetall(f"{group_key}:answers:{member}")
            answers_by_member = answers_pipeline.exec()
            for member, answers in zip(member_batch, answers_by_member):
                decoded_answers = {
                    decode_value(key): decode_value(value)
                    for key, value in (answers or {}).items()
                }
                for question in friend_questions:
                    answer = decoded_answers.get(f"group_{question['questionId']}")
                    if answer is not None and str(answer).strip():
                        question["responses"].append({
                            "pseudo": member,
                            "answer": str(answer).strip(),
                        })
    friend_question = friend_questions[-1] if friend_questions else None
    my_review_count = ensure_review_count(group_key, pseudo, stored_review_count)

    return {
        "groupName": group.get("name", ""),
        "images": images,
        "imagesTotal": total_images,
        "nextOffset": offset + len(images),
        "hasMore": offset + len(images) < total_images,
        "reviews": reviews,
        "reviewsTotal": total_reviews,
        "nextReviewsOffset": reviews_offset + (len(reviews_raw) if reviews_limit else 0),
        "hasMoreReviews": (
            reviews_offset + (len(reviews_raw) if reviews_limit else 0) < total_reviews
        ),
        "myReviewCount": my_review_count,
        "friendQuestion": {
            "author": friend_question["author"],
            "question": friend_question["question"],
        } if friend_question else None,
        "friendQuestions": [
            {
                "questionId": item["questionId"],
                "author": item["author"],
                "question": item["question"],
                "responses": item.get("responses", []),
            }
            for item in friend_questions
        ],
        "friendQuestionsTotal": questions_total,
        "nextQuestionOffset": questions_offset + len(friend_questions),
        "hasMoreFriendQuestions": questions_offset + len(friend_questions) < questions_total,
    }
