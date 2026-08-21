from __future__ import annotations

import json
from datetime import date

import pytest

from hotelrate.config import Settings
from hotelrate.schemas import LiveQuoteRequest, Platform, QuoteStatus
from hotelrate.services.hotel_registry import HotelRegistry
from hotelrate.services.live_quote_service import LiveQuoteService


def _write_registry(tmp_path) -> str:
    path = tmp_path / "hotels.json"
    path.write_text(
        json.dumps(
            {
                "hotels": [
                    {
                        "name": "下呂温泉 小川屋",
                        "city": "下呂",
                        "aliases": ["小川屋", "Gero Onsen Ogawaya"],
                        "strict": True,
                        "unavailable_platforms": {
                            "booking": "No verified main-property listing",
                        },
                        "urls": {
                            "trip": "https://jp.trip.com/hotels/gero-hotel-detail-1/ogawaya/",
                            "booking": "https://example.com/not-booking",
                        },
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return str(path)


def test_registry_resolves_alias_and_validates_domains(tmp_path) -> None:
    registry = HotelRegistry(_write_registry(tmp_path))

    match = registry.resolve(hotel_name="小川屋", city="下呂市")

    assert match is not None
    assert match.canonical_name == "下呂温泉 小川屋"
    assert match.strict is True
    assert set(match.urls) == {"trip"}
    assert match.unavailable_platforms == {
        "booking": "No verified main-property listing",
    }


def test_registry_does_not_match_a_different_city(tmp_path) -> None:
    registry = HotelRegistry(_write_registry(tmp_path))

    assert registry.resolve(hotel_name="小川屋", city="京都") is None


@pytest.mark.asyncio
async def test_strict_registry_skips_platform_without_verified_url(tmp_path, monkeypatch) -> None:
    settings = Settings(
        _env_file=None,
        demo_mode=False,
        hotel_registry_path=_write_registry(tmp_path),
    )
    service = LiveQuoteService(settings)

    async def fail_discovery(**kwargs):
        raise AssertionError("URL discovery must not run for an unverified platform")

    monkeypatch.setattr(service.discovery, "discover", fail_discovery)
    request = LiveQuoteRequest(
        hotel_name="下呂温泉 小川屋",
        city="下呂",
        checkin=date(2026, 9, 13),
        checkout=date(2026, 9, 15),
        platforms=[Platform.BOOKING],
    )

    response = await service.quote(request)

    assert response.results[0].platform == Platform.BOOKING
    assert response.results[0].status == QuoteStatus.NOT_LISTED
    assert response.results[0].diagnosis == "No verified main-property listing"
    assert response.results[0].attempts == []
