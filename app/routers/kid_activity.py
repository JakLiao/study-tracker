"""/api/kid/activities: 宝石活动 (家长端配置 + 孩子端抽奖)."""
from __future__ import annotations

from fastapi import APIRouter

from ..models import (
    ActivityListResponse,
    ActivitySaveRequest,
    ActivitySaveResponse,
)
from ..services import activity_service

router = APIRouter(prefix="/api", tags=["activity"])


@router.get("/kid/activities/admin", response_model=ActivityListResponse)
def list_activities() -> ActivityListResponse:
    return ActivityListResponse(items=activity_service.list_activities())


@router.post("/kid/activities/admin", response_model=ActivitySaveResponse)
def save_activity(body: ActivitySaveRequest) -> ActivitySaveResponse:
    data = activity_service.save_activity(body.model_dump())
    return ActivitySaveResponse.model_validate(data)


@router.delete("/kid/activities/admin/{activity_id}")
def delete_activity(activity_id: int) -> dict:
    activity_service.delete_activity(activity_id)
    return {"deleted": True}
