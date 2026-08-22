from __future__ import annotations

import argparse
import os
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
    parser.add_argument("--demo", action="store_true", help="合成料金で画面を試します")
    parser.add_argument("--debug", action="store_true", help="Trip.comの取得JSONを保存します")
    args = parser.parse_args()

    display_host = "127.0.0.1" if args.host in {"0.0.0.0", "::"} else args.host
    url = f"http://{display_host}:{args.port}"
    os.environ["DEMO_MODE"] = "true" if args.demo else "false"
    if args.debug:
        os.environ["TRIP_DEBUG_SAVE_JSON"] = "true"
    print(f"ホテル料金サーチを起動します: {url}")
    print("終了するときは PowerShell で Ctrl+C を押してください。")
    if not args.no_browser:
        timer = threading.Timer(1.2, _open_browser, args=(url,))
        timer.daemon = True
        timer.start()
    uvicorn.run("hotelrate.apps.api.main:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
