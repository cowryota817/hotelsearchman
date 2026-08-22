from __future__ import annotations

from decimal import Decimal

from hotelrate.services.price_monitor import detect_change


def _snapshot(price: str | None, *, platform: str = "trip", checkin: str = "2026-09-15") -> dict:
    best = None
    if price is not None:
        best = {
            "final_price": price,
            "platform": platform,
            "checkin": checkin,
            "checkout": "2026-09-17",
            "room_name": "Standard Room",
            "meal_plan": "Room only",
            "cancellation_policy": "Free cancellation",
            "price_basis": "stay_total",
        }
    return {"best": best}


def test_monitor_creates_baseline_on_first_run() -> None:
    event, _ = detect_change(None, _snapshot("33000"), Decimal("0"))

    assert event == "baseline"


def test_monitor_detects_new_availability() -> None:
    event, _ = detect_change(_snapshot(None), _snapshot("33000"), Decimal("0"))

    assert event == "availability_found"


def test_monitor_detects_price_drop_above_threshold() -> None:
    event, message = detect_change(
        _snapshot("40000"),
        _snapshot("36000"),
        Decimal("5"),
    )

    assert event == "price_drop"
    assert "10.00%" in message


def test_monitor_ignores_price_drop_below_threshold() -> None:
    event, _ = detect_change(
        _snapshot("40000"),
        _snapshot("39000"),
        Decimal("5"),
    )

    assert event == "no_change"


def test_monitor_detects_best_platform_change() -> None:
    event, _ = detect_change(
        _snapshot("33000", platform="trip"),
        _snapshot("34000", platform="agoda"),
        Decimal("0"),
    )

    assert event == "best_changed"


def test_monitor_does_not_call_a_different_plan_a_price_drop() -> None:
    previous = _snapshot("40000")
    current = _snapshot("30000")
    current["best"]["meal_plan"] = "Breakfast included"

    event, _ = detect_change(previous, current, Decimal("0"))

    assert event == "best_changed"
