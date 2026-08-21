"""Run a consecutive-stay price comparison from a terminal."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date
from pathlib import Path

from hotelrate.config import Settings
from hotelrate.schemas import DateWindowQuoteRequest, Platform, QuoteStatus
from hotelrate.services import LiveQuoteService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="指定期間内の連泊候補を1日ずつずらして料金比較します。",
    )
    parser.add_argument("--hotel", required=True, help="ホテル名")
    parser.add_argument("--city", default="", help="都市・地域名")
    parser.add_argument("--window-start", required=True, help="最早チェックイン日 (YYYY-MM-DD)")
    parser.add_argument("--window-end", required=True, help="最遅チェックアウト日 (YYYY-MM-DD)")
    parser.add_argument("--nights", type=int, default=2, help="宿泊数 (default: 2)")
    parser.add_argument("--adults", type=int, default=2, help="大人人数 (default: 2)")
    parser.add_argument("--children", type=int, default=0, help="子ども人数 (default: 0)")
    parser.add_argument("--currency", default="JPY", help="通貨 (default: JPY)")
    parser.add_argument(
        "--platforms",
        default="trip,booking,agoda,google_hotels",
        help="カンマ区切りの予約サイト",
    )
    parser.add_argument("--trip-url", help="確認済みTrip.comホテル詳細URL")
    parser.add_argument("--booking-url", help="確認済みBooking.comホテル詳細URL")
    parser.add_argument("--agoda-url", help="確認済みAgodaホテル詳細URL")
    parser.add_argument("--google-url", help="確認済みGoogle Hotels URL")
    parser.add_argument(
        "--verified-urls-only",
        action="store_true",
        help="確認済みURLがない予約サイトを検索しない",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="実サイトを検索する（省略時はデモ料金）",
    )
    parser.add_argument("--out", type=Path, help="結果JSONの保存先")
    return parser.parse_args()


def _platforms(value: str) -> list[Platform]:
    try:
        return [Platform(item.strip()) for item in value.split(",") if item.strip()]
    except ValueError as exc:
        choices = ", ".join(platform.value for platform in Platform)
        raise SystemExit(f"未対応の予約サイトです。選択肢: {choices}") from exc


def _known_urls(args: argparse.Namespace) -> dict[str, str]:
    pairs = {
        Platform.TRIP.value: args.trip_url,
        Platform.BOOKING.value: args.booking_url,
        Platform.AGODA.value: args.agoda_url,
        Platform.GOOGLE_HOTELS.value: args.google_url,
    }
    return {platform: url for platform, url in pairs.items() if url}


def _price(amount: object, currency: str) -> str:
    return f"{currency} {amount:,.0f}" if currency == "JPY" else f"{currency} {amount:,.2f}"


STATUS_LABELS = {
    QuoteStatus.SUCCESS: "取得成功",
    QuoteStatus.SOLD_OUT: "満室（サイトが売り切れを明示）",
    QuoteStatus.ACCESS_BLOCKED: "アクセス拒否・要ログイン",
    QuoteStatus.PARSE_FAILED: "料金解析失敗",
    QuoteStatus.NO_OFFERS: "料金なし・判定不能",
    QuoteStatus.SKIPPED: "未確認URLのためスキップ",
    QuoteStatus.ERROR: "取得エラー",
    QuoteStatus.UNKNOWN: "判定不能",
}


def print_result(response) -> None:
    print(f"\n{response.request.hotel_name} — {response.request.nights}泊の候補")
    print("チェックイン  チェックアウト  最安サイト       料金")
    print("-" * 60)
    for stay in response.stays:
        if stay.best_offer:
            offer = stay.best_offer
            price = _price(offer.final_price, offer.currency)
            print(
                f"{stay.checkin}    {stay.checkout}    "
                f"{offer.platform.value:<15} {price}"
            )
        else:
            print(f"{stay.checkin}    {stay.checkout}    {'料金取得なし':<15} -")

    print("-" * 60)
    if response.best_overall:
        best = response.best_overall
        print(
            f"期間内最安: {best.checkin} ～ {best.checkout} / "
            f"{best.platform.value} / {_price(best.final_price, best.currency)}"
        )
    else:
        print("期間内で比較可能な料金は見つかりませんでした。")

    print("\nサイト別取得状況:")
    for stay in response.stays:
        print(f"{stay.checkin} ～ {stay.checkout}")
        for platform, status in stay.statuses.items():
            label = STATUS_LABELS.get(status, STATUS_LABELS[QuoteStatus.UNKNOWN])
            print(f"- {platform}: {label}")


async def run(args: argparse.Namespace) -> int:
    settings = Settings(_env_file=".env", demo_mode=not args.live)
    service = LiveQuoteService(settings)
    request = DateWindowQuoteRequest(
        hotel_name=args.hotel,
        city=args.city,
        window_start=date.fromisoformat(args.window_start),
        window_end=date.fromisoformat(args.window_end),
        nights=args.nights,
        adults=args.adults,
        children=args.children,
        currency=args.currency.upper(),
        locale=settings.default_locale,
        market=settings.default_market,
        platforms=_platforms(args.platforms),
        known_urls=_known_urls(args),
        verified_urls_only=args.verified_urls_only,
    )
    response = await service.quote_date_window(request)
    print_result(response)
    if args.out:
        args.out.write_text(
            json.dumps(response.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nJSON保存先: {args.out}")
    return 0


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
