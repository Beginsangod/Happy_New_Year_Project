from fastapi import APIRouter, HTTPException

from app.redis_client import redis


router = APIRouter()


@router.get("/api/leaderboard")
def get_leaderboard(code: str):
    code = code.upper()
    group_key = f"group:{code}"
    pipeline = redis.pipeline()
    pipeline.exists(group_key)
    pipeline.hgetall(group_key)
    pipeline.zrange(
        f"{group_key}:scores",
        0,
        -1,
        withscores=True,
        rev=True,
    )
    exists, group, scores_raw = pipeline.exec()
    if exists == 0:
        raise HTTPException(status_code=404, detail="Groupe introuvable")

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
