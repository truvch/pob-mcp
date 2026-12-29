"""Drives the MCP server through a real client, the way an LLM app does."""

from __future__ import annotations

import base64
import gzip
import json

import pytest
from mcp import Client
from pob_env import RING, needs_pob

from pob_mcp import tools_analysis
from pob_mcp.economy import Economy
from pob_mcp.server import mcp


@needs_pob
async def test_tools_end_to_end(monkeypatch) -> None:
    async def league(self, name=None):
        return "Test League"

    async def prices(self, league):
        return {"Andvarius": {"divine": 0.1, "exalted": 5.0, "listings": 9, "base": "Gold Ring"}}

    monkeypatch.setattr(Economy, "resolve_league", league)
    monkeypatch.setattr(Economy, "unique_prices", prices)

    async with Client(mcp) as client:

        async def call(name: str, **arguments):
            result = await client.call_tool(name, arguments)
            assert not result.is_error, (name, result.content)
            structured = result.structured_content or json.loads(result.content[0].text)
            return structured["result"] if set(structured) == {"result"} else structured

        await call("new_build")
        assert (await call("set_level", level=50))["changedStats"]["Life"]
        fireball = [g for g in (await call("list_gems", query="fireball"))["gems"] if g["name"] == "Fireball"][0]
        await call("add_socket_group")
        added = await call("add_gem", group_index=1, gem_id=fireball["gemId"], level=10)
        assert added["changedStats"]["CombinedDPS"]["to"] > 0

        equipped = await call("equip_item_raw", item_text=RING, slot="Ring 1")
        assert equipped["changedStats"]["Life"]["to"] - equipped["changedStats"]["Life"]["from"] == 40
        [emptied, broken] = await call("what_if", changes=[{"item": {"slot": "Ring 1"}}, {"add": [1]}])
        assert emptied["changedStats"]["Life"]["to"] == equipped["changedStats"]["Life"]["from"]
        assert "unknown node" in broken["error"]

        ranked = await call("rank_nodes", stat="CombinedDPS")
        assert ranked["take"][0]["change"] > 0

        found = await call("find_unique_upgrades", slot="Ring 2", goal="damage", max_price_divine=1)
        assert found["considered"] == 1
        crafted = await call("craft_rare", slot="Ring 1", goal="defence")
        assert crafted["affixes"] and not crafted["equipped"]
        assert (await call("get_items"))["slots"]

        trade = await call("create_trade_search", slot="Ring 1", goal="defence", max_price=5)
        prefix = "https://www.pathofexile.com/trade2/search/poe2/Test%20League/"
        assert trade["url"].startswith(prefix)
        query = json.loads(gzip.decompress(base64.urlsafe_b64decode(trade["url"].removeprefix(prefix))))
        assert query["filters"]["trade_filters"]["filters"]["price"]["max"] == 5

        before = await call("get_stats"), await call("get_tree_state"), await call("get_skills"), await call("get_items")
        preview = await call("optimize_build", apply=False, max_changes=2, max_seconds=30)
        assert preview["changes"] and preview["score"]["to"] > preview["score"]["from"]
        after = await call("get_stats"), await call("get_tree_state"), await call("get_skills"), await call("get_items")
        assert after == before


@needs_pob
async def test_errors_tell_the_assistant_what_to_do() -> None:
    async with Client(mcp) as client:

        async def error(name: str, **arguments) -> str:
            result = await client.call_tool(name, arguments)
            assert result.is_error
            return result.content[0].text

        assert "Copy PoB code" in await error("load_build", source="https://poe.ninja/poe2/pob/abc123")
        await client.call_tool("new_build", {})
        assert "unknown node id 1" in await error("alloc_node", node_id=1)
        assert "Pinnacle (" in await error("set_config", var="enemyIsBoss", value="Pinnacle Boss")
        assert "list_config_options" in await error("set_config", var="notAnOption", value=True)
        assert "slot Boots is empty" in await error("craft_rare", slot="Boots")
        result = await client.call_tool("what_if", {"changes": [{"config": {"enemyIsBoss": "Pinnacle Boss"}}]})
        assert "Pinnacle (" in result.content[0].text


def test_trade_url_round_trips() -> None:
    url = tools_analysis.trade_url("HC Conquerors", '{"a":1}')
    assert "/HC%20Conquerors/" in url
    assert gzip.decompress(base64.urlsafe_b64decode(url.rsplit("/", 1)[1])) == b'{"a":1}'
