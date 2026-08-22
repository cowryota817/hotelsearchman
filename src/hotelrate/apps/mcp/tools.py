"""MCP tool definitions for hotelrate.

Each tool is a thin wrapper around the existing LiveQuoteService.
Progress events are bridged to MCP context notifications.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

from mcp.server.fastmcp import Context, FastMCP

from hotelrate.config import Settings
from hotelrate.schemas import (
    BatchQuoteRequest,
    DateWindowQuoteRequest,
    LiveQuoteRequest,
    Platform,
)
from hotelrate.services import LiveQuoteService

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_VALID_PLATFORMS = {p.value for p in Platform}


def _resolve_platforms(raw: list[str] | None) -> list[Platform] | None:
    """Convert user-supplied platform strings to Platform enums, or None for all."""
    if not raw:
        return None
    result: list[Platform] = []
    for name in raw:
        low = name.strip().lower()
        if low in _VALID_PLATFORMS:
            result.append(Platform(low))
        else:
            raise ValueError(
                f"Unknown platform '{name}'. "
                f"Valid platforms: {sorted(_VALID_PLATFORMS)}"
            )
    return result or None


def _default_dates(
    checkin: str | None,
    checkout: str | None,
    settings: Settings,
) -> tuple[date, date]:
    """Return (checkin, checkout) dates, falling back to settings defaults."""
    if checkin:
        ci = date.fromisoformat(checkin)
    else:
        ci = date.today() + timedelta(days=settings.default_checkin_offset_days)

    if checkout:
        co = date.fromisoformat(checkout)
    else:
        co = ci + timedelta(days=settings.default_length_of_stay)

    if co <= ci:
        raise ValueError(f"checkout ({co}) must be after checkin ({ci})")
    return ci, co


def _build_progress_bridge(
    ctx: Context,
) -> Callable[[str, str, dict[str, Any]], Awaitable[None]]:
    """Create an on_progress callback that forwards events to MCP context."""

    platform_index: dict[str, int] = {}
    total_platforms: int = 0

    async def on_progress(platform_key: str, phase: str, data: dict[str, Any]) -> None:
        nonlocal total_platforms

        if phase == "start":
            idx = len(platform_index)
            platform_index[platform_key] = idx
            total_platforms = max(total_platforms, idx + 1)
            await ctx.info(f"Starting {platform_key} crawl...")

        elif phase == "attempt":
            url = data.get("url", "?")
            ci = data.get("checkin", "")
            co = data.get("checkout", "")
            is_firecrawl = data.get("firecrawl_fallback", False)
            prefix = "[firecrawl fallback] " if is_firecrawl else ""
            await ctx.info(
                f"  {platform_key}: {prefix}trying {url} ({ci} ~ {co})"
            )

        elif phase == "attempt_done":
            n_offers = data.get("offer_count", 0)
            n_struct = data.get("structured_count", 0)
            error = data.get("error")
            if error:
                await ctx.info(f"  {platform_key}: error — {error}")
            else:
                await ctx.info(
                    f"  {platform_key}: {n_struct} structured / {n_offers} total offers"
                )

        elif phase == "done":
            idx = platform_index.get(platform_key, 0)
            success = data.get("success", False)
            diag = data.get("diagnosis", "")
            elapsed = data.get("elapsed", 0)
            status = "done" if success else "failed"
            await ctx.info(
                f"  {platform_key}: {status} ({diag}) [{elapsed:.1f}s]"
            )
            await ctx.report_progress(idx + 1, total_platforms)

    return on_progress


# ---------------------------------------------------------------------------
# Tool registration
# ---------------------------------------------------------------------------


def register_tools(mcp: FastMCP) -> None:
    """Register all hotelrate MCP tools on the given server."""

    @mcp.tool()
    async def hotel_quote(
        ctx: Context,
        hotel_name: str,
        checkin: str | None = None,
        checkout: str | None = None,
        city: str = "",
        adults: int = 2,
        children: int = 0,
        children_ages: list[int] | None = None,
        children_categories: list[str] | None = None,
        currency: str | None = None,
        platforms: list[str] | None = None,
        locale: str | None = None,
        market: str | None = None,
        known_urls: dict[str, str] | None = None,
        known_ids: dict[str, str] | None = None,
        verified_urls_only: bool = False,
    ) -> dict[str, Any]:
        """Get real-time hotel prices from multiple OTA platforms.

        Queries Trip.com, Booking.com, Agoda, Google Hotels, and/or Rakuten Travel for current
        room rates. Returns structured price data including room names, prices,
        taxes, meal plans, and cancellation policies.

        Args:
            hotel_name: Hotel name to search for (e.g. "Park Hyatt Tokyo")
            checkin: Check-in date in YYYY-MM-DD format (default: 7 days from now)
            checkout: Check-out date in YYYY-MM-DD format (default: checkin + 1)
            city: City name to help URL discovery (e.g. "Tokyo")
            adults: Number of adults (1-8, default: 2)
            children: Number of children (0-6, default: 0)
            children_ages: Each child's age at check-in (0-17)
            children_categories: Rakuten child price categories, one per child
            currency: ISO 4217 currency code (default: configured value, initially "JPY")
            platforms: List of platforms to query. Options: "trip", "booking",
                      "agoda", "google_hotels", "rakuten". Default: all enabled platforms.
            locale: BCP 47 locale (default: configured value, initially "ja-JP")
            market: ISO 3166-1 alpha-2 market (default: configured value, initially "JP")
            known_urls: Verified hotel detail URLs keyed by platform name
            known_ids: Verified hotel IDs keyed by platform name (Rakuten facility number)
            verified_urls_only: Skip platforms that do not have a verified hotel URL
        """
        service: LiveQuoteService = ctx.request_context.lifespan_context["service"]
        settings: Settings = ctx.request_context.lifespan_context["settings"]

        # In live mode, block early if preflight detected critical problems
        if not settings.demo_mode:
            preflight_issues: list[dict[str, Any]] = (
                ctx.request_context.lifespan_context.get("preflight_issues", [])
            )
            errors = [i for i in preflight_issues if i["level"] == "error"]
            if errors:
                fix_cmds = [e["fix_command"] for e in errors]
                raise ValueError(
                    "Environment not ready for live mode. "
                    "Please fix the following issues first:\n"
                    + "\n".join(f"  - {e['message']}" for e in errors)
                    + "\n\nFix commands:\n"
                    + "\n".join(f"  {cmd}" for cmd in fix_cmds)
                )

        ci, co = _default_dates(checkin, checkout, settings)
        platform_list = _resolve_platforms(platforms)

        request = LiveQuoteRequest(
            hotel_name=hotel_name,
            city=city,
            checkin=ci,
            checkout=co,
            adults=adults,
            children=children,
            children_ages=children_ages or [],
            children_categories=children_categories or [],
            currency=currency or settings.default_currency,
            platforms=platform_list,
            locale=locale or settings.default_locale,
            market=market or settings.default_market,
            known_urls=known_urls or {},
            known_ids=known_ids or {},
            verified_urls_only=verified_urls_only,
        )

        progress_cb = _build_progress_bridge(ctx)
        response = await service.quote(request, on_progress=progress_cb)
        return response.model_dump(mode="json")

    @mcp.tool()
    async def hotel_date_window_quote(
        ctx: Context,
        hotel_name: str,
        window_start: str,
        window_end: str,
        nights: int = 2,
        city: str = "",
        adults: int = 2,
        children: int = 0,
        children_ages: list[int] | None = None,
        children_categories: list[str] | None = None,
        room_filters: list[str] | None = None,
        currency: str | None = None,
        platforms: list[str] | None = None,
        locale: str | None = None,
        market: str | None = None,
        include_fallback_offers: bool = False,
        known_urls: dict[str, str] | None = None,
        known_ids: dict[str, str] | None = None,
        verified_urls_only: bool = False,
    ) -> dict[str, Any]:
        """Compare every consecutive stay that fits inside a date window.

        For example, 2026-09-14 through 2026-09-18 with nights=2 searches
        09/14-09/16, 09/15-09/17, and 09/16-09/18. One cheapest offer per
        platform is returned for each stay, plus the cheapest offer overall.
        Unstructured fallback prices are excluded in live mode by default.
        When the hotel registry marks a hotel as strict, platforms without a
        verified detail URL are skipped to avoid comparing a different hotel.
        """
        service: LiveQuoteService = ctx.request_context.lifespan_context["service"]
        settings: Settings = ctx.request_context.lifespan_context["settings"]

        if not settings.demo_mode:
            preflight_issues: list[dict[str, Any]] = (
                ctx.request_context.lifespan_context.get("preflight_issues", [])
            )
            errors = [item for item in preflight_issues if item["level"] == "error"]
            if errors:
                raise ValueError(
                    "Environment not ready for live mode.\n"
                    + "\n".join(f"  - {item['message']}" for item in errors)
                )

        request = DateWindowQuoteRequest(
            hotel_name=hotel_name,
            city=city,
            window_start=date.fromisoformat(window_start),
            window_end=date.fromisoformat(window_end),
            nights=nights,
            adults=adults,
            children=children,
            children_ages=children_ages or [],
            children_categories=children_categories or [],
            room_filters=room_filters or [],
            currency=currency or settings.default_currency,
            platforms=_resolve_platforms(platforms),
            locale=locale or settings.default_locale,
            market=market or settings.default_market,
            known_urls=known_urls or {},
            known_ids=known_ids or {},
            verified_urls_only=verified_urls_only,
            include_fallback_offers=include_fallback_offers,
        )
        progress_cb = _build_progress_bridge(ctx)
        response = await service.quote_date_window(request, on_progress=progress_cb)
        return response.model_dump(mode="json")

    @mcp.tool()
    async def hotel_quote_batch(
        ctx: Context,
        hotels: list[dict[str, Any]],
        concurrency: int = 3,
    ) -> dict[str, Any]:
        """Get real-time prices for multiple hotels in parallel.

        Each hotel entry in the list uses the same parameters as hotel_quote.

        Args:
            hotels: List of hotel query dicts. Each must have "hotel_name" and
                    optionally "checkin", "checkout", "city", "adults", "children",
                    "currency", "platforms", "locale".
            concurrency: Max number of hotels to query concurrently (1-10, default: 3)
        """
        service: LiveQuoteService = ctx.request_context.lifespan_context["service"]
        settings: Settings = ctx.request_context.lifespan_context["settings"]

        # In live mode, block early if preflight detected critical problems
        if not settings.demo_mode:
            preflight_issues: list[dict[str, Any]] = (
                ctx.request_context.lifespan_context.get("preflight_issues", [])
            )
            errors = [i for i in preflight_issues if i["level"] == "error"]
            if errors:
                fix_cmds = [e["fix_command"] for e in errors]
                raise ValueError(
                    "Environment not ready for live mode. "
                    "Please fix the following issues first:\n"
                    + "\n".join(f"  - {e['message']}" for e in errors)
                    + "\n\nFix commands:\n"
                    + "\n".join(f"  {cmd}" for cmd in fix_cmds)
                )

        requests: list[LiveQuoteRequest] = []
        for entry in hotels:
            ci, co = _default_dates(
                entry.get("checkin"),
                entry.get("checkout"),
                settings,
            )
            platform_list = _resolve_platforms(entry.get("platforms"))
            requests.append(
                LiveQuoteRequest(
                    hotel_name=entry["hotel_name"],
                    city=entry.get("city", ""),
                    checkin=ci,
                    checkout=co,
                    adults=entry.get("adults", 2),
                    children=entry.get("children", 0),
                    children_ages=entry.get("children_ages", []),
                    children_categories=entry.get("children_categories", []),
                    currency=entry.get("currency", settings.default_currency),
                    platforms=platform_list,
                    locale=entry.get("locale", settings.default_locale),
                    market=entry.get("market", settings.default_market),
                    known_urls=entry.get("known_urls", {}),
                    known_ids=entry.get("known_ids", {}),
                    verified_urls_only=entry.get("verified_urls_only", False),
                )
            )

        batch_request = BatchQuoteRequest(hotels=requests, concurrency=concurrency)
        progress_cb = _build_progress_bridge(ctx)
        response = await service.batch_quote(batch_request, on_progress=progress_cb)
        return response.model_dump(mode="json")

    @mcp.tool()
    async def list_platforms(ctx: Context) -> dict[str, Any]:
        """List all supported OTA platforms and their current status.

        Returns platform names, whether they are enabled, and any relevant
        configuration notes (e.g., Google Hotels being skipped by default).
        """
        settings: Settings = ctx.request_context.lifespan_context["settings"]

        platforms = []
        for p in Platform:
            info: dict[str, Any] = {
                "name": p.value,
                "label": {
                    "trip": "Trip.com",
                    "booking": "Booking.com",
                    "agoda": "Agoda",
                    "google_hotels": "Google Hotels",
                    "rakuten": "楽天トラベル",
                }.get(p.value, p.value),
                "enabled": True,
            }
            if p == Platform.GOOGLE_HOTELS and settings.google_skip:
                info["enabled"] = False
                info["note"] = "Skipped by default (GOOGLE_SKIP=true). Pass platforms=['google_hotels'] to force."
            if p == Platform.RAKUTEN and (
                not settings.rakuten_application_id.strip()
                or not settings.rakuten_access_key.strip()
            ):
                info["enabled"] = False
                info["note"] = "Requires RAKUTEN_APPLICATION_ID and RAKUTEN_ACCESS_KEY."
            platforms.append(info)

        return {
            "platforms": platforms,
            "demo_mode": settings.demo_mode,
            "default_currency": settings.default_currency,
            "default_locale": settings.default_locale,
        }

    @mcp.tool()
    async def health_check(ctx: Context) -> dict[str, Any]:
        """Check system health and configuration status.

        Returns information about the runtime environment including demo mode,
        Playwright availability, Firecrawl connectivity, platform readiness,
        and any preflight issues detected at startup.

        **Recommended first call** — if ``issues`` is non-empty, guide the user
        through the ``setup_commands`` before attempting live crawls.
        """
        settings: Settings = ctx.request_context.lifespan_context["settings"]
        preflight_issues: list[dict[str, Any]] = ctx.request_context.lifespan_context.get(
            "preflight_issues", []
        )

        # Check Playwright availability
        playwright_ok = True
        playwright_note = ""
        try:
            import importlib.util

            playwright_ok = importlib.util.find_spec("playwright") is not None
            browser_target = settings.playwright_browser_channel.strip() or "chromium"
            if playwright_ok:
                playwright_note = (
                    f"channel={settings.playwright_browser_channel}, headless={settings.headless}"
                )
            else:
                playwright_note = (
                    "playwright not installed — "
                    f"run: pip install playwright && playwright install {browser_target}"
                )
        except Exception:
            playwright_ok = False
            browser_target = settings.playwright_browser_channel.strip() or "chromium"
            playwright_note = (
                "playwright not installed — "
                f"run: pip install playwright && playwright install {browser_target}"
            )

        # Check Firecrawl connectivity
        firecrawl_ok = False
        firecrawl_note = ""
        if settings.firecrawl_enabled:
            try:
                import httpx

                async with httpx.AsyncClient(timeout=5) as client:
                    resp = await client.get(f"{settings.firecrawl_base_url}/health")
                    firecrawl_ok = resp.status_code == 200
                    firecrawl_note = f"url={settings.firecrawl_base_url}"
            except Exception as exc:
                firecrawl_note = f"url={settings.firecrawl_base_url}, error={exc}"
        else:
            firecrawl_note = "disabled"

        # Collect fix commands from error/warning-level preflight issues
        setup_commands = [
            issue["fix_command"]
            for issue in preflight_issues
            if issue["level"] in ("error", "warning")
        ]

        return {
            "status": "ok",
            "demo_mode": settings.demo_mode,
            "playwright": {
                "available": playwright_ok,
                "note": playwright_note,
            },
            "firecrawl": {
                "available": firecrawl_ok,
                "enabled": settings.firecrawl_enabled,
                "note": firecrawl_note,
            },
            "platforms": {
                p.value: {
                    "enabled": not (
                        (p == Platform.GOOGLE_HOTELS and settings.google_skip)
                        or (
                            p == Platform.RAKUTEN
                            and (
                                not settings.rakuten_application_id.strip()
                                or not settings.rakuten_access_key.strip()
                            )
                        )
                    ),
                }
                for p in Platform
            },
            "config": {
                "headless": settings.headless,
                "default_locale": settings.default_locale,
                "default_checkin_offset_days": settings.default_checkin_offset_days,
                "default_length_of_stay": settings.default_length_of_stay,
            },
            "issues": preflight_issues,
            "setup_commands": setup_commands,
        }
