"""/api/kid/gems|pet|shop: 学习宝石 / 神秘商人 / 九尾狐灵宠."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from ..errors import BadDateFormatError
from ..models import (
    GemAwardRequest,
    GemAwardResponse,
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


@router.post("/kid/gems/a-plus", response_model=GemAwardResponse)
def award_plus(body: GemAwardRequest) -> GemAwardResponse:
    return GemAwardResponse.model_validate(gem_service.award_plus(body.assignment_id))


@router.delete("/kid/gems/a-plus/{assignment_id}", response_model=GemAwardResponse)
def revoke_plus(assignment_id: int) -> GemAwardResponse:
    return GemAwardResponse.model_validate(gem_service.revoke_plus(assignment_id))


@router.post("/kid/gems/bonus", response_model=GemGrantResponse)
def grant_bonus(body: GemGrantRequest) -> GemGrantResponse:
    return GemGrantResponse.model_validate(gem_service.grant_bonus(
        body.gems, body.category, body.note, body.client_token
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
