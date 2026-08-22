from pathlib import Path


STATIC_DIR = Path(__file__).parents[1] / "src" / "hotelrate" / "apps" / "api" / "static"


def test_web_app_assets_exist_and_use_local_api() -> None:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    styles = (STATIC_DIR / "app.css").read_text(encoding="utf-8")

    assert "ホテル料金サーチ" in html
    assert 'fetch(url, options)' in script
    assert '"/api/hotels"' in script
    assert '"/meta/quote/date-window"' in script
    assert "verified_urls_only: true" in script
    assert "children_ages" in script
    assert "children_categories" in script
    assert "known_ids" in script
    assert "room_filters" in script
    assert "露天風呂付き" in html
    assert "宿泊プラン名・客室の補足文" in html
    assert '"/meta/search/trip-area"' in script
    assert "エリアから探す" in html
    assert "楽天トラベル施設番号" in html
    assert 'id="register-rakuten"' in html
    assert "elements.hotelSelect.required = !areaMode" in script
    assert "elements.hotelSelect.disabled = areaMode" in script
    assert "[hidden] { display: none !important; }" in styles
    assert '--font-ui: "Meiryo UI", Meiryo' in styles
    assert "Noto Sans JP" not in styles
    assert "Shippori Mincho" not in styles
    assert "fonts.googleapis.com" not in styles
