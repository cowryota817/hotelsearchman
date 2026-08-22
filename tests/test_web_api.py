from fastapi.testclient import TestClient

from hotelrate.apps.api import main
from hotelrate.services.hotel_registry import HotelRegistry


def test_web_root_and_hotel_registry_api(tmp_path, monkeypatch) -> None:
    registry = HotelRegistry(str(tmp_path / "hotels.json"))
    monkeypatch.setattr(main, "hotel_registry", registry)
    client = TestClient(main.app)

    root = client.get("/")
    assert root.status_code == 200
    assert "ホテル料金サーチ" in root.text

    created = client.post(
        "/api/hotels",
        json={
            "name": "テスト温泉宿",
            "city": "高山",
            "aliases": ["Test Onsen"],
            "strict": True,
            "urls": {"trip": "https://www.trip.com/hotels/detail/?hotelId=123"},
        },
    )
    assert created.status_code == 201

    listed = client.get("/api/hotels")
    assert listed.status_code == 200
    assert listed.json()["hotels"][0]["name"] == "テスト温泉宿"


def test_hotel_registry_api_rejects_wrong_platform_domain(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main, "hotel_registry", HotelRegistry(str(tmp_path / "hotels.json")))
    client = TestClient(main.app)

    response = client.post(
        "/api/hotels",
        json={
            "name": "危険な登録",
            "city": "東京",
            "urls": {"agoda": "https://example.com/wrong-hotel"},
        },
    )

    assert response.status_code == 422
    assert "Agoda欄: example.com" in response.json()["detail"]
