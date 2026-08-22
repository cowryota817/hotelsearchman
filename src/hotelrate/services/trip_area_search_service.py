from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

from playwright.async_api import BrowserContext, Page, async_playwright

from hotelrate.collectors.trip import TripCollector
from hotelrate.config import Settings, get_settings
from hotelrate.core.market_locale import trip_locale_query_value
from hotelrate.schemas import (
    PriceBasis,
    SearchRequest,
    TripAreaHotel,
    TripAreaSearchRequest,
    TripAreaSearchResponse,
)


class TripAreaSearchService:
    """Find priced Trip.com hotel candidates for every stay in a date window."""

    RESPONSE_PATTERNS = ("hotel", "list", "search", "price", "availability")
    HOTEL_NAME_KEYS = {"hotelname", "hoteldisplayname", "displayname"}
    HOTEL_ID_KEYS = {"hotelid", "masterhotelid"}
    URL_KEYS = {"hotelurl", "detailurl", "url", "jumpurl"}
    ROOM_KEYS = {"roomname", "roomtypename", "displayroomname"}
    PRICE_KEYS = {
        "displayprice",
        "lowestprice",
        "minprice",
        "minroomprice",
        "minpriceaftertax",
        "saleprice",
        "totalprice",
        "price",
        "amount",
    }
    CURRENCY_KEYS = {"currency", "currencycode"}
    POI_SEARCH_URL = "https://www.trip.com/restapi/soa2/14427/poiSearch"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.collector = TripCollector(self.settings)

    async def search(self, request: TripAreaSearchRequest) -> TripAreaSearchResponse:
        stays = self._stay_windows(request)
        if self.settings.demo_mode:
            return self._demo_response(request, stays)

        found: dict[str, TripAreaHotel] = {}
        warnings: list[str] = []
        context_request = SearchRequest(
            platform_hotel_id=request.destination,
            checkin=stays[0][0],
            checkout=stays[0][1],
            adults=request.adults,
            children=request.children,
            children_ages=request.children_ages,
            currency=request.currency,
            locale=request.locale,
        )

        async with async_playwright() as playwright:
            browser, context = await self.collector.open_playwright_context(
                playwright,
                context_request,
            )
            try:
                city_id = await self._resolve_city_id(context, request)
                if city_id is None:
                    warnings.append(
                        f"行き先「{request.destination}」をTrip.comの検索エリアに変換できませんでした"
                    )
                    return TripAreaSearchResponse(
                        request=request,
                        searched_stays=0,
                        results=[],
                        warnings=warnings,
                    )
                for checkin, checkout in stays:
                    page = await context.new_page()
                    url = self._build_search_url(
                        request,
                        checkin,
                        checkout,
                        city_id=city_id,
                    )
                    try:
                        payloads = await self.collector.capture_json_payloads(
                            page=page,
                            url=url,
                            response_patterns=self.RESPONSE_PATTERNS,
                            settle_ms=3500,
                            after_load=self._after_load,
                        )
                        if self.settings.trip_debug_save_json and payloads:
                            self.collector._save_debug_payloads("trip_area", payloads)
                        candidates = self._parse_payloads(
                            payloads,
                            request=request,
                            checkin=checkin,
                            checkout=checkout,
                        )
                        candidates.extend(
                            await self._parse_dom(
                                page,
                                request=request,
                                checkin=checkin,
                                checkout=checkout,
                            )
                        )
                        if not candidates:
                            warnings.append(
                                f"{checkin}～{checkout}: {await self._diagnose_page(page)}"
                            )
                    except Exception as exc:
                        warnings.append(f"{checkin}～{checkout}: {type(exc).__name__}")
                        candidates = []
                    finally:
                        await page.close()

                    if not candidates:
                        warnings.append(f"{checkin}～{checkout}: 料金付きホテルを取得できませんでした")
                    for candidate in candidates:
                        key = candidate.hotel_id or self._normalize(candidate.hotel_name)
                        current = found.get(key)
                        if current is None or candidate.display_price < current.display_price:
                            found[key] = candidate
            finally:
                await self.collector.close_playwright_context(
                    browser=browser,
                    context=context,
                )

        results = sorted(found.values(), key=lambda item: item.display_price)[: request.limit]
        if not results:
            warnings.append(
                "Trip.comの検索一覧から比較可能な料金を取得できませんでした。"
                "ログイン状態またはサイト仕様の変更を確認してください"
            )
        return TripAreaSearchResponse(
            request=request,
            searched_stays=len(stays),
            results=results,
            warnings=list(dict.fromkeys(warnings)),
        )

    @staticmethod
    async def _after_load(page: Page) -> None:
        try:
            await page.wait_for_selector(
                ".hotel-card, [data-testid*='hotel'], a[href*='hotel-detail']",
                timeout=12_000,
            )
        except Exception:
            pass
        for _ in range(3):
            await page.mouse.wheel(0, 950)
            await page.wait_for_timeout(450)

    async def _resolve_city_id(
        self,
        context: BrowserContext,
        request: TripAreaSearchRequest,
    ) -> str | None:
        """Resolve a destination keyword to the numeric city id Trip.com lists require."""
        try:
            response = await context.request.post(
                self.POI_SEARCH_URL,
                headers={
                    "content-type": "application/json",
                    "currency": request.currency.upper(),
                },
                data={
                    "key": request.destination,
                    "mode": "0",
                    "tripType": "RT",
                    "Head": {
                        "Currency": request.currency.upper(),
                        "Locale": request.locale,
                        "Source": "ONLINE",
                        "Channel": "EnglishSite",
                        "ClientID": "hotelsearchman",
                    },
                },
            )
            if not response.ok:
                return None
            payload = await response.json()
        except Exception:
            return None

        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            return None
        for node in self._walk_dicts(results):
            city_id = node.get("cityId")
            if isinstance(city_id, (int, str)) and str(city_id).isdigit():
                if int(city_id) > 0:
                    return str(city_id)
        return None

    @staticmethod
    async def _diagnose_page(page: Page) -> str:
        url = page.url.lower()
        if "signin" in url or "login" in url or "passport" in url:
            return "Trip.comのログイン画面へ移動しました。ログイン状態を更新してください"
        try:
            text = (await page.locator("body").inner_text(timeout=2_000)).lower()
        except Exception:
            text = ""
        if any(token in text for token in ("captcha", "verify you are human", "security check")):
            return "Trip.comの本人確認・アクセス確認が表示されました"
        card_count = await page.locator(".hotel-card, [data-testid*='hotel']").count()
        if card_count:
            return f"ホテル候補{card_count}件を表示しましたが、料金またはホテルIDを解析できませんでした"
        return "Trip.comのホテル一覧が表示されませんでした"

    def _parse_payloads(
        self,
        payloads: list[dict[str, Any]],
        *,
        request: TripAreaSearchRequest,
        checkin: date,
        checkout: date,
    ) -> list[TripAreaHotel]:
        candidates: list[TripAreaHotel] = []
        for payload in payloads:
            data = payload.get("data")
            for node in self._walk_dicts(data):
                candidate = self._candidate_from_node(
                    node,
                    request=request,
                    checkin=checkin,
                    checkout=checkout,
                )
                if candidate is not None:
                    candidates.append(candidate)
        return self._dedupe_candidates(candidates)

    def _candidate_from_node(
        self,
        node: dict[str, Any],
        *,
        request: TripAreaSearchRequest,
        checkin: date,
        checkout: date,
    ) -> TripAreaHotel | None:
        hotel_id = self._find_scalar(node, self.HOTEL_ID_KEYS)
        raw_url = self._find_scalar(node, self.URL_KEYS)
        if not hotel_id and raw_url:
            hotel_id = self._hotel_id_from_url(str(raw_url))
        hotel_name = self._find_scalar(node, self.HOTEL_NAME_KEYS)
        if not hotel_name:
            direct_name = node.get("name")
            if hotel_id and isinstance(direct_name, str):
                hotel_name = direct_name
        price_value = self._find_scalar(node, self.PRICE_KEYS)
        price = self.collector._to_decimal(price_value)
        if not hotel_id or not hotel_name or price is None or price <= 0:
            return None

        currency = str(self._find_scalar(node, self.CURRENCY_KEYS) or request.currency).upper()
        if len(currency) != 3:
            currency = request.currency.upper()
        room_name = self._find_scalar(node, self.ROOM_KEYS)
        source_url = self._detail_url(
            hotel_id=str(hotel_id),
            raw_url=str(raw_url or ""),
            request=request,
            checkin=checkin,
            checkout=checkout,
        )
        return TripAreaHotel(
            hotel_id=str(hotel_id),
            hotel_name=str(hotel_name).strip()[:200],
            checkin=checkin,
            checkout=checkout,
            display_price=price,
            currency=currency,
            price_basis=PriceBasis.UNKNOWN,
            room_name=str(room_name).strip()[:255] if room_name else None,
            source_url=source_url,
        )

    async def _parse_dom(
        self,
        page: Page,
        *,
        request: TripAreaSearchRequest,
        checkin: date,
        checkout: date,
    ) -> list[TripAreaHotel]:
        try:
            rows = await page.eval_on_selector_all(
                ".hotel-card, [data-testid*='hotel'], a[href*='hotel-detail'], a[href*='/hotels/detail']",
                """
                nodes => nodes.slice(0, 80).map(node => {
                  const card = node.matches('.hotel-card, [data-testid*="hotel"]')
                    ? node
                    : node.closest(".hotel-card, [data-testid*='hotel'], [class*='list-item'], li") || node.parentElement;
                  const link = node.matches('a[href]')
                    ? node
                    : card?.querySelector("a[href*='hotel-detail'], a[href*='/hotels/detail']");
                  const heading = card?.querySelector(".hotelName, h2, h3, [data-testid*='name'], [class*='name']");
                  const price = card?.querySelector(".price-highlight, [data-testid*='price'], [class*='price']");
                  return {
                    href: link?.href || link?.getAttribute("href") || "",
                    name: (heading?.textContent || node.textContent || "").trim(),
                    text: (price?.textContent || card?.textContent || node.textContent || "").trim(),
                    hotelId: card?.getAttribute('data-hotel-id') || card?.dataset?.hotelId || ""
                  };
                })
                """,
            )
        except Exception:
            return []

        candidates: list[TripAreaHotel] = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            href = urljoin(page.url, str(row.get("href", "")))
            hotel_id = str(row.get("hotelId", "")) or self._hotel_id_from_url(href)
            name = self._clean_dom_name(str(row.get("name", "")))
            price = self._price_from_text(str(row.get("text", "")))
            if not hotel_id or not name or price is None:
                continue
            candidates.append(
                TripAreaHotel(
                    hotel_id=hotel_id,
                    hotel_name=name,
                    checkin=checkin,
                    checkout=checkout,
                    display_price=price,
                    currency=request.currency.upper(),
                    price_basis=PriceBasis.UNKNOWN,
                    source_url=self._detail_url(
                        hotel_id=hotel_id,
                        raw_url=href,
                        request=request,
                        checkin=checkin,
                        checkout=checkout,
                    ),
                )
            )
        return self._dedupe_candidates(candidates)

    @staticmethod
    def _walk_dicts(value: Any):
        if isinstance(value, dict):
            yield value
            for child in value.values():
                yield from TripAreaSearchService._walk_dicts(child)
        elif isinstance(value, list):
            for child in value:
                yield from TripAreaSearchService._walk_dicts(child)

    @staticmethod
    def _find_scalar(node: dict[str, Any], keys: set[str], depth: int = 0) -> Any | None:
        for key, value in node.items():
            if key.lower() in keys and isinstance(value, (str, int, float, Decimal)):
                return value
        if depth >= 2:
            return None
        for value in node.values():
            if isinstance(value, dict):
                found = TripAreaSearchService._find_scalar(value, keys, depth + 1)
                if found is not None:
                    return found
        return None

    def _detail_url(
        self,
        *,
        hotel_id: str,
        raw_url: str,
        request: TripAreaSearchRequest,
        checkin: date,
        checkout: date,
    ) -> str:
        base = raw_url if raw_url.startswith("http") else "https://www.trip.com/hotels/detail/"
        parsed = urlparse(base)
        query = parse_qs(parsed.query)
        query.update(
            {
                "hotelId": [hotel_id],
                "checkIn": [checkin.isoformat()],
                "checkOut": [checkout.isoformat()],
                "adult": [str(request.adults)],
                "children": [str(request.children)],
                "ages": [",".join(str(age) for age in request.children_ages)],
                "curr": [request.currency.upper()],
                "barcurr": [request.currency.upper()],
                "locale": [trip_locale_query_value(request.locale)],
            }
        )
        return parsed._replace(query=urlencode(query, doseq=True)).geturl()

    @staticmethod
    def _hotel_id_from_url(url: str) -> str:
        parsed = urlparse(url)
        query_id = parse_qs(parsed.query).get("hotelId", [""])[0]
        if query_id:
            return str(query_id)
        match = re.search(r"-hotel-detail-(\d+)", parsed.path.lower())
        return match.group(1) if match else ""

    def _price_from_text(self, text: str) -> Decimal | None:
        patterns = (
            r"(?:JPY|¥|￥)\s*([0-9][0-9,]*)",
            r"([0-9][0-9,]*)\s*円",
        )
        values: list[Decimal] = []
        for pattern in patterns:
            for match in re.findall(pattern, text, flags=re.IGNORECASE):
                value = self.collector._to_decimal(match)
                if value is not None and value >= Decimal("1000"):
                    values.append(value)
        return min(values) if values else None

    @staticmethod
    def _clean_dom_name(value: str) -> str:
        first_line = next((line.strip() for line in value.splitlines() if line.strip()), "")
        return first_line[:200]

    @staticmethod
    def _normalize(value: str) -> str:
        normalized = unicodedata.normalize("NFKC", value).casefold()
        return "".join(char for char in normalized if char.isalnum())

    @classmethod
    def _dedupe_candidates(cls, candidates: list[TripAreaHotel]) -> list[TripAreaHotel]:
        found: dict[str, TripAreaHotel] = {}
        for candidate in candidates:
            key = candidate.hotel_id or cls._normalize(candidate.hotel_name)
            current = found.get(key)
            if current is None or candidate.display_price < current.display_price:
                found[key] = candidate
        return list(found.values())

    @staticmethod
    def _stay_windows(request: TripAreaSearchRequest) -> list[tuple[date, date]]:
        windows = []
        checkin = request.window_start
        while checkin + timedelta(days=request.nights) <= request.window_end:
            windows.append((checkin, checkin + timedelta(days=request.nights)))
            checkin += timedelta(days=1)
        return windows

    @staticmethod
    def _build_search_url(
        request: TripAreaSearchRequest,
        checkin: date,
        checkout: date,
        *,
        city_id: str,
    ) -> str:
        query = urlencode(
            {
                "city": city_id,
                "checkin": checkin.isoformat(),
                "checkout": checkout.isoformat(),
                "adult": request.adults,
                "children": request.children,
                "ages": ",".join(str(age) for age in request.children_ages),
                "curr": request.currency.upper(),
                "barcurr": request.currency.upper(),
                "locale": trip_locale_query_value(request.locale),
            }
        )
        return f"https://www.trip.com/hotels/list?{query}"

    def _demo_response(
        self,
        request: TripAreaSearchRequest,
        stays: list[tuple[date, date]],
    ) -> TripAreaSearchResponse:
        checkin, checkout = stays[0]
        results = [
            TripAreaHotel(
                hotel_id=f"demo-{index}",
                hotel_name=f"{request.destination} デモホテル {label}",
                checkin=checkin + timedelta(days=index - 1),
                checkout=checkout + timedelta(days=index - 1),
                display_price=Decimal(str(amount)),
                currency=request.currency.upper(),
                price_basis=PriceBasis.UNKNOWN,
                source_url="https://www.trip.com/hotels/list",
            )
            for index, (label, amount) in enumerate(
                (("A", 28000), ("B", 33500), ("C", 41000)),
                start=1,
            )
            if checkin + timedelta(days=index - 1) <= stays[-1][0]
        ]
        return TripAreaSearchResponse(
            request=request,
            searched_stays=len(stays),
            results=results,
            warnings=["デモモードの合成料金です"],
        )
