import random
import string
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from typing import Optional
from app.auth import require_session
from app.group_questions import normalize_group_questions
from app.redis_client import redis

router = APIRouter()


class JoinRequest(BaseModel):
    pseudo: str = Field(..., min_length=2, max_length=20)
    groupName: Optional[str] = Field(None, min_length=2, max_length=30)
    groupCode: Optional[str] = Field(None, min_length=6, max_length=6)
    consent: bool

class JoinResponse(BaseModel):
    groupCode: str
    groupName: str
    members: list[str]
    isNewGroup: bool
    groupQuestions: list[dict[str, str]]
    isReturning: bool = False

# ---------- Helpers ----------

def generate_group_code() -> str:
    """Génère un code de 6 caractères alphanumériques majuscules."""
    chars = string.ascii_uppercase + string.digits
    return "".join(random.choices(chars, k=6))

def group_code_exists(code: str) -> bool:
    return redis.exists(f"group:{code}") == 1

# ---------- Endpoint ----------

@router.post("/api/join", response_model=JoinResponse)
def join_group(payload: JoinRequest, request: Request):
    require_session(request, payload.pseudo)
    # 1. Cas : rejoindre un groupe existant
    if payload.groupCode:
        code = payload.groupCode.upper()
        pipeline = redis.pipeline()
        pipeline.exists(f"group:{code}")
        pipeline.hgetall(f"group:{code}")
        pipeline.lrange(f"group:{code}:friendQuestions", 0, -1)
        pipeline.hgetall(f"group:{code}:friendQuestion")
        exists, group, questions_raw, legacy_question_raw = pipeline.exec()
        if exists == 0:
            raise HTTPException(status_code=404, detail="Groupe introuvable")

        members_raw = group.get("members", "")
        if isinstance(members_raw, bytes):
            members_raw = members_raw.decode()
        members = [m for m in members_raw.split(",") if m]

        # Vérifier si le pseudo est déjà pris
        if payload.pseudo in members:
            redis.sadd(f"user:{payload.pseudo}:groups", code)
            return JoinResponse(
                groupCode=code,
                groupName=group.get("name", ""),
                members=members,
                isNewGroup=False,
                groupQuestions=[],
                isReturning=True,
            )

        # Ajouter le membre
        members.append(payload.pseudo)
        pipeline = redis.pipeline()
        pipeline.hset(f"group:{code}", "members", ",".join(members))
        pipeline.hset(f"group:{code}:consent", payload.pseudo, "true" if payload.consent else "false")
        pipeline.sadd(f"user:{payload.pseudo}:groups", code)
        pipeline.exec()

        return JoinResponse(
            groupCode=code,
            groupName=group.get("name", ""),
            members=members,
            isNewGroup=False,
            groupQuestions=[
                {key: value for key, value in question.items() if key != "answer"}
                for question in normalize_group_questions(questions_raw, legacy_question_raw)
            ],
        )

    # 2. Cas : créer un nouveau groupe
    if not payload.groupName:
        raise HTTPException(status_code=400, detail="groupName requis pour créer un groupe")

    code = generate_group_code()
    while group_code_exists(code):
        code = generate_group_code()

    pipeline = redis.pipeline()
    pipeline.hset(f"group:{code}", values={
        "name": payload.groupName,
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "members": payload.pseudo,
    })
    pipeline.hset(f"group:{code}:consent", payload.pseudo, "true" if payload.consent else "false")
    pipeline.sadd(f"user:{payload.pseudo}:groups", code)
    pipeline.exec()

    return JoinResponse(
        groupCode=code,
        groupName=payload.groupName,
        members=[payload.pseudo],
        isNewGroup=True,
        groupQuestions=[],
    )