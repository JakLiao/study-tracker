"""/api/kid/activities: 宝石活动 (家长端配置 + 孩子端抽奖)."""
from __future__ import annotations

from fastapi import APIRouter

from ..models import (
    ActivityListResponse,
    ActivityPublishResponse,
    ActivitySaveRequest,
    ActivitySaveResponse,
    ActivitySpinRequest,
    ActivitySpinResponse,
    ActivityTestSpinRequest,
    ActivityTestSpinResponse,
    KidActivityResponse,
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


@router.get("/kid/activities", response_model=KidActivityResponse)
def current_activity() -> KidActivityResponse:
    return KidActivityResponse(activity=activity_service.current_activity())


@router.post("/kid/activities/admin/{activity_id}/publish", response_model=ActivityPublishResponse)
def publish_activity(activity_id: int) -> ActivityPublishResponse:
    return ActivityPublishResponse.model_validate(activity_service.publish_activity(activity_id))


@router.post("/kid/activities/admin/{activity_id}/end", response_model=ActivityPublishResponse)
def end_activity(activity_id: int) -> ActivityPublishResponse:
    return ActivityPublishResponse.model_validate(activity_service.archive_activity(activity_id))


@router.post("/kid/activities/{activity_id}/spin", response_model=ActivitySpinResponse)
def spin(activity_id: int, body: ActivitySpinRequest) -> ActivitySpinResponse:
    return ActivitySpinResponse.model_validate(
        activity_service.spin(activity_id, body.client_token)
    )


@router.post("/kid/activities/admin/test-spin", response_model=ActivityTestSpinResponse)
def admin_test_spin(body: ActivityTestSpinRequest) -> ActivityTestSpinResponse:
    return ActivityTestSpinResponse.model_validate(
        activity_service.run_test_spin([p.model_dump() for p in body.prizes])
    )
