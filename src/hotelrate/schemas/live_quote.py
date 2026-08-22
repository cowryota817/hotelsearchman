from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, Field, field_validator, model_validator

from hotelrate.schemas.rate import ChildAge, ChildStayCategory, Platform


class QuoteStatus(str, Enum):
    SUCCESS = "success"
    SOLD_OUT = "sold_out"
    ACCESS_BLOCKED = "access_blocked"
    PARSE_FAILED = "parse_failed"
    NO_OFFERS = "no_offers"
    NOT_LISTED = "not_listed"
    SKIPPED = "skipped"
    ERROR = "error"
    UNKNOWN = "unknown"


class PriceBasis(str, Enum):
    STAY_TOTAL = "stay_total"
    PER_NIGHT = "per_night"
    UNKNOWN = "unknown"


class LiveQuoteRequest(BaseModel):
    hotel_name: str = Field(min_length=2)
    city: str = Field(default="")
    checkin: date
    checkout: date
    adults: int = Field(default=2, ge=1, le=8)
    children: int = Field(default=0, ge=0, le=6)
    children_ages: list[ChildAge] = Field(default_factory=list, max_length=6)
    children_categories: list[ChildStayCategory] = Field(default_factory=list, max_length=6)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    locale: str = Field(
        default="en-US",
        min_length=2,
        max_length=35,
        description="BCP 47; forwarded to SearchRequest and URL discovery.",
    )
    market: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z]{2}$",
        description="ISO 3166-1 alpha-2 for Google gl=; infer from locale region if omitted.",
    )
    platforms: list[Platform] | None = None
    known_urls: dict[str, str] = Field(default_factory=dict)
    known_ids: dict[str, str] = Field(default_factory=dict)
    verified_urls_only: bool = False
    probe_days_ahead: int = Field(default=12, ge=0, le=30)
    probe_step_days: int = Field(default=3, ge=1, le=7)

    @field_validator("market", mode="before")
    @classmethod
    def _empty_market_to_none(cls, value: object) -> object:
        if value == "":
            return None
        return value

    @model_validator(mode="after")
    def _validate_children_ages(self) -> "LiveQuoteRequest":
        if self.children_ages and len(self.children_ages) != self.children:
            raise ValueError("children_ages must contain one age for each child")
        if self.children_categories and len(self.children_categories) != self.children:
            raise ValueError("children_categories must contain one category for each child")
        return self


class LiveOffer(BaseModel):
    room_name: str
    room_filter_text: str = Field(default="", exclude=True)
    final_price: Decimal
    base_price: Decimal
    tax_fee: Decimal
    currency: str
    meal_plan: str | None = None
    cancellation_policy: str | None = None
    source_url: str | None = None
    mode: str = "parsed"
    price_basis: PriceBasis = PriceBasis.UNKNOWN
    nights: int = Field(default=1, ge=1)
    nightly_price: Decimal | None = None


class LiveAttempt(BaseModel):
    url: str
    checkin: date
    checkout: date
    offer_count: int
    structured_offer_count: int
    modes: list[str] = Field(default_factory=list)
    status: QuoteStatus = QuoteStatus.UNKNOWN
    diagnosis: str = ""


class LivePlatformResult(BaseModel):
    platform: Platform
    status: QuoteStatus = QuoteStatus.UNKNOWN
    selected_url: str | None = None
    selected_checkin: date | None = None
    selected_checkout: date | None = None
    offer_count: int = 0
    structured_offer_count: int = 0
    diagnosis: str = ""
    offers: list[LiveOffer] = Field(default_factory=list)
    attempts: list[LiveAttempt] = Field(default_factory=list)


class LiveQuoteResponse(BaseModel):
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    request: LiveQuoteRequest
    results: list[LivePlatformResult] = Field(default_factory=list)


class DateWindowQuoteRequest(BaseModel):
    """Search every consecutive stay that fits inside an inclusive date window."""

    hotel_name: str = Field(min_length=2)
    city: str = Field(default="")
    window_start: date
    window_end: date
    nights: int = Field(default=2, ge=1, le=30)
    adults: int = Field(default=2, ge=1, le=8)
    children: int = Field(default=0, ge=0, le=6)
    children_ages: list[ChildAge] = Field(default_factory=list, max_length=6)
    children_categories: list[ChildStayCategory] = Field(default_factory=list, max_length=6)
    room_filters: list[str] = Field(default_factory=list, max_length=8)
    currency: str = Field(default="JPY", min_length=3, max_length=3)
    locale: str = Field(default="ja-JP", min_length=2, max_length=35)
    market: str | None = Field(default="JP", pattern=r"^[A-Za-z]{2}$")
    platforms: list[Platform] | None = None
    known_urls: dict[str, str] = Field(default_factory=dict)
    known_ids: dict[str, str] = Field(default_factory=dict)
    verified_urls_only: bool = False
    include_fallback_offers: bool = False

    @field_validator("market", mode="before")
    @classmethod
    def _empty_market_to_none(cls, value: object) -> object:
        if value == "":
            return None
        return value

    @model_validator(mode="after")
    def _validate_window(self) -> "DateWindowQuoteRequest":
        if self.children_ages and len(self.children_ages) != self.children:
            raise ValueError("children_ages must contain one age for each child")
        if self.children_categories and len(self.children_categories) != self.children:
            raise ValueError("children_categories must contain one category for each child")
        window_days = (self.window_end - self.window_start).days
        if window_days < self.nights:
            raise ValueError(
                "window_end must allow at least one complete stay inside the date window"
            )
        candidate_count = window_days - self.nights + 1
        if candidate_count > 31:
            raise ValueError("date window may contain at most 31 stay candidates")
        return self


class DateWindowOffer(BaseModel):
    checkin: date
    checkout: date
    platform: Platform
    final_price: Decimal
    base_price: Decimal
    tax_fee: Decimal
    currency: str
    room_name: str
    meal_plan: str | None = None
    cancellation_policy: str | None = None
    source_url: str | None = None
    mode: str = "parsed"
    structured: bool = True
    price_basis: PriceBasis = PriceBasis.UNKNOWN
    nights: int = Field(default=1, ge=1)
    nightly_price: Decimal | None = None


class DateWindowStayResult(BaseModel):
    checkin: date
    checkout: date
    offers: list[DateWindowOffer] = Field(default_factory=list)
    best_offer: DateWindowOffer | None = None
    statuses: dict[str, QuoteStatus] = Field(default_factory=dict)
    diagnoses: dict[str, str] = Field(default_factory=dict)


class DateWindowQuoteResponse(BaseModel):
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    request: DateWindowQuoteRequest
    stays: list[DateWindowStayResult] = Field(default_factory=list)
    best_overall: DateWindowOffer | None = None


class BatchQuoteRequest(BaseModel):
    """Batch quote request for multiple hotels."""
    hotels: list[LiveQuoteRequest] = Field(min_length=1, max_length=50)
    concurrency: int = Field(default=3, ge=1, le=10, description="Number of hotels to crawl concurrently")


class BatchQuoteResponse(BaseModel):
    """Batch quote response containing results for multiple hotels."""
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    total_hotels: int
    successful: int
    failed: int
    results: list[LiveQuoteResponse] = Field(default_factory=list)
    errors: list[dict] = Field(default_factory=list)
