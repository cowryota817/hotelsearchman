"""Monitor a hotel's cheapest date-window rate and detect meaningful changes."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from hotelrate.config import Settings
from hotelrate.schemas import DateWindowQuoteRequest, Platform, PriceBasis
from hotelrate.services import LiveQuoteService
from hotelrate.services.price_monitor import detect_change


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ホテル料金を前回値と比較して変化を記録します。")
    parser.add_argument("--hotel", required=True)
    parser.add_argument("--city", default="")
    parser.add_argument("--window-start", required=True)
    parser.add_argument("--window-end", required=True)
    parser.add_argument("--nights", type=int, default=2)
    parser.add_argument("--adults", type=int, default=2)
    parser.add_argument("--children", type=int, default=0)
    parser.add_argument("--currency", default="JPY")
    parser.add_argument(
        "--platforms",
        default="trip,booking,agoda,google_hotels",
        help="カンマ区切りの予約サイト",
    )
    parser.add_argument(
        "--drop-percent",
        type=Decimal,
        default=Decimal("0"),
        help="この割合以上の値下がりだけを通知する (default: 0)",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=Path("reports/price_monitor_state.json"),
    )
    parser.add_argument(
        "--history",
        type=Path,
        default=Path("reports/price_monitor_history.jsonl"),
    )
    parser.add_argument(
        "--alert-file",
        type=Path,
        default=Path("reports/latest_price_alert.txt"),
    )
    parser.add_argument("--demo", action="store_true", help="合成料金で監視処理だけ確認する")
    return parser.parse_args()


def _platforms(value: str) -> list[Platform]:
    try:
        return [Platform(item.strip()) for item in value.split(",") if item.strip()]
    except ValueError as exc:
        choices = ", ".join(platform.value for platform in Platform)
        raise SystemExit(f"未対応の予約サイトです。選択肢: {choices}") from exc


def _read_previous(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _snapshot(response) -> dict:
    best = response.best_overall
    best_payload = None
    if best:
        best_payload = best.model_dump(mode="json")
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "hotel_name": response.request.hotel_name,
        "city": response.request.city,
        "window_start": response.request.window_start.isoformat(),
        "window_end": response.request.window_end.isoformat(),
        "nights": response.request.nights,
        "best": best_payload,
        "stays": [
            {
                "checkin": stay.checkin.isoformat(),
                "checkout": stay.checkout.isoformat(),
                "statuses": {
                    platform: status.value for platform, status in stay.statuses.items()
                },
                "diagnoses": stay.diagnoses,
            }
            for stay in response.stays
        ],
    }


def _format_alert(event: str, message: str, snapshot: dict) -> str:
    lines = [f"[{event}] {snapshot['hotel_name']}", message]
    best = snapshot.get("best")
    if best:
        basis_labels = {
            PriceBasis.STAY_TOTAL.value: "宿泊期間の合計",
            PriceBasis.PER_NIGHT.value: "1泊単価",
            PriceBasis.UNKNOWN.value: "料金単位を確認できず",
        }
        lines.extend(
            [
                f"日程: {best['checkin']} ～ {best['checkout']}",
                f"サイト: {best['platform']}",
                f"料金: {best['currency']} {best['final_price']}",
                f"部屋: {best['room_name']}",
                f"料金単位: {basis_labels.get(best['price_basis'], best['price_basis'])}",
                f"URL: {best.get('source_url') or '-'}",
            ]
        )
    return "\n".join(lines) + "\n"


async def run(args: argparse.Namespace) -> int:
    settings = Settings(_env_file=".env", demo_mode=args.demo)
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
    )
    response = await service.quote_date_window(request)
    current = _snapshot(response)
    previous = _read_previous(args.state)
    event, message = detect_change(previous, current, args.drop_percent)
    alert = _format_alert(event, message, current)

    for path in (args.state, args.history, args.alert_file):
        path.parent.mkdir(parents=True, exist_ok=True)
    args.state.write_text(
        json.dumps(current, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with args.history.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"event": event, **current}, ensure_ascii=False) + "\n")
    args.alert_file.write_text(alert, encoding="utf-8")
    print(alert, end="")
    print(f"履歴: {args.history}")
    return 0


def main() -> int:
    return asyncio.run(run(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
