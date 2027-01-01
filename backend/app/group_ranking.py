def build_group_ranking(pseudo: str, score_raw, scores_raw) -> dict:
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
        if member == pseudo:
            rank = position

    return {
        "score": int(float(score_raw or 0)),
        "rank": rank,
        "leaderboard": leaderboard,
        "totalParticipants": len(leaderboard),
    }
