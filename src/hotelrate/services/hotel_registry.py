from __future__ import annotations

import json
import os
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
    unavailable_platforms: dict[str, str]
    strict: bool


class HotelRegistry:
    """Resolve a hotel name to user-verified OTA detail URLs."""

    PLATFORM_DOMAINS = {
        Platform.TRIP.value: ("trip.com",),
        Platform.BOOKING.value: ("booking.com",),
        Platform.AGODA.value: ("agoda.com",),
        Platform.GOOGLE_HOTELS.value: ("google.com",),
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
            unavailable_platforms = self._platform_notes(entry.get("unavailable_platforms", {}))
            return HotelRegistryMatch(
                canonical_name=canonical_name or hotel_name,
                city=entry_city,
                urls=urls,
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

        urls = self._validated_urls(entry.get("urls", {}))
        submitted_urls = entry.get("urls", {})
        if isinstance(submitted_urls, dict):
            nonempty_count = sum(bool(str(value).strip()) for value in submitted_urls.values())
            if len(urls) != nonempty_count:
                raise ValueError("one or more platform URLs do not match the selected platform")
        if not urls:
            raise ValueError("at least one verified platform URL is required")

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
