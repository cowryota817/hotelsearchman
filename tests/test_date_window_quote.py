from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from hotelrate.config import Settings
from hotelrate.schemas import (
    DateWindowQuoteRequest,
    LiveOffer,
    LivePlatformResult,
    LiveQuoteResponse,
    Platform,
    PriceBasis,
    QuoteStatus,
)
from hotelrate.services.live_quote_service import LiveQuoteService


def test_build_stay_windows_includes_every_consecutive_stay() -> None:
    stays = LiveQuoteService.build_stay_windows(
        window_start=date(2026, 9, 14),
        window_end=date(2026, 9, 18),
        nights=2,
    )

    assert stays == [
        (date(2026, 9, 14), date(2026, 9, 16)),
        (date(2026, 9, 15), date(2026, 9, 17)),
        (date(2026, 9, 16), date(2026, 9, 18)),
    ]


def test_date_window_requires_one_complete_stay() -> None:
    with pytest.raises(ValidationError, match="at least one complete stay"):
        DateWindowQuoteRequest(
            hotel_name="Test Hotel",
            window_start=date(2026, 9, 14),
            window_end=date(2026, 9, 15),
            nights=2,
        )


@pytest.mark.asyncio
async def test_quote_date_window_selects_best_platform_and_stay(monkeypatch) -> None:
    service = LiveQuoteService(Settings(_env_file=None, demo_mode=False))
    prices = {
        date(2026, 9, 14): {Platform.TRIP: "42000", Platform.BOOKING: "45300"},
        date(2026, 9, 15): {Platform.TRIP: "40500", Platform.BOOKING: "39800"},
        date(2026, 9, 16): {Platform.TRIP: "48000", Platform.BOOKING: "43200"},
    }

    async def fake_quote(request, on_progress=None) -> LiveQuoteResponse:
        results = []
        for platform, amount in prices[request.checkin].items():
            results.append(
                LivePlatformResult(
                    platform=platform,
                    status=QuoteStatus.SUCCESS,
                    diagnosis="structured offers available",
                    offers=[
                        LiveOffer(
                            room_name="Standard Room",
                            final_price=Decimal(amount),
                            base_price=Decimal(amount),
                            tax_fee=Decimal("0"),
                            currency="JPY",
                            mode="structured_api",
                            price_basis=PriceBasis.STAY_TOTAL,
                            nights=2,
                            nightly_price=Decimal(amount) / 2,
                        )
                    ],
                )
            )
        return LiveQuoteResponse(request=request, results=results)

    monkeypatch.setattr(service, "quote", fake_quote)
    response = await service.quote_date_window(
        DateWindowQuoteRequest(
            hotel_name="Test Hotel",
            city="Tokyo",
            window_start=date(2026, 9, 14),
            window_end=date(2026, 9, 18),
            nights=2,
            platforms=[Platform.TRIP, Platform.BOOKING],
        )
    )

    assert len(response.stays) == 3
    assert [len(stay.offers) for stay in response.stays] == [2, 2, 2]
    assert response.stays[1].best_offer is not None
    assert response.stays[1].best_offer.platform == Platform.BOOKING
    assert response.stays[1].statuses == {
        "trip": QuoteStatus.SUCCESS,
        "booking": QuoteStatus.SUCCESS,
    }
    assert response.best_overall is not None
    assert response.best_overall.checkin == date(2026, 9, 15)
    assert response.best_overall.checkout == date(2026, 9, 17)
    assert response.best_overall.final_price == Decimal("39800")
    assert response.best_overall.price_basis == PriceBasis.STAY_TOTAL
    assert response.best_overall.nightly_price == Decimal("19900")


@pytest.mark.asyncio
async def test_quote_date_window_excludes_live_fallback_prices(monkeypatch) -> None:
    service = LiveQuoteService(Settings(_env_file=None, demo_mode=False))

    async def fake_quote(request, on_progress=None) -> LiveQuoteResponse:
        return LiveQuoteResponse(
            request=request,
            results=[
                LivePlatformResult(
                    platform=Platform.BOOKING,
                    diagnosis="fallback only",
                    offers=[
                        LiveOffer(
                            room_name="Web Offer #1",
                            final_price=Decimal("1000"),
                            base_price=Decimal("1000"),
                            tax_fee=Decimal("0"),
                            currency="JPY",
                            mode="text_fallback",
                        )
                    ],
                )
            ],
        )

    monkeypatch.setattr(service, "quote", fake_quote)
    response = await service.quote_date_window(
        DateWindowQuoteRequest(
            hotel_name="Test Hotel",
            window_start=date(2026, 9, 14),
            window_end=date(2026, 9, 16),
            nights=2,
        )
    )

    assert response.stays[0].offers == []
    assert response.best_overall is None
