"""/api/kid/stickers: 孩子端贴纸册 (摘要 / 集页拆礼物)."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ..errors import BadDateFormatError
from ..models import KidStickerSummaryResponse, StickerClaimResponse
from ..services import sticker_service

router = APIRouter(prefix="/api", tags=["kid"])


def _validate_ym(year: int | None, month: int | None) -> tuple[int | None, int | None]:
    if (year is None) != (month is None):
        raise BadDateFormatError("year 与 month 必须成对提供")
    if year is None:
        return None, None
    if not 1 <= month <= 12:
        raise BadDateFormatError(f"月份必须在 1-12 之间, 收到 {month}")
    if not 1900 <= year <= 3000:
        raise BadDateFormatError(f"年份超出范围: {year}")
    return year, month


@router.get("/kid/stickers/summary", response_model=KidStickerSummaryResponse)
def sticker_summary(
    year: int | None = Query(None),
    month: int | None = Query(None),
) -> KidStickerSummaryResponse:
    y, m = _validate_ym(year, month)
    return KidStickerSummaryResponse.model_validate(sticker_service.get_summary(year=y, month=m))


@router.post("/kid/stickers/pages/claim", response_model=StickerClaimResponse)
def sticker_claim() -> StickerClaimResponse:
    return StickerClaimResponse.model_validate(sticker_service.claim_page())
