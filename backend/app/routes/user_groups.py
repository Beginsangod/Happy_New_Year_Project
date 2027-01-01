from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.auth import require_session
from app.group_directory import groups_for_pseudo


router = APIRouter()


class UserGroupsRequest(BaseModel):
    pseudo: str = Field(..., min_length=2, max_length=20)


class GroupSummary(BaseModel):
    groupCode: str
    groupName: str
    memberCount: int


class UserGroupsResponse(BaseModel):
    pseudo: str
    groups: list[GroupSummary]


@router.post("/api/user-groups", response_model=UserGroupsResponse)
def list_user_groups(payload: UserGroupsRequest, request: Request):
    require_session(request, payload.pseudo)
    return UserGroupsResponse(
        pseudo=payload.pseudo,
        groups=groups_for_pseudo(payload.pseudo),
    )
