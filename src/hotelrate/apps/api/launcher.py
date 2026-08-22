from __future__ import annotations

import argparse
import threading
import webbrowser

import uvicorn


def _open_browser(url: str) -> None:
    webbrowser.open(url, new=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="ホテル料金サーチのローカル画面を起動します。")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    display_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
    url = f"http://{display_host}:{args.port}"
    print(f"ホテル料金サーチを起動します: {url}")
    print("終了するときは PowerShell で Ctrl+C を押してください。")
    if not args.no_browser:
        timer = threading.Timer(1.2, _open_browser, args=(url,))
        timer.daemon = True
        timer.start()
    uvicorn.run("hotelrate.apps.api.main:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
