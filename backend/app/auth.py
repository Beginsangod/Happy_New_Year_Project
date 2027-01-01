import hashlib
import os
import secrets

from fastapi import HTTPException, Request, Response

from app.group_directory import decode_value
from app.redis_client import redis


SESSION_COOKIE = "happy_new_year_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30


def digest_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def create_session(response: Response, pseudo: str) -> str:
    token = secrets.token_urlsafe(32)
    redis.set(f"auth:session:{digest_secret(token)}", pseudo, ex=SESSION_TTL_SECONDS)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=True,
        samesite="none",
        path="/",
    )
    return token


def session_pseudo(request: Request) -> str | None:
    scheme, separator, bearer_token = request.headers.get("authorization", "").partition(" ")
    if separator and scheme.lower() == "bearer":
        pseudo = decode_value(redis.get(f"auth:session:{digest_secret(bearer_token)}"))
        if pseudo:
            return pseudo

    cookie_token = request.cookies.get(SESSION_COOKIE)
    if not cookie_token:
        return None
    return decode_value(redis.get(f"auth:session:{digest_secret(cookie_token)}"))


def require_trusted_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin:
        return
    allowed_origins = {
        os.getenv("FRONTEND_URL", "https://happy-new-year-project-tau.vercel.app").rstrip("/"),
        "https://happy-new-year-project-tau.vercel.app",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    }
    if origin.rstrip("/") not in allowed_origins:
        raise HTTPException(status_code=403, detail="Origine de requête non autorisée.")


def require_session(request: Request, pseudo: str) -> None:
    require_trusted_origin(request)
    if session_pseudo(request) != pseudo:
        raise HTTPException(
            status_code=401,
            detail="Session invalide ou expirée. Reconnecte-toi.",
        )
