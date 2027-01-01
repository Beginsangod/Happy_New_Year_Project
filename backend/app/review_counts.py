import json

from app.group_questions import decode_value
from app.redis_client import redis


def ensure_review_count(group_key: str, pseudo: str, stored_count=None) -> int:
    if stored_count is not None:
        return int(decode_value(stored_count))

    counts_key = f"{group_key}:reviewCounts"
    migration_key = f"{counts_key}:migrated"
    if redis.get(migration_key) is not None:
        return int(decode_value(redis.hget(counts_key, pseudo)) or 0)

    reviews = redis.lrange(f"{group_key}:reviews", 0, -1)
    counts = {}
    for raw in reviews:
        author = json.loads(decode_value(raw)).get("pseudo")
        if author:
            counts[author] = counts.get(author, 0) + 1

    pipeline = redis.pipeline()
    for author, count in counts.items():
        pipeline.hsetnx(counts_key, author, count)
    pipeline.set(migration_key, "1")
    pipeline.hget(counts_key, pseudo)
    results = pipeline.exec()
    saved_count = results[-1]
    return int(decode_value(saved_count) or 0)
