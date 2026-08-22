from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from hotelrate.collectors.errors import CollectorConfigurationError
from hotelrate.collectors.rakuten.collector import RakutenCollector
from hotelrate.config import Settings
from hotelrate.schemas import ChildStayCategory, SearchRequest


def _request(*, children: int = 0) -> SearchRequest:
    categories = (
        [ChildStayCategory.ELEMENTARY_LOWER, ChildStayCategory.INFANT_NO_MEAL_BED]
        if children
        else []
    )
    return SearchRequest(
        platform_hotel_id="123456",
        platform_url="https://travel.rakuten.co.jp/HOTEL/123456/123456.html",
        checkin=date(2026, 9, 13),
        checkout=date(2026, 9, 15),
        adults=2,
        children=children,
        children_ages=[8, 3] if children else [],
        children_categories=categories,
        currency="JPY",
    )


def _payload(total: str) -> dict:
    return {
        "hotels": [
            {
                "hotel": [
                    {
                        "roomInfo": [
                            {
                                "roomBasicInfo": {
                                    "roomClass": "R1",
                                    "roomName": "露天風呂付き和室",
                                    "planId": "P1",
                                    "planName": "朝食付きプラン",
                                    "withBreakfastFlag": 1,
                                    "withDinnerFlag": 0,
                                    "reserveUrl": "https://travel.rakuten.co.jp/example",
                                },
                                "dailyCharge": {"total": total},
                            }
                        ]
                    }
                ]
            }
        ]
    }


@pytest.mark.asyncio
async def test_rakuten_collector_sums_same_plan_across_each_night(monkeypatch) -> None:
    collector = RakutenCollector(
        Settings(
            _env_file=None,
            demo_mode=False,
            rakuten_application_id="app-id",
            rakuten_access_key="access-key",
        )
    )
    request = _request()
    payloads = iter([_payload("10000"), _payload("10000"), _payload("12000")])
    calls: list[tuple[date, date]] = []

    async def fake_fetch_payload(*, request, checkin, checkout):
        calls.append((checkin, checkout))
        return next(payloads)

    monkeypatch.setattr(collector, "_fetch_payload", fake_fetch_payload)

    offers = await collector.fetch_rates(request)

    assert len(offers) == 1
    assert offers[0].final_price == Decimal("22000")
    assert offers[0].meal_plan == "朝食付き"
    assert offers[0].raw_payload["plan_name"] == "朝食付きプラン"
    assert offers[0].raw_payload["price_basis"] == "stay_total"
    assert offers[0].raw_payload["daily_totals"] == ["10000", "12000"]
    assert calls == [
        (date(2026, 9, 13), date(2026, 9, 15)),
        (date(2026, 9, 13), date(2026, 9, 14)),
        (date(2026, 9, 14), date(2026, 9, 15)),
    ]


def test_rakuten_child_categories_map_to_official_parameters() -> None:
    params = RakutenCollector._child_params(_request(children=2))

    assert params == {
        "upClassNum": 0,
        "lowClassNum": 1,
        "infantWithMBNum": 0,
        "infantWithMNum": 0,
        "infantWithBNum": 0,
        "infantWithoutMBNum": 1,
    }


@pytest.mark.asyncio
async def test_rakuten_collector_requires_credentials() -> None:
    collector = RakutenCollector(Settings(_env_file=None, demo_mode=False))

    with pytest.raises(CollectorConfigurationError, match="Application ID"):
        await collector.fetch_rates(_request())


@pytest.mark.asyncio
async def test_rakuten_collector_drops_plan_missing_on_one_night(monkeypatch) -> None:
    collector = RakutenCollector(
        Settings(
            _env_file=None,
            demo_mode=False,
            rakuten_application_id="app-id",
            rakuten_access_key="access-key",
        )
    )
    payloads = iter([_payload("10000"), _payload("10000"), {}])

    async def fake_fetch_payload(*, request, checkin, checkout):
        return next(payloads)

    monkeypatch.setattr(collector, "_fetch_payload", fake_fetch_payload)

    assert await collector.fetch_rates(_request()) == []
