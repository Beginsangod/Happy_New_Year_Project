import hmac
import json
import secrets
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.auth import create_session, digest_secret, session_pseudo
from app.group_directory import decode_value, group_codes_for_pseudo
from app.redis_client import redis
from app.routes.answers import QUESTIONS_INDEX


router = APIRouter()
LEGACY_CHALLENGE_TTL_SECONDS = 600
LEGACY_CHALLENGE_LIMIT = 3
LEGACY_CHALLENGE_WINDOW_SECONDS = 900


class PseudoRequest(BaseModel):
    pseudo: str = Field(..., min_length=2, max_length=20)


class RecoveryLoginRequest(PseudoRequest):
    recoveryCode: str = Field(..., min_length=8, max_length=64)


class LegacyVerifyRequest(PseudoRequest):
    challengeId: str
    answerIndex: int = Field(..., ge=0, le=3)


class SessionResponse(BaseModel):
    pseudo: str


class AuthenticatedResponse(SessionResponse):
    sessionToken: str


class RecoveryResponse(AuthenticatedResponse):
    recoveryCode: str


class LegacyChallengeResponse(BaseModel):
    challengeId: str
    question: str
    options: list[str]


def _auth_key(pseudo: str) -> str:
    return f"user:{pseudo}:auth"


def _new_recovery_code() -> str:
    return secrets.token_urlsafe(24)


def _rate_limit_key(pseudo: str, client_host: str) -> str:
    return f"auth:legacy:challenges:{digest_secret(f'{pseudo}:{client_host}')}"


@router.post("/api/auth/register", response_model=RecoveryResponse)
def register_user(payload: PseudoRequest, response: Response):
    if group_codes_for_pseudo(payload.pseudo) or redis.exists(_auth_key(payload.pseudo)):
        raise HTTPException(
            status_code=409,
            detail="Ce pseudo existe déjà. Choisis Ancien pour te connecter ou utilise un autre pseudo.",
        )

    recovery_code = _new_recovery_code()
    created = redis.hsetnx(
        _auth_key(payload.pseudo),
        "recoveryHash",
        digest_secret(recovery_code),
    )
    if not created:
        raise HTTPException(status_code=409, detail="Ce pseudo vient d’être utilisé. Choisis-en un autre.")

    session_token = create_session(response, payload.pseudo)
    return RecoveryResponse(
        pseudo=payload.pseudo,
        recoveryCode=recovery_code,
        sessionToken=session_token,
    )


@router.post("/api/auth/login", response_model=AuthenticatedResponse)
def login_user(payload: RecoveryLoginRequest, response: Response):
    recovery_hash = decode_value(redis.hget(_auth_key(payload.pseudo), "recoveryHash"))
    submitted_hash = digest_secret(payload.recoveryCode.strip())
    if not recovery_hash or not hmac.compare_digest(str(recovery_hash), submitted_hash):
        raise HTTPException(status_code=401, detail="Pseudo ou clé de récupération incorrect.")

    return AuthenticatedResponse(
        pseudo=payload.pseudo,
        sessionToken=create_session(response, payload.pseudo),
    )


@router.get("/api/auth/session", response_model=SessionResponse)
def get_session(request: Request):
    pseudo = session_pseudo(request)
    if not pseudo:
        raise HTTPException(status_code=401, detail="Aucune session active.")
    return SessionResponse(pseudo=pseudo)


