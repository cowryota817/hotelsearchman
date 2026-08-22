from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from hotelrate.collectors.agoda.collector import AgodaCollector
from hotelrate.collectors.errors import AccessBlockedError
from hotelrate.collectors.trip.collector import TripCollector
from hotelrate.config import Settings
from hotelrate.schemas import LiveQuoteRequest, Platform, QuoteStatus, SearchRequest
from hotelrate.services.live_quote_service import AttemptState, LiveQuoteService


def test_agoda_sold_out_signal_requires_explicit_payload_flag() -> None:
    collector = AgodaCollector(Settings(_env_file=None, demo_mode=False))
    payloads = [
        {
            "url": "https://www.agoda.com/api/v1/property/room-grid",
            "data": {"isSoldOut": True, "rooms": []},
        }
    ]

    assert collector._has_sold_out_signal(payloads) is True
    assert collector._has_sold_out_signal([]) is False


def test_status_classifier_does_not_treat_empty_result_as_sold_out() -> None:
    service = LiveQuoteService(Settings(_env_file=None, demo_mode=False))

    assert service._quote_status(offers=[], structured_count=0) == QuoteStatus.NO_OFFERS
    assert service._exception_status(AccessBlockedError("blocked")) == QuoteStatus.ACCESS_BLOCKED


def test_attempt_status_priority_keeps_access_block_separate_from_sold_out() -> None:
    request = LiveQuoteRequest(
        hotel_name="Test Hotel",
        checkin=date(2026, 9, 13),
        checkout=date(2026, 9, 15),
    )
    attempts = [
        AttemptState(
            request=_search_request(request),
            url="https://example.com/one",
            offers=[],
            structured_count=0,
            fallback_count=0,
            match_score=0,
            status=QuoteStatus.SOLD_OUT,
            diagnosis="sold out",
        ),
        AttemptState(
            request=_search_request(request),
            url="https://example.com/two",
            offers=[],
            structured_count=0,
            fallback_count=0,
            match_score=0,
            status=QuoteStatus.ACCESS_BLOCKED,
            diagnosis="blocked",
        ),
    ]

    assert LiveQuoteService._aggregate_attempt_status(attempts) == QuoteStatus.ACCESS_BLOCKED


def test_explicit_sold_out_wins_over_unreliable_fallback_parse() -> None:
    request = LiveQuoteRequest(
        hotel_name="Test Hotel",
        checkin=date(2026, 9, 13),
        checkout=date(2026, 9, 15),
    )
    attempts = [
        AttemptState(
            request=_search_request(request),
            url="https://example.com/one",
            offers=[],
            structured_count=0,
            fallback_count=0,
            match_score=0,
            status=QuoteStatus.SOLD_OUT,
            diagnosis="explicitly sold out",
        ),
        AttemptState(
            request=_search_request(request),
            url="https://example.com/two",
            offers=[],
            structured_count=0,
            fallback_count=1,
            match_score=0,
            status=QuoteStatus.PARSE_FAILED,
            diagnosis="unreliable fallback text",
        ),
    ]

    assert LiveQuoteService._aggregate_attempt_status(attempts) == QuoteStatus.SOLD_OUT


def _search_request(request: LiveQuoteRequest) -> SearchRequest:
    return SearchRequest(
        platform_hotel_id="test",
        platform_url="https://example.com",
        checkin=request.checkin,
        checkout=request.checkout,
        adults=request.adults,
        children=request.children,
        currency=request.currency,
        locale=request.locale,
        market=request.market,
    )


@pytest.mark.asyncio
async def test_live_result_exposes_access_block_status(monkeypatch) -> None:
    service = LiveQuoteService(Settings(_env_file=None, demo_mode=False))

    async def fake_discover(**kwargs):
        return ["https://www.trip.com/hotels/detail/?hotelId=1"]

    async def blocked_fetch(request):
        raise AccessBlockedError("trip redirected to sign-in")

    monkeypatch.setattr(service.discovery, "discover", fake_discover)
    monkeypatch.setattr(service.collectors[Platform.TRIP], "fetch_rates", blocked_fetch)
    response = await service.quote(
        LiveQuoteRequest(
            hotel_name="Test Hotel",
            checkin=date(2026, 9, 13),
            checkout=date(2026, 9, 15),
            platforms=[Platform.TRIP],
        )
    )

    assert response.results[0].status == QuoteStatus.ACCESS_BLOCKED
    assert response.results[0].diagnosis == "trip redirected to sign-in"
    assert response.results[0].attempts[0].status == QuoteStatus.ACCESS_BLOCKED


def test_trip_total_price_is_marked_as_stay_total() -> None:
    collector = TripCollector(Settings(_env_file=None, demo_mode=False))
    request = SearchRequest(
        platform_hotel_id="1679128",
        checkin=date(2026, 9, 13),
        checkout=date(2026, 9, 15),
        adults=2,
        children=0,
        currency="JPY",
    )
    payloads = [
        {
            "url": "https://www.trip.com/api/getHotelRoomListOversea",
            "data": {
                "data": {
                    "physicRoomMap": {"1": {"name": "Japanese Room"}},
                    "saleRoomMap": {
                        "sale-1": {
                            "physicalRoomId": 1,
                            "totalPriceInfo": {
                                "total": {"content": "36,300"},
                                "payTax": {"content": "3,300"},
                            },
                            "priceInfo": {
                                "price": "33,000",
                                "displayPrice": "18,150",
                                "currency": "JPY",
                            },
                        }
                    },
                }
            },
        }
    ]

    offers = collector._parse_room_list_oversea_payloads(request=request, payloads=payloads)

    assert offers[0].final_price == Decimal("36300.00")
    assert offers[0].base_price == Decimal("33000.00")
    assert offers[0].tax_fee == Decimal("3300.00")
    assert offers[0].raw_payload["price_basis"] == "stay_total"
