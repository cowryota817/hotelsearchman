from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from hotelrate.schemas.live_quote import PriceBasis
from hotelrate.schemas.rate import ChildAge


class TripAreaSearchRequest(BaseModel):
    destination: str = Field(min_length=1, max_length=100)
    window_start: date
    window_end: date
    nights: int = Field(default=2, ge=1, le=14)
    adults: int = Field(default=2, ge=1, le=8)
    children: int = Field(default=0, ge=0, le=6)
    children_ages: list[ChildAge] = Field(default_factory=list, max_length=6)
    currency: str = Field(default="JPY", min_length=3, max_length=3)
    locale: str = Field(default="ja-JP", min_length=2, max_length=35)
    limit: int = Field(default=20, ge=1, le=20)

    @model_validator(mode="after")
    def _validate_request(self) -> "TripAreaSearchRequest":
        if self.children_ages and len(self.children_ages) != self.children:
            raise ValueError("子どもの人数と年齢の入力数を一致させてください")
        window_days = (self.window_end - self.window_start).days
        if window_days < self.nights:
            raise ValueError("候補期間内に指定泊数の日程が収まりません")
        if window_days - self.nights + 1 > 14:
            raise ValueError("エリア検索で比較できる連泊日程は最大14通りです")
        return self


class TripAreaHotel(BaseModel):
    hotel_id: str
    hotel_name: str
    checkin: date
    checkout: date
    display_price: Decimal
    currency: str = "JPY"
    price_basis: PriceBasis = PriceBasis.UNKNOWN
    room_name: str | None = None
    source_url: str


class TripAreaSearchResponse(BaseModel):
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    request: TripAreaSearchRequest
    searched_stays: int
    results: list[TripAreaHotel] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
