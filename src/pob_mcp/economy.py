"""Unique item prices from poe.ninja's public economy API.

Only the documented economy endpoints are used (https://poe.ninja/docs/api).
The same page closes poe.ninja's builds/profiles API to third-party tools, so it
is not called here; a PoB code the user copies from a profile is fine. Responses
are cached for an hour, which is how often the PoE 2 data refreshes, and
revalidated with ETags after that.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

import httpx

BASE_URL = "https://poe.ninja/poe2/api/economy"
UNIQUE_TYPES = ("UniqueWeapons", "UniqueArmours", "UniqueAccessories", "UniqueJewels")
CACHE_SECONDS = 3600


def _user_agent() -> str:
    contact = os.environ.get("POB_MCP_CONTACT")
    return f"pob-mcp ({contact})" if contact else "pob-mcp"


@dataclass
class _Cached:
    fetched: float
    etag: str | None
    data: object


class Economy:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client
        self._cache: dict[tuple, _Cached] = {}

    async def _get(self, path: str, **params: str) -> object:
        key = (path, *sorted(params.items()))
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached.fetched < CACHE_SECONDS:
            return cached.data
        headers = {"User-Agent": _user_agent()}
        if cached and cached.etag:
            headers["If-None-Match"] = cached.etag
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=20, follow_redirects=True)
        response = await self._client.get(f"{BASE_URL}{path}", params=params, headers=headers)
        if response.status_code == 304 and cached:
            cached.fetched = time.monotonic()
            return cached.data
        response.raise_for_status()
        self._cache[key] = _Cached(time.monotonic(), response.headers.get("etag"), response.json())
        return self._cache[key].data

    async def leagues(self) -> list[str]:
        return [league["id"] for league in await self._get("/leagues")]

    async def resolve_league(self, league: str | None) -> str:
        """Default to the current challenge league, which the API lists first."""
        known = await self.leagues()
        if not league:
            return known[0]
        for name in known:
            if name.lower() == league.strip().lower():
                return name
        raise ValueError(f"unknown league {league!r} (known: {', '.join(known)})")

    async def unique_prices(self, league: str) -> dict[str, dict]:
        """Cheapest listed variant of each unique: {name: {divine, exalted, listings, base}}."""
        prices: dict[str, dict] = {}
        for item_type in UNIQUE_TYPES:
            data = await self._get("/stash/current/item/overview", league=league, type=item_type)
            exalted_rate = data["core"]["rates"].get("exalted")
            for line in data["lines"]:
                value = line.get("primaryValue")
                if value is None:
                    continue
                known = prices.get(line["name"])
                if known is None or value < known["divine"]:
                    prices[line["name"]] = {
                        "divine": value,
                        "exalted": round(value * exalted_rate, 1) if exalted_rate else None,
                        "listings": line.get("listingCount"),
                        "base": line.get("baseType"),
                    }
        return prices

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
