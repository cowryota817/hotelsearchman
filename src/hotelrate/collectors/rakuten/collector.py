from __future__ import annotations

from collections import Counter
from datetime import timedelta
from decimal import Decimal
from typing import Any

import httpx

from hotelrate.collectors.base import BaseCollector
from hotelrate.collectors.errors import (
    AccessBlockedError,
    CollectorConfigurationError,
    ParseFailedError,
)
from hotelrate.schemas import ChildStayCategory, Platform, RawRateOffer, SearchRequest


class RakutenCollector(BaseCollector):
    """Collect verified stay totals from Rakuten Travel's official API."""

    platform = Platform.RAKUTEN
    ENDPOINT = (
        "https://openapi.rakuten.co.jp/engine/api/Travel/"
        "VacantHotelSearch/20170426"
    )

    async def fetch_rates(self, request: SearchRequest) -> list[RawRateOffer]:
        if self.settings.demo_mode:
            return [self.build_demo_offer(request, low=120, high=300)]
        self._require_configuration(request)

        # The API exposes the first night's dailyCharge. Confirm the whole stay
        # first, then match the same room/plan across one-night queries and sum it.
        full_payload = await self._fetch_payload(
            request=request,
            checkin=request.checkin,
            checkout=request.checkout,
        )
        available_plans = self._parse_plan_rows(full_payload)
        if not available_plans:
            return []

        nightly_rows: list[dict[tuple[str, str], dict[str, Any]]] = []
        stay_date = request.checkin
        while stay_date < request.checkout:
            payload = await self._fetch_payload(
                request=request,
                checkin=stay_date,
                checkout=stay_date + timedelta(days=1),
            )
            rows = self._parse_plan_rows(payload)
            nightly_rows.append({self._plan_key(row): row for row in rows})
            stay_date += timedelta(days=1)

        offers: list[RawRateOffer] = []
        for plan in available_plans:
            key = self._plan_key(plan)
            matched = [rows.get(key) for rows in nightly_rows]
            if not matched or any(row is None for row in matched):
                continue
            daily_totals = [self._decimal(row.get("total")) for row in matched if row]
            if len(daily_totals) != len(nightly_rows) or any(value is None for value in daily_totals):
                continue
            final_price = sum((value for value in daily_totals if value is not None), Decimal("0"))
            if final_price <= 0:
                continue
            source_url = str(plan.get("reserve_url") or request.platform_url or "").strip() or None
            offers.append(
                RawRateOffer(
                    platform=self.platform,
                    platform_hotel_id=request.platform_hotel_id,
                    room_name=str(plan.get("room_name") or "楽天トラベル掲載客室"),
                    meal_plan=self._meal_label(plan),
                    cancellation_policy=None,
                    currency="JPY",
                    base_price=final_price,
                    tax_fee=Decimal("0"),
                    final_price=final_price,
                    checkin=request.checkin,
                    checkout=request.checkout,
                    adults=request.adults,
                    children=request.children,
                    source_url=source_url,
                    raw_payload={
                        "mode": "rakuten_api",
                        "price_basis": "stay_total",
                        "plan_id": plan.get("plan_id"),
                        "room_class": plan.get("room_class"),
                        "plan_name": plan.get("plan_name"),
                        "daily_totals": [str(value) for value in daily_totals],
                        "tax_included": "api_total",
                    },
                )
            )
        return offers

    def _require_configuration(self, request: SearchRequest) -> None:
        if (
            not self.settings.rakuten_application_id.strip()
            or not self.settings.rakuten_access_key.strip()
        ):
            raise CollectorConfigurationError(
                "楽天APIのApplication IDまたはAccess Keyが未設定です"
            )
        if not request.platform_hotel_id.isdigit():
            raise CollectorConfigurationError("楽天トラベルの施設番号を登録してください")
        if request.currency.upper() != "JPY":
            raise CollectorConfigurationError("楽天トラベルAPIはJPY検索で使用してください")
        if request.children and len(request.children_categories) != request.children:
            raise CollectorConfigurationError(
                "楽天検索には子ども全員の食事・布団区分が必要です"
            )

    async def _fetch_payload(
        self,
        *,
        request: SearchRequest,
        checkin,
        checkout,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "applicationId": self.settings.rakuten_application_id.strip(),
            "format": "json",
            "formatVersion": 2,
            "hotelNo": request.platform_hotel_id,
            "checkinDate": checkin.isoformat(),
            "checkoutDate": checkout.isoformat(),
            "adultNum": request.adults,
            "roomNum": 1,
            "searchPattern": 1,
            "responseType": "large",
            "hits": 30,
        }
        params.update(self._child_params(request))
        affiliate_id = self.settings.rakuten_affiliate_id.strip()
        if affiliate_id:
            params["affiliateId"] = affiliate_id
        try:
            async with httpx.AsyncClient(timeout=self.settings.request_timeout_seconds) as client:
                response = await client.get(
                    self.ENDPOINT,
                    params=params,
                    headers={"accessKey": self.settings.rakuten_access_key.strip()},
                )
        except httpx.HTTPError as exc:
            raise AccessBlockedError(f"楽天APIへの接続に失敗しました: {exc}") from exc

        if response.status_code == 404:
            return {}
        if response.status_code in {401, 403, 429}:
            raise AccessBlockedError(
                f"楽天APIがリクエストを拒否しました（HTTP {response.status_code}）"
            )
        if response.status_code >= 400:
            raise ParseFailedError(
                f"楽天APIエラー（HTTP {response.status_code}）: {response.text[:160]}"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ParseFailedError("楽天APIのJSONを解析できませんでした") from exc
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _child_params(request: SearchRequest) -> dict[str, int]:
        counts = Counter(request.children_categories)
        return {
            "upClassNum": counts[ChildStayCategory.ELEMENTARY_UPPER],
            "lowClassNum": counts[ChildStayCategory.ELEMENTARY_LOWER],
            "infantWithMBNum": counts[ChildStayCategory.INFANT_MEAL_BED],
            "infantWithMNum": counts[ChildStayCategory.INFANT_MEAL_ONLY],
            "infantWithBNum": counts[ChildStayCategory.INFANT_BED_ONLY],
            "infantWithoutMBNum": counts[ChildStayCategory.INFANT_NO_MEAL_BED],
        }

    @classmethod
    def _parse_plan_rows(cls, payload: dict[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for node in cls._walk(payload):
            basic = node.get("roomBasicInfo")
            daily = node.get("dailyCharge")
            if not isinstance(basic, dict) or not isinstance(daily, dict):
                continue
            total = cls._decimal(daily.get("total"))
            if total is None or total <= 0:
                continue
            rows.append(
                {
                    "room_class": str(basic.get("roomClass") or "").strip(),
                    "room_name": str(basic.get("roomName") or "").strip(),
                    "plan_id": str(basic.get("planId") or "").strip(),
                    "plan_name": str(basic.get("planName") or "").strip(),
                    "reserve_url": basic.get("reserveUrl"),
                    "breakfast": basic.get("withBreakfastFlag"),
                    "dinner": basic.get("withDinnerFlag"),
                    "total": total,
                }
            )
        return rows

    @staticmethod
    def _walk(value: Any):
        if isinstance(value, dict):
            yield value
            for child in value.values():
                yield from RakutenCollector._walk(child)
        elif isinstance(value, list):
            for child in value:
                yield from RakutenCollector._walk(child)

    @staticmethod
    def _decimal(value: Any) -> Decimal | None:
        try:
            return Decimal(str(value).replace(",", ""))
        except Exception:
            return None

    @staticmethod
    def _plan_key(row: dict[str, Any]) -> tuple[str, str]:
        plan_id = str(row.get("plan_id") or row.get("plan_name") or "").strip()
        room_class = str(row.get("room_class") or row.get("room_name") or "").strip()
        return plan_id, room_class

    @staticmethod
    def _meal_label(row: dict[str, Any]) -> str:
        breakfast = str(row.get("breakfast")) == "1"
        dinner = str(row.get("dinner")) == "1"
        if breakfast and dinner:
            return "朝食・夕食付き"
        if breakfast:
            return "朝食付き"
        if dinner:
            return "夕食付き"
        return "食事なし"
