<div align="center">

# hotelsearchman

**指定期間から最安の連泊日程を探せる、5サイト対応ホテル料金比較ツール**

Ask any AI agent: *"Compare prices for Park Hyatt Tokyo"* — it queries
Trip.com, Booking.com, Agoda, Google Hotels & Rakuten Travel and returns normalized results.

[![CI](https://github.com/cowryota817/hotelsearchman/actions/workflows/ci.yml/badge.svg)](https://github.com/cowryota817/hotelsearchman/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP-compatible-5a67d8?logo=data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNCAyNCI+PHBhdGggZD0iTTEyIDJMMiA3bDEwIDUgMTAtNS0xMC01ek0yIDE3bDEwIDUgMTAtNS0xMC01LTEwIDV6TTIgMTJsMTAgNSAxMC01LTEwLTUtMTAgNXoiIGZpbGw9IndoaXRlIi8+PC9zdmc+)](https://modelcontextprotocol.io/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[Quick Start](#quick-start) · [MCP Tools](#mcp-tools) · [Live Mode](#live-mode-setup) · [Architecture](#architecture) · [Contributing](CONTRIBUTING.md)

</div>

---

## Why hotelrate-mcp?

Hotels show different prices on different OTA platforms — sometimes with **20-40% variance** for the exact same room. This project lets AI agents (or scripts) compare prices in real-time:

| | Trip.com | Booking.com | Agoda | Google Hotels | 楽天トラベル |
|---|:---:|:---:|:---:|:---:|:---:|
| Real-time prices | ✅ | ✅ | ✅ | ✅ | ✅（公式API） |
| Session persistence | ✅ | ✅ | ✅ | — | 不要 |
| Member-only pricing | ✅ | ✅ | ✅ | — | — |

**Two modes:**
- **Demo mode** — instant synthetic data, zero setup, no browser needed
- **Live mode** — real Playwright crawls against actual OTA websites

---

## Quick Start

### 1. Install

```bash
git clone https://github.com/cowryota817/hotelsearchman.git
cd hotelsearchman
pip install -e .
```

### 2. Configure

<table>
<tr>
<td width="50%">

**Interactive wizard** (recommended)

```bash
hotelrate-mcp setup
```

Walks you through everything:
dependency checks → `.env` creation →
platform selection → browser login →
session verification

</td>
<td width="50%">

**Demo mode** (instant, no browser)

```bash
cp .env.example .env
```

`DEMO_MODE=true` by default —
returns synthetic data so you can
test the full pipeline immediately

</td>
</tr>
</table>

### 3. Run

```bash
hotelrate-mcp                # stdio (Claude Code / Claude Desktop)
hotelrate-mcp serve --transport sse --port 8080   # SSE (web clients)
```

### 4. Verify

```bash
hotelrate-mcp doctor
```

```
  Prerequisites
    ✓ Python ≥3.12 — Python 3.13.3
    ✓ Playwright package — installed
    ✓ Chromium browser — found

  Configuration
    ✓ .env file — exists
    ! Settings — DEMO_MODE=true (set to false for live crawls)

  Platform Profiles
    ✓ Trip.com profile — .playwright/trip-profile/ (16494 files)
    ✓ Booking.com profile — .playwright/booking-profile/ (53375 files)
    ✓ Agoda profile — .playwright/agoda-profile/ (13688 files)

  8 passed  •  0 error(s)  •  1 warning(s)
```

### Windowsで「下呂温泉 小川屋」を試す

PowerShellで次の順に実行します（Python 3.12以上が必要です）。

```powershell
git clone https://github.com/cowryota817/hotelsearchman.git
cd hotelsearchman
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
playwright install chromium
Copy-Item .env.example .env
```

デモ料金で動作だけ確認する場合:

```powershell
python scripts/date_window_quote.py --hotel "下呂温泉 小川屋" --city "下呂" --window-start 2026-09-13 --window-end 2026-09-18 --nights 2
```

実際の予約サイトを検索する場合:

```powershell
python scripts/date_window_quote.py --live --hotel "下呂温泉 小川屋" --city "下呂" --window-start 2026-09-13 --window-end 2026-09-18 --nights 2
```

`hotels.json`にはホテルごとの確認済みURLを登録できます。小川屋は厳密照合を有効にしているため、
確認済みURLがない予約サイトは別の宿を誤って比較しないようスキップされます。表示料金や空室は
常に変動し、サイト側の自動操作対策によって取得できない場合もあります。

ライブ検索結果には、日程ごとに各サイトの取得状況も表示されます。

| 表示 | 意味 |
|---|---|
| 取得成功 | 比較可能な構造化料金を取得 |
| 満室 | サイトが売り切れを明示 |
| アクセス拒否・要ログイン | 403、ログイン転送、同意画面などで取得不可 |
| 料金解析失敗 | 料金らしき情報はあるが信頼できる形式で解析できない |
| 料金なし・判定不能 | 料金を取得できた根拠も満室と判断できる根拠もない |
| 未確認URLのためスキップ | 別ホテルとの誤照合防止のため検索対象外 |

料金を取得できた場合は、部屋名、食事、キャンセル条件、基本料金、税・サービス料、
最終料金、料金単位、1泊換算額、取得元URLも表示します。OTAのレスポンスから宿泊期間の
合計だと確認できない場合は、推測せず「料金単位を確認できず」と表示します。

小川屋本館についてはBooking.comの正規掲載を確認できていません。検索に出る
`Gero Onsen Ogawaya - Vacation STAY 83607v/83608v`は別在庫単位のため、
本館の比較URLとして登録していません。

### 自分用の検索画面を使う

小川屋以外のホテルも、ブラウザ画面から登録して検索できます。初回だけWeb画面用の
追加パッケージを入れます。

```powershell
python -m pip install -e ".[api]"
hotelrate-web
```

通常はブラウザが自動で開きます。開かない場合は、PowerShellに表示された
`http://127.0.0.1:8000`をブラウザのアドレス欄へ貼り付けてください。

1. 「ホテルを登録」を押す
2. ホテル名と地域を入力する
3. Trip.comやAgodaなどで対象ホテルの詳細ページを開き、そのURLを貼り付ける
   （楽天はURL内の施設番号も入力する）
4. 保存したホテルを選び、候補期間と泊数を入力して検索する

子どもがいる場合は、人数を選ぶと年齢欄が人数分表示されます。宿泊日時点の年齢を入力すると、
Trip.com・Agoda・Booking.comの検索条件へ年齢を渡します。楽天トラベル用には、各児童の
「小学生高学年」「幼児（食事・布団あり）」などの料金区分も選択します。

部屋条件は「露天風呂付き」「禁煙」「和室」「洋室」の選択肢と、自由入力のキーワードで
絞り込めます。複数指定はAND条件です。絞り込みは予約サイトから取得できた部屋名を基準にするため、
実際には露天風呂があっても部屋名に記載がないプランは対象外になる場合があります。

「エリアから探す」ではホテルを事前登録せず、行き先と日程条件からTrip.comの料金付きホテルを
安い順に最大20件表示します。候補期間内の連泊日程は最大14通りです。「このホテルを比較」を
押すと、そのTrip.com詳細URLを使って従来のホテル指定検索へ移ります。

エリア検索の表示額はTrip.com検索一覧から取得する参考料金です。検索一覧だけでは宿泊合計か
1泊単価か、税を含むかを確認できない場合があるため、予約ページで最終金額を確認してください。
複数予約サイト間での自動ホテル照合は誤照合防止のため、この段階では行いません。

登録内容は従来と同じ`hotels.json`へ保存されます。1つのホテルに1サイト以上のURL、または
楽天トラベル施設番号があれば登録でき、あとから同じホテル名で保存すると更新されます。
検索一覧ページや似た名前の別施設ではなく、対象ホテルそのものの詳細ページを登録してください。

### 楽天トラベルを比較に追加する

楽天トラベルはブラウザ操作ではなく、楽天ウェブサービスの公式APIを使います。最初に利用者本人が
[楽天ウェブサービス](https://webservice.rakuten.co.jp/)でアプリを登録し、Application IDと
Access Keyを発行してください。利用規約への同意を伴うため、この登録操作は代行できません。

発行後、`.env`へ次の3行を設定します。`RAKUTEN_AFFILIATE_ID`は任意です。実際の値をGitHubへ
コミットしないでください。

```dotenv
RAKUTEN_APPLICATION_ID=発行されたApplication ID
RAKUTEN_ACCESS_KEY=発行されたAccess Key
RAKUTEN_AFFILIATE_ID=
```

`hotelrate-web`を再起動し、「ホテルを登録」で楽天トラベルのホテル詳細URLと施設番号を保存します。
施設番号は、たとえば`https://travel.rakuten.co.jp/HOTEL/123456/123456.html`の`123456`です。
検索時は連泊全体の空室を確認したうえで、同一の部屋・プランについて各泊のAPI料金を合計します。
税・サービス料の内訳をAPIから分離できない場合は、APIの合計額を最終料金として表示します。

じゃらんAPIは公式利用規約で価格比較機能への使用が禁止され、新規利用登録も停止されているため、
本ツールには組み込んでいません。

画面を終了するときは、起動したPowerShellで`Ctrl+C`を押します。この画面は初期設定では
自分のPC内（`127.0.0.1`）だけに公開され、インターネットには公開されません。

### 価格を継続監視する

まず手動で監視処理を確認します。

```powershell
python scripts/monitor_date_window.py --hotel "下呂温泉 小川屋" --city "下呂" --window-start 2026-09-13 --window-end 2026-09-18 --nights 2
```

前回の最安値は`reports/price_monitor_state.json`、全履歴は
`reports/price_monitor_history.jsonl`、最新の判定は`reports/latest_price_alert.txt`へ保存されます。
値下がり、新規空室、料金消失、最安日程・サイトの変化を検知します。

毎日9時にWindowsタスクスケジューラで実行する場合:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/register_windows_monitor.ps1 -Time "09:00"
```

登録確認:

```powershell
Get-ScheduledTask -TaskName "HotelSearchman-PriceMonitor"
```

監視処理はローカルファイルまでを担当します。LINE通知はMessaging APIのチャネルアクセストークンと
送信先IDが必要なため、認証情報をリポジトリへ保存せず後段で接続します。

---

## Connect to AI Agents

<table>
<tr>
<td width="50%">

### Claude Desktop

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "hotelrate": {
      "command": "hotelrate-mcp",
      "env": { "DEMO_MODE": "true" }
    }
  }
}
```

</td>
<td width="50%">

### Claude Code

```bash
claude mcp add hotelrate -- hotelrate-mcp
```

Then ask naturally:

> *"Compare prices for Park Hyatt Tokyo*
> *on May 1st across all platforms"*

</td>
</tr>
</table>

---

## MCP Tools

### `hotel_date_window_quote`

指定期間の中で、希望する泊数の全候補を1日ずつずらして比較し、連泊可能な日程と最安日程を返します。
たとえば9月14日から18日の間で2泊する場合、14〜16日、15〜17日、16〜18日の3候補を比較します。

```yaml
hotel_name:  "Park Hyatt Tokyo"       # required
city:        "Tokyo"
window_start: "2026-09-14"            # 最も早いチェックイン日
window_end:   "2026-09-18"            # 最も遅いチェックアウト日
nights:       2
adults:       2
currency:     "JPY"
platforms:    ["trip", "booking", "agoda", "google_hotels", "rakuten"]
```

通常のライブ検索では、ページ本文から推測した不確実な料金をランキングから除外します。
結果には各日程の最安料金と、期間全体の最安日程が含まれます。

### `hotel_quote`

Get real-time hotel prices from one or more OTA platforms.

```yaml
hotel_name: "Park Hyatt Tokyo"    # required
checkin:    "2026-05-01"           # default: 7 days from now
checkout:   "2026-05-02"           # default: checkin + 1
city:       "Tokyo"                # helps URL discovery
adults:     2                      # 1-8
children:   0                      # 0-6
currency:   "USD"                  # ISO 4217
platforms:  ["trip", "booking"]    # default: all enabled
locale:     "en-US"                # BCP 47
```

### `hotel_quote_batch`

Query multiple hotels in parallel.

```yaml
hotels:
  - hotel_name: "Park Hyatt Tokyo"
    city: "Tokyo"
    checkin: "2026-05-01"
    checkout: "2026-05-02"
  - hotel_name: "The Peninsula Shanghai"
    city: "Shanghai"
concurrency: 3   # 1-10
```

### `list_platforms`

List supported OTA platforms and their current status.

### `health_check`

Check Playwright, Firecrawl, and platform readiness.

---

## CLI Commands

```
hotelrate-mcp                 Start the MCP server (default)
hotelrate-mcp serve           Start the MCP server (explicit)
hotelrate-mcp setup           Interactive first-time setup wizard
hotelrate-mcp doctor          Environment health diagnostics
```

<details>
<summary><b>hotelrate-mcp setup</b> — options</summary>

```bash
hotelrate-mcp setup                          # full interactive wizard
hotelrate-mcp setup --platforms trip booking  # specific platforms only
hotelrate-mcp setup --skip-login             # skip browser login (CI)
hotelrate-mcp setup --timeout 600            # adjust login wait time
```

7 steps: Python check → Playwright install → `.env` creation → platform selection → browser login → session probe → summary. Ctrl+C safe at any point.

</details>

<details>
<summary><b>hotelrate-mcp doctor</b> — options</summary>

```bash
hotelrate-mcp doctor          # quick check
hotelrate-mcp doctor --probe  # also verify live sessions via headless browser
hotelrate-mcp doctor --json   # machine-readable JSON (for CI / scripting)
```

Exit code: `0` = healthy, `1` = errors found.

</details>

<details>
<summary><b>Transports</b></summary>

| Transport | Command | Use Case |
|-----------|---------|----------|
| stdio | `hotelrate-mcp` | Claude Code, Claude Desktop |
| SSE | `hotelrate-mcp serve --transport sse` | Web clients, remote access |
| Streamable HTTP | `hotelrate-mcp serve --transport streamable-http` | HTTP-based MCP clients |

Backward compat: `hotelrate-mcp --transport sse` (without `serve`) still works.

</details>

---

## Live Mode Setup

Demo mode works out of the box. For **real OTA prices**, you need to log in to each platform once so browser session cookies are saved.

**Recommended:**

```bash
hotelrate-mcp setup
```

<details>
<summary>Manual setup (alternative)</summary>

1. Edit `.env`:
   ```dotenv
   DEMO_MODE=false
   PLAYWRIGHT_BROWSER_CHANNEL=chrome
   ```

2. Install browser: `playwright install chrome`

3. Log in to each platform:
   ```bash
   python scripts/platform_login_warmup.py --platform trip
   python scripts/platform_login_warmup.py --platform booking
   ```

4. Close browser after login — session cookies are saved to `.playwright/` profiles.

5. Verify: `hotelrate-mcp doctor --probe`

See [docs/live-mode-login.md](docs/live-mode-login.md) for the full walkthrough.

</details>

---

## Configuration

All via environment variables or `.env` file:

| Variable | Default | Description |
|----------|---------|-------------|
| `DEMO_MODE` | `true` | `true` = synthetic data, `false` = live Playwright crawls |
| `HEADLESS` | `true` | Show / hide browser windows |
| `GOOGLE_SKIP` | `true` | Skip Google Hotels (slower, often blocked) |
| `RAKUTEN_APPLICATION_ID` | empty | Rakuten Web Service Application ID |
| `RAKUTEN_ACCESS_KEY` | empty | Rakuten Web Service Access Key（GitHubへ保存しない） |
| `RAKUTEN_AFFILIATE_ID` | empty | Optional Rakuten affiliate ID |
| `FIRECRAWL_ENABLED` | `true` | Enable Firecrawl for URL discovery |
| `DEFAULT_CHECKIN_OFFSET_DAYS` | `7` | Default check-in offset from today |
| `DEFAULT_LENGTH_OF_STAY` | `1` | Default number of nights |

> See [`.env.example`](.env.example) for the complete list (~30 variables).

---

## Scripting & REST API

<details>
<summary><b>CLI script</b></summary>

```bash
python scripts/live_meta_quote.py \
  --hotel "Park Hyatt Tokyo" --city "Tokyo" \
  --checkin 2026-05-01 --checkout 2026-05-02 \
  --currency USD --out reports/quote.json
```

</details>

<details>
<summary><b>REST API</b> (optional FastAPI server)</summary>

```bash
pip install -e ".[api]"
uvicorn hotelrate.apps.api.main:app --reload

curl -X POST http://127.0.0.1:8000/meta/quote \
  -H "Content-Type: application/json" \
  -d '{"hotel_name":"Park Hyatt Tokyo","city":"Tokyo","checkin":"2026-05-01","checkout":"2026-05-02"}'
```

</details>

---

## Architecture

```
src/hotelrate/
├── apps/
│   ├── mcp/               MCP Server (main interface)
│   │   ├── server.py      FastMCP server + CLI routing
│   │   ├── tools.py       MCP tool definitions
│   │   └── cli/           setup & doctor subcommands
│   ├── api/               FastAPI REST endpoints (optional)
│   └── worker/            APScheduler periodic crawler (optional)
├── collectors/
│   ├── trip/              Trip.com adapter
│   ├── booking/           Booking.com adapter
│   ├── agoda/             Agoda adapter
│   ├── google_hotels/     Google Hotels adapter
│   └── rakuten/           Rakuten Travel official API adapter
├── services/
│   └── live_quote_service.py   Core orchestration
├── schemas/               Pydantic models
├── core/                  Normalizer, matcher, locale helpers
├── infra/                 Database layer (SQLAlchemy, optional)
└── config.py              Settings (pydantic-settings)
```

---

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[all,dev]"

pytest tests/ -v          # test suite
ruff check src/ tests/    # lint
hotelrate-mcp doctor      # environment health
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full guide, including how to add a new OTA platform.

---

<div align="center">

**Do not commit** `.env`, `.playwright/`, or `reports/*_debug_*` files.
Browser login state is local-only — not portable across machines.

Report security issues via [SECURITY.md](SECURITY.md).

[MIT License](LICENSE)

</div>
