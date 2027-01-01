import json
import os

from fastapi import APIRouter, HTTPException
from supabase import create_client

from app.redis_client import redis


router = APIRouter()
BUCKET = "quiz"


def get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise HTTPException(status_code=500, detail="Configuration Supabase manquante")
    return create_client(url, key)


@router.get("/api/gallery")
def get_gallery(code: str):
    code = code.upper()
    if redis.exists(f"group:{code}") == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    group = redis.hgetall(f"group:{code}")
    images_raw = redis.lrange(f"group:{code}:images", 0, -1)
    reviews_raw = redis.lrange(f"group:{code}:reviews", 0, -1)

    images = []
    if images_raw:
        supabase = get_supabase()
        for raw in images_raw:
            meta = json.loads(raw)
            try:
                signed = supabase.storage.from_(BUCKET).create_signed_url(meta["path"], 3600)
                meta["url"] = signed.get("signedURL", "")
            except Exception:
                meta["url"] = ""
            images.append(meta)

    images.sort(key=lambda item: item.get("createdAt", ""), reverse=True)
    reviews = [json.loads(raw) for raw in reviews_raw]
    friend_question = redis.hgetall(f"group:{code}:friendQuestion") or {}

    return {
        "groupName": group.get("name", ""),
        "images": images,
        "reviews": reviews,
        "friendQuestion": {
            "author": friend_question.get("author"),
            "question": friend_question.get("question"),
        } if friend_question else None,
    }
