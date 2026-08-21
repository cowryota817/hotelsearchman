from __future__ import annotations

from decimal import Decimal


def detect_change(
    previous: dict | None,
    current: dict,
    drop_percent: Decimal,
) -> tuple[str, str]:
    """Classify a price-monitor snapshot change."""
    current_best = current.get("best")
    previous_best = previous.get("best") if previous else None
    if previous is None:
        return "baseline", "初回の基準料金を保存しました。"
    if not previous_best and current_best:
        return "availability_found", "前回は取得できなかった空室料金が見つかりました。"
    if previous_best and not current_best:
        return "availability_lost", "前回取得できた料金が今回は見つかりませんでした。"
    if not previous_best and not current_best:
        return "no_change", "今回も比較可能な料金はありません。"

    old_key = (
        previous_best.get("checkin"),
        previous_best.get("checkout"),
        previous_best.get("platform"),
        previous_best.get("room_name"),
        previous_best.get("meal_plan"),
        previous_best.get("cancellation_policy"),
        previous_best.get("price_basis"),
    )
    new_key = (
        current_best.get("checkin"),
        current_best.get("checkout"),
        current_best.get("platform"),
        current_best.get("room_name"),
        current_best.get("meal_plan"),
        current_best.get("cancellation_policy"),
        current_best.get("price_basis"),
    )
    if old_key != new_key:
        return "best_changed", "最安の日程、サイト、またはプラン条件が変わりました。"

    old_price = Decimal(str(previous_best["final_price"]))
    new_price = Decimal(str(current_best["final_price"]))
    if old_price > 0 and new_price < old_price:
        drop = ((old_price - new_price) / old_price * Decimal("100")).quantize(
            Decimal("0.01")
        )
        if drop >= drop_percent:
            return "price_drop", f"同じ条件の料金が{old_price}から{new_price}へ{drop}%下がりました。"
    return "no_change", "前回から通知対象の変化はありません。"