@router.post("/api/auth/legacy/challenge", response_model=LegacyChallengeResponse)
def create_legacy_challenge(payload: PseudoRequest, request: Request):
    if redis.hget(_auth_key(payload.pseudo), "recoveryHash"):
        raise HTTPException(status_code=409, detail="Ce profil possède déjà une clé de récupération.")

    group_codes = group_codes_for_pseudo(payload.pseudo)
    if not group_codes:
        raise HTTPException(status_code=404, detail="Aucun ancien profil ne correspond à ce pseudo.")

    pipeline = redis.pipeline()
    for code in group_codes:
        pipeline.hgetall(f"group:{code}:answers:{payload.pseudo}")
    answer_hashes = pipeline.exec()

    candidates: list[tuple[str, dict[str, Any], int]] = []
    seen_question_ids = set()
    for answer_hash in answer_hashes:
        for raw_question_id, raw_answer in answer_hash.items():
            question_id = str(decode_value(raw_question_id))
            if question_id in seen_question_ids or not question_id.startswith(("facile_", "medium_")):
                continue
            question = QUESTIONS_INDEX.get(question_id)
            if not question:
                continue
            try:
                stored_answer = int(decode_value(raw_answer))
            except (TypeError, ValueError):
                continue
            options = question.get("proposition", [])
            if 0 <= stored_answer < len(options):
                candidates.append((question_id, question, stored_answer))
                seen_question_ids.add(question_id)

    if not candidates:
        raise HTTPException(
            status_code=404,
            detail="Aucune réponse précédente ne permet de vérifier ce profil. Choisis un nouveau pseudo.",
        )

    client_host = request.client.host if request.client else "unknown"
    rate_key = _rate_limit_key(payload.pseudo, client_host)
    challenge_count = int(redis.incr(rate_key))
    if challenge_count == 1:
        redis.expire(rate_key, LEGACY_CHALLENGE_WINDOW_SECONDS)
    if challenge_count > LEGACY_CHALLENGE_LIMIT:
        raise HTTPException(status_code=429, detail="Trop de tentatives. Réessaie dans quelques minutes.")

    _, question, correct_answer = secrets.choice(candidates)
    options = list(question["proposition"])
    correct_text = options[correct_answer]
    secrets.SystemRandom().shuffle(options)
    challenge_id = str(uuid4())
    challenge = {
        "pseudo": payload.pseudo,
        "answerIndex": options.index(correct_text),
    }
    redis.set(
        f"auth:legacy-challenge:{challenge_id}",
        json.dumps(challenge),
        ex=LEGACY_CHALLENGE_TTL_SECONDS,
    )
    return LegacyChallengeResponse(
        challengeId=challenge_id,
        question=str(question["intitule"]),
        options=options,
    )


@router.post("/api/auth/legacy/verify", response_model=RecoveryResponse)
def verify_legacy_profile(payload: LegacyVerifyRequest, response: Response):
    challenge_key = f"auth:legacy-challenge:{payload.challengeId}"
    challenge_raw = decode_value(redis.get(challenge_key))
    if not challenge_raw:
        raise HTTPException(status_code=410, detail="Cette vérification a expiré. Recommence.")

    challenge = json.loads(challenge_raw)
    if challenge.get("pseudo") != payload.pseudo:
        raise HTTPException(status_code=400, detail="Cette vérification ne correspond pas au pseudo.")

    attempts_key = f"{challenge_key}:attempts"
    attempts = int(redis.incr(attempts_key))
    if attempts == 1:
        redis.expire(attempts_key, LEGACY_CHALLENGE_TTL_SECONDS)
    if payload.answerIndex != challenge.get("answerIndex"):
        if attempts >= 3:
            redis.delete(challenge_key)
            redis.delete(attempts_key)
            raise HTTPException(status_code=429, detail="Trop de réponses incorrectes. Recommence plus tard.")
        raise HTTPException(status_code=401, detail="Réponse incorrecte. Réessaie.")

    recovery_code = _new_recovery_code()
    created = redis.hsetnx(
        _auth_key(payload.pseudo),
        "recoveryHash",
        digest_secret(recovery_code),
    )
    redis.delete(challenge_key)
    redis.delete(attempts_key)
    if not created:
        raise HTTPException(status_code=409, detail="Ce profil a déjà été migré. Connecte-toi avec sa clé.")

    return RecoveryResponse(
        pseudo=payload.pseudo,
        recoveryCode=recovery_code,
        sessionToken=create_session(response, payload.pseudo),
    )
