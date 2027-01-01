import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from supabase import ClientOptions, create_client

from app.auth import require_session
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
    request: Request,
    file: UploadFile = File(...),
    groupCode: str = Form(...),
    pseudo: str = Form(...),
    challengeId: str = Form(...),
    challengeResult: str = Form("fail"),
    challengeDetail: str = Form(""),
    uploadId: str = Form(""),
):
    require_session(request, pseudo)
    code = groupCode.upper()
    try:
        image_id = str(uuid.UUID(uploadId)) if uploadId else str(uuid.uuid4())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="uploadId invalide") from exc

    group_key = f"group:{code}"
    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hget(group_key, "members")
    pipeline.hget(f"{group_key}:consent", pseudo)
    pipeline.hget(f"{group_key}:uploadIds", image_id)
    exists, members_raw, consent, previous_upload = pipeline.exec()
    if exists == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    if isinstance(members_raw, bytes):
        members_raw = members_raw.decode()
    if pseudo not in (members_raw or "").split(","):
        raise HTTPException(status_code=403, detail="Pseudo non membre du groupe")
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

    if previous_upload:
        if isinstance(previous_upload, bytes):
            previous_upload = previous_upload.decode()
        image_meta = json.loads(previous_upload)
        try:
            signed = get_supabase().storage.from_(BUCKET).create_signed_url(image_meta["path"], 3600)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Erreur URL signée : {exc}") from exc
        signed_url = signed.get("signedURL") if isinstance(signed, dict) else None
        if not signed_url:
            raise HTTPException(status_code=500, detail="Erreur URL signée")
        return UploadResponse(
            imageId=image_id,
            url=signed_url,
            expiresAt=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
            challengeResult=image_meta["challengeResult"],
        )

    content = file.file.read(500 * 1024 + 1)
    if len(content) > 500 * 1024:
        raise HTTPException(status_code=400, detail="Image trop lourde (max 500 Ko)")

    path = f"groups/{code}/{challengeId}/{image_id}.webp"
    supabase = get_supabase()

    try:
        supabase.storage.from_(BUCKET).upload(
            path,
            content,
            file_options={"content-type": "image/webp", "upsert": "true"},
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
    pipeline = redis.pipeline()
    pipeline.hset(f"{group_key}:uploadIds", image_id, json.dumps(image_meta))
    pipeline.rpush(f"{group_key}:images", json.dumps(image_meta))
    pipeline.exec()

    return UploadResponse(
        imageId=image_id,
        url=signed_url,
        expiresAt=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        challengeResult=challengeResult,
    )
