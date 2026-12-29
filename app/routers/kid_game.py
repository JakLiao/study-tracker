"""/api/kid/gems|pet|shop: 学习宝石 / 神秘商人 / 九尾狐灵宠."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from ..errors import BadDateFormatError
from ..models import (
    GemAwardRequest,
    GemAwardResponse,
    GemGrantAuditResponse,
    GemGrantRequest,
    GemGrantResponse,
    GemRevokeResponse,
    KidGemsResponse,
    KidPetResponse,
    KidShopResponse,
    PetFeedResponse,
    ShopBuyRequest,
    ShopBuyResponse,
)
from ..services import gem_service, pet_service, shop_service

router = APIRouter(prefix="/api", tags=["kid-game"])


def _parse_date(raw: str) -> date:
    try:
        return date.fromisoformat(raw.strip())
    except (ValueError, AttributeError) as e:
        raise BadDateFormatError(f"日期格式错误: {raw}") from e


@router.get("/kid/gems", response_model=KidGemsResponse)
def get_gems(date: str | None = Query(None, description="YYYY-MM-DD, 默认今天")) -> KidGemsResponse:
    target = _parse_date(date) if date else None
    return KidGemsResponse.model_validate(gem_service.get_gems(target))


@router.get("/kid/gems/grants", response_model=GemGrantAuditResponse)
def get_gem_grants(
    date_from: str | None = Query(None, description="开始日期 YYYY-MM-DD"),
    date_to: str | None = Query(None, description="结束日期 YYYY-MM-DD"),
    category: str | None = Query(None, description="事由 value; earn_a_plus 表示 A+ 奖励"),
    subject: str | None = Query(None, description="科目: 语文/数学/英语"),
) -> GemGrantAuditResponse:
    d_from = _parse_date(date_from) if date_from else None
    d_to = _parse_date(date_to) if date_to else None
    return GemGrantAuditResponse.model_validate(gem_service.list_grant_audit(
        date_from=d_from, date_to=d_to, category=category, subject=subject,
    ))


@router.post("/kid/gems/a-plus", response_model=GemAwardResponse)
def award_plus(body: GemAwardRequest) -> GemAwardResponse:
    return GemAwardResponse.model_validate(gem_service.award_plus(body.assignment_id))


@router.delete("/kid/gems/a-plus/{assignment_id}", response_model=GemAwardResponse)
def revoke_plus(assignment_id: int) -> GemAwardResponse:
    return GemAwardResponse.model_validate(gem_service.revoke_plus(assignment_id))


@router.post("/kid/gems/bonus", response_model=GemGrantResponse)
def grant_bonus(body: GemGrantRequest) -> GemGrantResponse:
    gem_date = _parse_date(body.gem_date) if body.gem_date.strip() else None
    return GemGrantResponse.model_validate(gem_service.grant_bonus(
        body.gems, body.category, body.note, body.client_token, gem_date=gem_date
    ))


@router.delete("/kid/gems/bonus/{ledger_id}", response_model=GemRevokeResponse)
def revoke_bonus(ledger_id: int) -> GemRevokeResponse:
    return GemRevokeResponse.model_validate(gem_service.revoke_bonus(ledger_id))


@router.get("/kid/pet", response_model=KidPetResponse)
def get_pet() -> KidPetResponse:
    return KidPetResponse.model_validate(pet_service.get_pet())


@router.post("/kid/pet/feed", response_model=PetFeedResponse)
def feed_pet() -> PetFeedResponse:
    return PetFeedResponse.model_validate(pet_service.feed())


@router.post("/kid/pet/hatch", response_model=KidPetResponse)
def hatch_pet() -> KidPetResponse:
    return KidPetResponse.model_validate(pet_service.hatch())


@router.post("/kid/pet/restart", response_model=KidPetResponse)
def restart_pet() -> KidPetResponse:
    return KidPetResponse.model_validate(pet_service.restart())


@router.get("/kid/shop", response_model=KidShopResponse)
def get_shop() -> KidShopResponse:
    return KidShopResponse.model_validate(shop_service.list_shop())


@router.post("/kid/shop/buy", response_model=ShopBuyResponse)
def buy_item(body: ShopBuyRequest) -> ShopBuyResponse:
    return ShopBuyResponse.model_validate(
        shop_service.buy(body.item_key, body.quantity)
    )
