from __future__ import annotations

import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from hotelrate.schemas import Platform


@dataclass(frozen=True)
class HotelRegistryMatch:
    canonical_name: str
    city: str
    urls: dict[str, str]
    ids: dict[str, str]
    unavailable_platforms: dict[str, str]
    strict: bool


class HotelRegistry:
    """Resolve a hotel name to user-verified OTA detail URLs."""

    PLATFORM_DOMAINS = {
        Platform.TRIP.value: ("trip.com",),
        Platform.BOOKING.value: ("booking.com",),
        Platform.AGODA.value: ("agoda.com",),
        Platform.GOOGLE_HOTELS.value: ("google.com", "google.co.jp"),
        Platform.RAKUTEN.value: ("travel.rakuten.co.jp",),
    }
    PLATFORM_LABELS = {
        Platform.TRIP.value: "Trip.com",
        Platform.BOOKING.value: "Booking.com",
        Platform.AGODA.value: "Agoda",
        Platform.GOOGLE_HOTELS.value: "Google Hotels",
        Platform.RAKUTEN.value: "楽天トラベル",
    }

    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def resolve(self, *, hotel_name: str, city: str = "") -> HotelRegistryMatch | None:
        for entry in self._entries():
            canonical_name = str(entry.get("name", "")).strip()
            aliases = entry.get("aliases", [])
            names = [canonical_name]
            if isinstance(aliases, list):
                names.extend(str(item).strip() for item in aliases)

            target = self._normalize(hotel_name)
            if not target or target not in {self._normalize(name) for name in names if name}:
                continue

            entry_city = str(entry.get("city", "")).strip()
            if city and entry_city:
                requested_city = self._normalize(city)
                registered_city = self._normalize(entry_city)
                if requested_city not in registered_city and registered_city not in requested_city:
                    continue

            urls = self._validated_urls(entry.get("urls", {}))
            ids = self._validated_ids(entry.get("ids", {}))
            unavailable_platforms = self._platform_notes(entry.get("unavailable_platforms", {}))
            return HotelRegistryMatch(
                canonical_name=canonical_name or hotel_name,
                city=entry_city,
                urls=urls,
                ids=ids,
                unavailable_platforms=unavailable_platforms,
                strict=bool(entry.get("strict", False)),
            )
        return None

    def list_entries(self) -> list[dict]:
        """Return validated registry entries for user-facing management screens."""
        entries: list[dict] = []
        for entry in self._entries():
            name = str(entry.get("name", "")).strip()
            if not name:
                continue
            aliases = entry.get("aliases", [])
            entries.append(
                {
                    "name": name,
                    "city": str(entry.get("city", "")).strip(),
                    "aliases": [str(item).strip() for item in aliases if str(item).strip()]
                    if isinstance(aliases, list)
                    else [],
                    "strict": bool(entry.get("strict", True)),
                    "urls": self._validated_urls(entry.get("urls", {})),
                    "ids": self._validated_ids(entry.get("ids", {})),
                    "unavailable_platforms": self._platform_notes(
                        entry.get("unavailable_platforms", {})
                    ),
                }
            )
        return entries

    def upsert(self, entry: dict) -> dict:
        """Insert or replace one hotel and atomically persist the registry file."""
        name = str(entry.get("name", "")).strip()
        if not name:
            raise ValueError("hotel name is required")

        submitted_urls = entry.get("urls", {})
        invalid_urls = self._invalid_urls(submitted_urls)
        if invalid_urls:
            raise ValueError(self._invalid_url_message(invalid_urls))
        urls = self._validated_urls(submitted_urls)
        submitted_ids = entry.get("ids", {})
        invalid_ids = self._invalid_ids(submitted_ids)
        if invalid_ids:
            raise ValueError("楽天トラベルの施設番号は1～10桁の数字で入力してください")
        ids = self._validated_ids(submitted_ids)
        if Platform.RAKUTEN.value not in ids and Platform.RAKUTEN.value in urls:
            match = re.search(r"/HOTEL/(\d+)", urls[Platform.RAKUTEN.value], re.IGNORECASE)
            if match:
                ids[Platform.RAKUTEN.value] = match.group(1)
        if not urls and not ids:
            raise ValueError(
                "Trip.com、Agodaなどのホテル詳細URL、または楽天トラベル施設番号を入力してください"
            )

        aliases = entry.get("aliases", [])
        normalized_entry = {
            "name": name,
            "city": str(entry.get("city", "")).strip(),
            "aliases": [str(item).strip() for item in aliases if str(item).strip()]
            if isinstance(aliases, list)
            else [],
            "strict": bool(entry.get("strict", True)),
            "unavailable_platforms": self._platform_notes(
                entry.get("unavailable_platforms", {})
            ),
            "urls": urls,
            "ids": ids,
        }

        entries = self._entries()
        target = self._normalize(name)
        replaced = False
        for index, existing in enumerate(entries):
            if self._normalize(str(existing.get("name", ""))) == target:
                entries[index] = normalized_entry
                replaced = True
                break
        if not replaced:
            entries.append(normalized_entry)
        self._write_entries(entries)
        return normalized_entry

    def _write_entries(self, entries: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"hotels": entries}, ensure_ascii=False, indent=2) + "\n"
        handle, temp_name = tempfile.mkstemp(
            prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as temp_file:
                temp_file.write(payload)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_name, self.path)
        except Exception:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
            raise

    def _entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if isinstance(payload, dict):
            payload = payload.get("hotels", [])
        if not isinstance(payload, list):
            return []
        return [entry for entry in payload if isinstance(entry, dict)]

    def _validated_urls(self, raw_urls: object) -> dict[str, str]:
        if not isinstance(raw_urls, dict):
            return {}
        valid: dict[str, str] = {}
        for key, value in raw_urls.items():
            platform = str(key).strip().lower()
            url = str(value).strip()
            domains = self.PLATFORM_DOMAINS.get(platform)
            if not domains or not url:
                continue
            parsed = urlparse(url)
            hostname = (parsed.hostname or "").lower()
            if parsed.scheme not in {"http", "https"}:
                continue
            if not any(hostname == domain or hostname.endswith(f".{domain}") for domain in domains):
                continue
            valid[platform] = url
        return valid

    def _invalid_urls(self, raw_urls: object) -> list[tuple[str, str]]:
        if not isinstance(raw_urls, dict):
            return []
        invalid: list[tuple[str, str]] = []
        for key, value in raw_urls.items():
            platform = str(key).strip().lower()
            url = str(value).strip()
            if not url:
                continue
            domains = self.PLATFORM_DOMAINS.get(platform)
            parsed = urlparse(url)
            hostname = (parsed.hostname or "").lower()
            if (
                not domains
                or parsed.scheme not in {"http", "https"}
                or not any(
                    hostname == domain or hostname.endswith(f".{domain}")
                    for domain in domains
                )
            ):
                invalid.append((platform, hostname or "ドメインを読み取れないURL"))
        return invalid

    def _invalid_url_message(self, invalid_urls: list[tuple[str, str]]) -> str:
        details = []
        for platform, hostname in invalid_urls:
            label = self.PLATFORM_LABELS.get(platform, platform or "不明なサイト")
            allowed = " / ".join(self.PLATFORM_DOMAINS.get(platform, ("未対応",)))
            details.append(f"{label}欄: {hostname}（対応ドメイン: {allowed}）")
        return "URLの入力欄と予約サイトが一致していません。" + "、".join(details)

    @staticmethod
    def _validated_ids(raw_ids: object) -> dict[str, str]:
        if not isinstance(raw_ids, dict):
            return {}
        value = str(raw_ids.get(Platform.RAKUTEN.value, "")).strip()
        if value.isdigit() and 1 <= len(value) <= 10:
            return {Platform.RAKUTEN.value: value}
        return {}

    @staticmethod
    def _invalid_ids(raw_ids: object) -> list[tuple[str, str]]:
        if not isinstance(raw_ids, dict):
            return []
        value = str(raw_ids.get(Platform.RAKUTEN.value, "")).strip()
        if value and (not value.isdigit() or len(value) > 10):
            return [(Platform.RAKUTEN.value, value)]
        return []

    def _platform_notes(self, raw_notes: object) -> dict[str, str]:
        if not isinstance(raw_notes, dict):
            return {}
        valid: dict[str, str] = {}
        for key, value in raw_notes.items():
            platform = str(key).strip().lower()
            note = str(value).strip()
            if platform in self.PLATFORM_DOMAINS and note:
                valid[platform] = note
        return valid

    @staticmethod
    def _normalize(value: str) -> str:
        normalized = unicodedata.normalize("NFKC", value).casefold()
        return "".join(char for char in normalized if char.isalnum())
