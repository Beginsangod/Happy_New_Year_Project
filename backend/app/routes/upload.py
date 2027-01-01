import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from supabase import ClientOptions, create_client

from app.redis_client import redis


router = APIRouter()
BUCKET = "quiz"


@lru_cache(maxsize=1)
def get_supabase():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise HTTPException(status_code=500, detail="Configuration Supabase manquante")
    return create_client(url, key, options=ClientOptions(storage_client_timeout=10))


class UploadResponse(BaseModel):
    imageId: str
    url: str
    expiresAt: str
    challengeResult: str


@router.post("/api/upload", response_model=UploadResponse)
def upload_image(
    file: UploadFile = File(...),
    groupCode: str = Form(...),
    pseudo: str = Form(...),
    challengeId: str = Form(...),
    challengeResult: str = Form("fail"),
    challengeDetail: str = Form(""),
):
    code = groupCode.upper()
    group_key = f"group:{code}"
    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hget(f"{group_key}:consent", pseudo)
    exists, consent = pipeline.exec()
    if exists == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    if isinstance(consent, bytes):
        consent = consent.decode()
    if consent != "true":
        raise HTTPException(status_code=403, detail="Consentement requis pour uploader")

    if challengeId not in ("meme", "sticker", "gesture", "object"):
        raise HTTPException(status_code=400, detail="challengeId invalide")
    if challengeResult not in ("success", "fail", "unanalyzed"):
        raise HTTPException(status_code=400, detail="challengeResult invalide")
    if file.content_type not in ("image/webp", "image/jpeg", "image/png"):
        raise HTTPException(status_code=400, detail="Type d'image non supporté")

    content = file.file.read(500 * 1024 + 1)
    if len(content) > 500 * 1024:
        raise HTTPException(status_code=400, detail="Image trop lourde (max 500 Ko)")

    image_id = str(uuid.uuid4())
    path = f"groups/{code}/{challengeId}/{image_id}.webp"
    supabase = get_supabase()

    try:
        supabase.storage.from_(BUCKET).upload(
            path,
            content,
            file_options={"content-type": "image/webp"},
        )
        signed = supabase.storage.from_(BUCKET).create_signed_url(path, 3600)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur stockage image : {exc}") from exc

    signed_url = signed.get("signedURL") if isinstance(signed, dict) else None
    if not signed_url:
        raise HTTPException(status_code=500, detail="Erreur URL signée")

    created_at = datetime.now(timezone.utc).isoformat()
    image_meta = {
        "imageId": image_id,
        "pseudo": pseudo,
        "challengeId": challengeId,
        "path": path,
        "challengeResult": challengeResult,
        "challengeDetail": challengeDetail,
        "createdAt": created_at,
    }
    redis.rpush(f"{group_key}:images", json.dumps(image_meta))

    return UploadResponse(
        imageId=image_id,
        url=signed_url,
        expiresAt=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        challengeResult=challengeResult,
    )
