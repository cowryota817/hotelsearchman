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


def test_registry_lists_and_upserts_entries_atomically(tmp_path) -> None:
    path = _write_registry(tmp_path)
    registry = HotelRegistry(path)

    saved = registry.upsert(
        {
            "name": "新しい宿",
            "city": "高山",
            "aliases": ["New Inn"],
            "strict": True,
            "urls": {"agoda": "https://www.agoda.com/new-inn/hotel/takayama-jp.html"},
        }
    )

    assert saved["name"] == "新しい宿"
    assert [entry["name"] for entry in registry.list_entries()] == [
        "下呂温泉 小川屋",
        "新しい宿",
    ]
    payload = json.loads((tmp_path / "hotels.json").read_text(encoding="utf-8"))
    assert payload["hotels"][1]["urls"] == {
        "agoda": "https://www.agoda.com/new-inn/hotel/takayama-jp.html"
    }


def test_registry_upsert_replaces_same_name_and_rejects_wrong_domain(tmp_path) -> None:
    registry = HotelRegistry(_write_registry(tmp_path))
    registry.upsert(
        {
            "name": "下呂温泉 小川屋",
            "city": "下呂",
            "urls": {"trip": "https://www.trip.com/hotels/detail/?hotelId=1679128"},
        }
    )

    entries = registry.list_entries()
    assert len(entries) == 1
    assert entries[0]["urls"]["trip"].endswith("hotelId=1679128")

    with pytest.raises(ValueError, match="Agoda欄: example.com"):
        registry.upsert(
            {
                "name": "危険な登録",
                "urls": {"agoda": "https://example.com/not-agoda"},
            }
        )


def test_registry_accepts_japanese_google_hotels_domain(tmp_path) -> None:
    registry = HotelRegistry(str(tmp_path / "hotels.json"))

    saved = registry.upsert(
        {
            "name": "日本向けGoogle掲載宿",
            "city": "京都",
            "urls": {
                "google_hotels": "https://www.google.co.jp/travel/hotels/entity/example"
            },
        }
    )

    assert saved["urls"]["google_hotels"].startswith("https://www.google.co.jp/")


def test_registry_accepts_rakuten_url_and_facility_number(tmp_path) -> None:
    registry = HotelRegistry(str(tmp_path / "hotels.json"))

    saved = registry.upsert(
        {
            "name": "楽天掲載宿",
            "city": "金沢",
            "urls": {
                "rakuten": "https://travel.rakuten.co.jp/HOTEL/123456/123456.html"
            },
            "ids": {"rakuten": "123456"},
        }
    )

    assert saved["ids"] == {"rakuten": "123456"}
    assert saved["urls"]["rakuten"].startswith("https://travel.rakuten.co.jp/")
    match = registry.resolve(hotel_name="楽天掲載宿", city="金沢")
    assert match is not None
    assert match.ids == {"rakuten": "123456"}


def test_registry_rejects_invalid_rakuten_facility_number(tmp_path) -> None:
    registry = HotelRegistry(str(tmp_path / "hotels.json"))

    with pytest.raises(ValueError, match="1～10桁の数字"):
        registry.upsert(
            {
                "name": "誤った施設番号",
                "ids": {"rakuten": "12A34"},
            }
        )


def test_registry_extracts_rakuten_facility_number_from_detail_url(tmp_path) -> None:
    registry = HotelRegistry(str(tmp_path / "hotels.json"))

    saved = registry.upsert(
        {
            "name": "URLだけで登録する宿",
            "urls": {
                "rakuten": "https://travel.rakuten.co.jp/HOTEL/98765/98765.html"
            },
        }
    )

    assert saved["ids"] == {"rakuten": "98765"}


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


@pytest.mark.asyncio
async def test_rakuten_known_id_skips_cleanly_when_credentials_are_missing(monkeypatch) -> None:
    service = LiveQuoteService(Settings(_env_file=None, demo_mode=False))

    async def fail_discovery(**kwargs):
        raise AssertionError("Rakuten official API must not run URL discovery")

    monkeypatch.setattr(service.discovery, "discover", fail_discovery)
    response = await service.quote(
        LiveQuoteRequest(
            hotel_name="楽天掲載宿",
            checkin=date(2026, 9, 13),
            checkout=date(2026, 9, 15),
            platforms=[Platform.RAKUTEN],
            known_ids={"rakuten": "123456"},
            verified_urls_only=True,
        )
    )

    assert response.results[0].platform == Platform.RAKUTEN
    assert response.results[0].status == QuoteStatus.SKIPPED
    assert "Application ID" in response.results[0].diagnosis
