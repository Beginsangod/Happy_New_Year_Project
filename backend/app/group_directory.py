import re
from typing import Any

from app.redis_client import redis


GROUP_KEY = re.compile(r"^group:([A-Z0-9]{6})$")


def decode_value(value: Any) -> Any:
    return value.decode() if isinstance(value, bytes) else value


def iter_group_codes():
    cursor = 0
    seen_codes = set()
    while True:
        cursor, keys = redis.scan(cursor, match="group:??????", count=100)
        for raw_key in keys:
            match = GROUP_KEY.fullmatch(decode_value(raw_key))
            if match and match.group(1) not in seen_codes:
                seen_codes.add(match.group(1))
                yield match.group(1)
        cursor = int(cursor)
        if cursor == 0:
            break


def group_codes_for_pseudo(pseudo: str) -> list[str]:
    index_key = f"user:{pseudo}:groups"
    checked_key = f"user:{pseudo}:groups:checked"
    pipeline = redis.pipeline()
    pipeline.exists(index_key)
    pipeline.exists(checked_key)
    pipeline.smembers(index_key)
    index_exists, scan_checked, indexed_codes = pipeline.exec()

    if index_exists or scan_checked:
        return sorted(decode_value(code) for code in indexed_codes)

    group_codes = list(iter_group_codes())
    discovered_codes = []
    for offset in range(0, len(group_codes), 50):
        batch = group_codes[offset:offset + 50]
        pipeline = redis.pipeline()
        for group_code in batch:
            pipeline.hget(f"group:{group_code}", "members")
        for group_code, members_raw in zip(batch, pipeline.exec()):
            members_raw = decode_value(members_raw) or ""
            if pseudo in members_raw.split(","):
                discovered_codes.append(group_code)

    pipeline = redis.pipeline()
    if discovered_codes:
        pipeline.sadd(index_key, *discovered_codes)
    pipeline.set(checked_key, "1")
    pipeline.exec()
    return sorted(discovered_codes)


def groups_for_pseudo(pseudo: str) -> list[dict[str, str | int]]:
    group_codes = group_codes_for_pseudo(pseudo)
    if not group_codes:
        return []

    pipeline = redis.pipeline()
    for group_code in group_codes:
        pipeline.hgetall(f"group:{group_code}")
    groups_raw = pipeline.exec()

    groups = []
    for code, group in zip(group_codes, groups_raw):
        members_raw = decode_value(group.get("members", "")) or ""
        members = [member for member in members_raw.split(",") if member]
        if pseudo in members:
            groups.append({
                "groupCode": code,
                "groupName": str(decode_value(group.get("name", "")) or ""),
                "memberCount": len(members),
            })
    return sorted(groups, key=lambda group: (str(group["groupName"]).casefold(), str(group["groupCode"])))
