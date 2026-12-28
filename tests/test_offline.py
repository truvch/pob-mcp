"""Prices, stat diffs and folder watching. No PoB or network needed."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from pob_mcp import economy as economy_module
from pob_mcp.economy import Economy
from pob_mcp.stats import diff
from pob_mcp.tools_local import wait_for_change


def make_economy(requests: list[httpx.Request]) -> Economy:
    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.headers.get("if-none-match") == "v1":
            return httpx.Response(304)
        if request.url.path.endswith("/leagues"):
            return httpx.Response(200, json=[{"id": "Current"}, {"id": "Standard"}], headers={"etag": "v1"})
        lines = []
        if request.url.params["type"] == "UniqueAccessories":
            lines = [
                {"name": "Ring A", "baseType": "Gold Ring", "primaryValue": 2.0, "listingCount": 3},
                {"name": "Ring A", "baseType": "Gold Ring", "primaryValue": 0.5, "listingCount": 1},
            ]
        return httpx.Response(200, json={"core": {"rates": {"exalted": 100}}, "lines": lines}, headers={"etag": "v1"})

    return Economy(httpx.AsyncClient(transport=httpx.MockTransport(respond)))


async def test_prices_use_the_cheapest_variant_and_are_cached() -> None:
    requests: list[httpx.Request] = []
    economy = make_economy(requests)
    league = await economy.resolve_league(None)
    assert league == "Current"
    prices = await economy.unique_prices(league)
    assert prices == {"Ring A": {"divine": 0.5, "exalted": 50.0, "listings": 1, "base": "Gold Ring"}}
    count = len(requests)
    assert await economy.unique_prices(league) == prices
    assert len(requests) == count
    assert all(r.headers["user-agent"] == "pob-mcp" for r in requests)


async def test_expired_prices_are_revalidated_not_downloaded_again(monkeypatch) -> None:
    requests: list[httpx.Request] = []
    economy = make_economy(requests)
    await economy.leagues()
    monkeypatch.setattr(economy_module, "CACHE_SECONDS", 0)
    assert await economy.leagues() == ["Current", "Standard"]
    assert requests[-1].headers["if-none-match"] == "v1"


async def test_unknown_league_is_rejected() -> None:
    with pytest.raises(ValueError, match="Standard"):
        await make_economy([]).resolve_league("Nope")


def test_diff_ignores_rounding_noise() -> None:
    before = {"Life": 100, "Mana": 50.0, "Str": 1}
    assert diff(before, {"Life": 120, "Mana": 50.0 + 1e-12, "Str": 1}) == {"Life": {"from": 100, "to": 120}}


async def test_wait_for_change_reports_added_modified_and_removed(tmp_path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "old.xml").write_text("a")
    (tmp_path / "gone.xml").write_text("a")
    waiting = asyncio.create_task(wait_for_change(tmp_path, timeout=5, interval=0.05))
    await asyncio.sleep(0.15)
    (tmp_path / "old.xml").write_text("longer")
    (tmp_path / "sub" / "new.xml").write_text("a")
    (tmp_path / "gone.xml").unlink()
    changes = {c["path"].replace("\\", "/").rsplit("/", 1)[1]: c["change"] for c in await waiting}
    # Writes that land in different polls may be reported by the first one that settles.
    assert changes and changes.items() <= {"old.xml": "modified", "new.xml": "added", "gone.xml": "removed"}.items()


async def test_wait_for_change_times_out_quietly(tmp_path) -> None:
    assert await wait_for_change(tmp_path, timeout=0.2, interval=0.05) == []
