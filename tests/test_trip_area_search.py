from datetime import date
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest
from pydantic import ValidationError

from hotelrate.config import Settings
from hotelrate.schemas import TripAreaSearchRequest
from hotelrate.services.trip_area_search_service import TripAreaSearchService


def _request(**updates) -> TripAreaSearchRequest:
    values = {
        "destination": "下呂",
        "window_start": date(2026, 9, 13),
        "window_end": date(2026, 9, 18),
        "nights": 2,
        "adults": 2,
        "children": 1,
        "children_ages": [4],
    }
    values.update(updates)
    return TripAreaSearchRequest(**values)


def test_area_search_builds_every_stay_and_trip_query() -> None:
    request = _request()
    windows = TripAreaSearchService._stay_windows(request)

    assert windows == [
        (date(2026, 9, 13), date(2026, 9, 15)),
        (date(2026, 9, 14), date(2026, 9, 16)),
        (date(2026, 9, 15), date(2026, 9, 17)),
        (date(2026, 9, 16), date(2026, 9, 18)),
    ]
    query = parse_qs(
        urlparse(
            TripAreaSearchService._build_search_url(
                request,
                *windows[0],
                city_id="20752",
            )
        ).query
    )
    assert query["city"] == ["20752"]
    assert query["ages"] == ["4"]


@pytest.mark.asyncio
async def test_area_search_resolves_destination_to_trip_city_id() -> None:
    class FakeResponse:
        ok = True

        async def json(self):
            return {"results": [{"name": "福井駅", "cityId": 20752}]}

    class FakeRequest:
        async def post(self, url, **kwargs):
            assert url == TripAreaSearchService.POI_SEARCH_URL
            assert kwargs["data"]["key"] == "下呂"
            return FakeResponse()

    class FakeContext:
        request = FakeRequest()

    service = TripAreaSearchService(Settings(_env_file=None, demo_mode=False))

    city_id = await service._resolve_city_id(FakeContext(), _request())

    assert city_id == "20752"


def test_area_search_rejects_too_many_candidate_stays() -> None:
    with pytest.raises(ValidationError, match="最大14通り"):
        _request(window_end=date(2026, 10, 10))


def test_area_search_parses_and_deduplicates_structured_hotels() -> None:
    service = TripAreaSearchService(Settings(_env_file=None, demo_mode=False))
    request = _request()
    payloads = [
        {
            "data": {
                "hotelList": [
                    {
                        "hotelId": 1679128,
                        "hotelName": "下呂温泉 小川屋",
                        "priceInfo": {"displayPrice": 33000, "currency": "JPY"},
                        "roomName": "露天風呂付き和室",
                    },
                    {
                        "hotelId": 1679128,
                        "hotelName": "下呂温泉 小川屋",
                        "displayPrice": 36000,
                    },
                ]
            }
        }
    ]

    results = service._parse_payloads(
        payloads,
        request=request,
        checkin=date(2026, 9, 13),
        checkout=date(2026, 9, 15),
    )

    assert len(results) == 1
    assert results[0].hotel_name == "下呂温泉 小川屋"
    assert results[0].display_price == Decimal("33000")
    assert results[0].room_name == "露天風呂付き和室"
    assert "hotelId=1679128" in results[0].source_url


@pytest.mark.asyncio
async def test_area_search_demo_returns_price_sorted_candidates() -> None:
    service = TripAreaSearchService(Settings(_env_file=None, demo_mode=True))

    response = await service.search(_request())

    assert response.searched_stays == 4
    assert len(response.results) == 3
    assert response.results == sorted(response.results, key=lambda item: item.display_price)
    assert response.warnings == ["デモモードの合成料金です"]
