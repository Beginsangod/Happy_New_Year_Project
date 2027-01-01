from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.redis_client import redis


router = APIRouter()


class ResumeRequest(BaseModel):
    groupCode: str = Field(..., min_length=6, max_length=6)
    pseudo: str = Field(..., min_length=2, max_length=20)


class RankingEntry(BaseModel):
    rank: int
    pseudo: str
    score: int


class ResumeResponse(BaseModel):
    groupCode: str
    groupName: str
    pseudo: str
    score: int
    rank: int | None
    leaderboard: list[RankingEntry]
    totalParticipants: int


@router.post("/api/resume", response_model=ResumeResponse)
def resume_group(payload: ResumeRequest):
    code = payload.groupCode.upper()
    group_key = f"group:{code}"

    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hget(group_key, "name")
    pipeline.hget(group_key, "members")
    pipeline.zscore(f"{group_key}:scores", payload.pseudo)
    pipeline.zrange(
        f"{group_key}:scores",
        0,
        -1,
        withscores=True,
        rev=True,
    )
    exists, group_name, members_raw, score_raw, scores_raw = pipeline.exec()

    if exists == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    if isinstance(members_raw, bytes):
        members_raw = members_raw.decode()
    if payload.pseudo not in (members_raw or "").split(","):
        raise HTTPException(status_code=404, detail="Pseudo introuvable dans ce groupe")
    if isinstance(group_name, bytes):
        group_name = group_name.decode()

    leaderboard = []
    rank = None
    for position, (member, member_score) in enumerate(scores_raw, start=1):
        if isinstance(member, bytes):
            member = member.decode()
        leaderboard.append({
            "rank": position,
            "pseudo": member,
            "score": int(member_score),
        })
        if member == payload.pseudo:
            rank = position

    return ResumeResponse(
        groupCode=code,
        groupName=group_name or "",
        pseudo=payload.pseudo,
        score=int(float(score_raw or 0)),
        rank=rank,
        leaderboard=leaderboard,
        totalParticipants=len(leaderboard),
    )
