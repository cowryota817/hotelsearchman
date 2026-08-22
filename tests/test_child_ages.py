from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest
from pydantic import ValidationError

from hotelrate.collectors.agoda.collector import AgodaCollector
from hotelrate.collectors.booking.collector import BookingCollector
from hotelrate.collectors.trip.collector import TripCollector
from hotelrate.config import Settings
from hotelrate.schemas import DateWindowQuoteRequest, SearchRequest


def _request() -> SearchRequest:
    return SearchRequest(
        platform_hotel_id="hotel-123",
        platform_url="https://www.trip.com/hotels/detail/?hotelId=123",
        checkin=date(2026, 9, 13),
        checkout=date(2026, 9, 15),
        adults=2,
        children=2,
        children_ages=[3, 7],
        currency="JPY",
        locale="ja-JP",
    )


def test_child_ages_require_one_age_per_child() -> None:
    with pytest.raises(ValidationError, match="one age for each child"):
        DateWindowQuoteRequest(
            hotel_name="Test Hotel",
            window_start=date(2026, 9, 13),
            window_end=date(2026, 9, 15),
            nights=2,
            children=2,
            children_ages=[3],
        )


def test_collectors_add_child_ages_to_search_urls() -> None:
    settings = Settings(_env_file=None, demo_mode=False)
    request = _request()

    trip_query = parse_qs(urlparse(TripCollector(settings)._build_search_url(request)).query)
    assert trip_query["ages"] == ["3,7"]

    agoda_request = request.model_copy(
        update={"platform_url": "https://www.agoda.com/example/hotel/tokyo-jp.html"}
    )
    agoda_query = parse_qs(
        urlparse(AgodaCollector(settings)._build_search_url(agoda_request)).query
    )
    assert agoda_query["childAges"] == ["3,7"]

    booking_request = request.model_copy(
        update={"platform_url": "https://www.booking.com/hotel/jp/example.html"}
    )
    booking_query = parse_qs(
        urlparse(BookingCollector(settings)._build_search_url(booking_request)).query
    )
    assert booking_query["age"] == ["3", "7"]
