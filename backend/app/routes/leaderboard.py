from fastapi import APIRouter, HTTPException

from app.redis_client import redis


router = APIRouter()


@router.get("/api/leaderboard")
def get_leaderboard(code: str):
    code = code.upper()
    if redis.exists(f"group:{code}") == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

    group = redis.hgetall(f"group:{code}")
    scores_raw = redis.zrange(
        f"group:{code}:scores",
        0,
        -1,
        withscores=True,
        rev=True,
    )

    leaderboard = []
    for rank, (pseudo, score) in enumerate(scores_raw, start=1):
        if isinstance(pseudo, bytes):
            pseudo = pseudo.decode()
        leaderboard.append({
            "rank": rank,
            "pseudo": pseudo,
            "score": int(score),
        })

    return {
        "groupCode": code,
        "groupName": group.get("name", ""),
        "leaderboard": leaderboard,
        "totalParticipants": len(leaderboard),
    }
