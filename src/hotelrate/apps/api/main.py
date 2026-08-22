from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from hotelrate.config import get_settings
from hotelrate.infra.db import get_session
from hotelrate.infra.repository import RateRepository
from hotelrate.logging import configure_logging
from hotelrate.schemas import (
    BatchQuoteRequest,
    BatchQuoteResponse,
    DateWindowQuoteRequest,
    DateWindowQuoteResponse,
    LiveQuoteRequest,
    Platform,
    TripAreaSearchRequest,
    TripAreaSearchResponse,
)
from hotelrate.services import LiveQuoteService, TripAreaSearchService
from hotelrate.services.hotel_registry import HotelRegistry

configure_logging()

app = FastAPI(
    title="Hotel Rate API",
    version="0.1.0",
    description="Multi-source hotel price snapshots and query API",
)
live_quote_service = LiveQuoteService()
trip_area_search_service = TripAreaSearchService()
settings = get_settings()
hotel_registry = HotelRegistry(settings.hotel_registry_path)
static_dir = Path(__file__).with_name("static")
app.mount("/assets", StaticFiles(directory=static_dir), name="assets")


class HotelRegistryPayload(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    city: str = Field(default="", max_length=100)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    strict: bool = True
    urls: dict[str, str] = Field(default_factory=dict)
    ids: dict[str, str] = Field(default_factory=dict)
    unavailable_platforms: dict[str, str] = Field(default_factory=dict)


@app.get("/", include_in_schema=False)
async def web_app() -> FileResponse:
    return FileResponse(static_dir / "index.html")


@app.get("/api/hotels")
async def list_registered_hotels() -> dict:
    return {"hotels": hotel_registry.list_entries()}


@app.post("/api/hotels", status_code=201)
async def register_hotel(payload: HotelRegistryPayload) -> dict:
    try:
        hotel = hotel_registry.upsert(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"hotel": hotel}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/rates/search")
async def search_rates(
    city: str = Query(..., min_length=1),
    checkin: date = Query(...),
    checkout: date = Query(...),
    adults: int = Query(2, ge=1, le=8),
    children: int = Query(0, ge=0, le=6),
    limit: int = Query(200, ge=1, le=1000),
    session: AsyncSession = Depends(get_session),
) -> dict:
    repo = RateRepository(session)
    items = await repo.fetch_latest_rates(
        city=city,
        checkin=checkin.isoformat(),
        checkout=checkout.isoformat(),
        adults=adults,
        children=children,
        limit=limit,
    )
    return {"count": len(items), "items": items}


@app.get("/rates/best")
async def best_rates(
    city: str = Query(..., min_length=1),
    checkin: date = Query(...),
    checkout: date = Query(...),
    adults: int = Query(2, ge=1, le=8),
    children: int = Query(0, ge=0, le=6),
    limit: int = Query(100, ge=1, le=1000),
    session: AsyncSession = Depends(get_session),
) -> dict:
    repo = RateRepository(session)
    items = await repo.fetch_best_rates(
        city=city,
        checkin=checkin.isoformat(),
        checkout=checkout.isoformat(),
        adults=adults,
        children=children,
        limit=limit,
    )
    return {"count": len(items), "items": items}


@app.get("/rates/history/{hotel_id}")
async def rate_history(
    hotel_id: UUID,
    checkin: date = Query(...),
    checkout: date = Query(...),
    adults: int = Query(2, ge=1, le=8),
    children: int = Query(0, ge=0, le=6),
    platform: Platform | None = Query(default=None),
    limit: int = Query(500, ge=1, le=2000),
    session: AsyncSession = Depends(get_session),
) -> dict:
    repo = RateRepository(session)
    items = await repo.fetch_rate_history(
        hotel_id=str(hotel_id),
        checkin=checkin.isoformat(),
        checkout=checkout.isoformat(),
        adults=adults,
        children=children,
        platform=platform,
        limit=limit,
    )
    return {"count": len(items), "items": items}


@app.post("/meta/quote")
async def meta_quote(payload: LiveQuoteRequest) -> dict:
    response = await live_quote_service.quote(payload)
    return response.model_dump()


@app.post("/meta/quote/batch")
async def meta_quote_batch(payload: BatchQuoteRequest) -> BatchQuoteResponse:
    """Batch-crawl multiple hotels concurrently."""
    response = await live_quote_service.batch_quote(payload)
    return response


@app.post("/meta/quote/date-window")
async def meta_quote_date_window(payload: DateWindowQuoteRequest) -> DateWindowQuoteResponse:
    """Compare every consecutive stay fully contained in a date window."""
    return await live_quote_service.quote_date_window(payload)


@app.post("/meta/search/trip-area")
async def trip_area_search(payload: TripAreaSearchRequest) -> TripAreaSearchResponse:
    """Find the cheapest Trip.com hotel candidates across a date window."""
    return await trip_area_search_service.search(payload)
