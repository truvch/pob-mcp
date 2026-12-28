"""What-if comparisons, node rankings, crafting, prices, trade links and point budget."""

from __future__ import annotations

import base64
import gzip
from urllib.parse import quote

from mcp.server.mcpserver import Context, MCPServer

from .app_context import get_economy, get_manager
from .optimizer.crafting import craft_best_rare
from .optimizer.evaluate import evaluate
from .optimizer.goals import make_scorer, normalize_goal, score_fields
from .optimizer.moves import item_moves
from .stats import HEADLINE_STATS, diff, mutate

TRADE_WEIGHTS = {
    "damage": [{"stat": "FullDPS", "weightMult": 1.0}],
    "defence": [{"stat": "TotalEHP", "weightMult": 1.0}],
    "balanced": [{"stat": "FullDPS", "weightMult": 1.0}, {"stat": "TotalEHP", "weightMult": 0.5}],
}


def trade_url(league: str, query_json: str) -> str:
    """The same link format PoB produces: the gzipped query, base64url-encoded into the path."""
    encoded = base64.urlsafe_b64encode(gzip.compress(query_json.encode("utf-8"), mtime=0)).decode("ascii")
    return f"https://www.pathofexile.com/trade2/search/poe2/{quote(league, safe='')}/{encoded}"


def register(mcp: MCPServer) -> None:
    @mcp.tool()
    async def what_if(ctx: Context, changes: list[dict], fields: list[str] | None = None) -> list[dict]:
        """Compare hypothetical changes against the loaded build without modifying it. Fast enough to
        try dozens per call. Each entry in `changes` is one alternative and may combine:
            add: [node ids] to allocate, including their path (attribute: "Strength"/"Dexterity"/
                "Intelligence" for travel nodes)
            remove: [node ids] to refund, including nodes that depend on them
            item: {slot, text} to equip raw item text, or {slot} alone to empty the slot
            gem: {group, gemId, index?, level?, quality?} to replace the gem at index, or add one
            config: {option: value}
        Returns the stats each alternative changes. `fields` picks which stats to compare.
        """
        bridge = await get_manager(ctx).primary()
        baseline, stats, errors = await evaluate(bridge, changes, fields or HEADLINE_STATS)
        return [
            {"error": error} if result is None else {"changedStats": diff(baseline, result, fields)}
            for result, error in zip(stats, errors)
        ]

    @mcp.tool()
    async def rank_nodes(ctx: Context, stat: str = "FullDPS", radius: int = 8, limit: int = 20) -> dict:
        """Rank passives by how much they change one stat, like PoB's node power report. Returns the
        best notables/keystones to take (including their path) and the allocated branches whose
        removal costs least. `stat` is any key from list_stat_keys."""
        bridge = await get_manager(ctx).primary()
        async with bridge.exclusive():
            found = await bridge.call("tree_candidates", {"radius": radius})
            additions, removals = found["additions"], found["removals"]
            changes = [{"add": [n["id"]]} for n in additions] + [{"remove": [n["id"]]} for n in removals]
            fields = [stat, "CombinedDPS", "Minion.CombinedDPS"]
            baseline, stats, _ = await evaluate(bridge, changes, fields)

        def value(result: dict) -> float:
            if stat in result:
                return result[stat]
            if stat == "FullDPS":  # absent until a skill is ticked for Full DPS; PoB falls back the same way
                return result.get("CombinedDPS", 0) + result.get("Minion.CombinedDPS", 0)
            raise ValueError(f"unknown stat {stat!r} (see list_stat_keys)")

        base = value(baseline)
        rows = [
            {"id": n["id"], "name": n["name"], "points": n.get("cost") or n.get("refund"), "change": value(s) - base}
            for n, s in zip(additions + removals, stats)
            if s is not None
        ]
        added = [r for r in rows if any(r["id"] == n["id"] for n in additions)]
        removed = [r for r in rows if not any(r["id"] == n["id"] for n in additions)]
        for row in added:
            row["changePerPoint"] = row["change"] / row["points"]
        added.sort(key=lambda r: r["changePerPoint"], reverse=True)
        removed.sort(key=lambda r: r["change"], reverse=True)
        return {"stat": stat, "current": base, "take": added[:limit], "refund": removed[:limit]}

    @mcp.tool()
    async def find_unique_upgrades(
        ctx: Context,
        slot: str,
        goal: str = "balanced",
        max_price_divine: float | None = None,
        league: str | None = None,
        include_prices: bool = True,
        limit: int = 10,
    ) -> dict:
        """Rank the uniques that fit a slot (see get_items / list_jewel_sockets for names) by how much
        they improve the build, with poe.ninja prices. Set include_prices=False to stay offline."""
        bridge = await get_manager(ctx).primary()
        prices: dict[str, dict] = {}
        if include_prices or max_price_divine is not None:
            economy = get_economy(ctx)
            league = await economy.resolve_league(league)
            prices = await economy.unique_prices(league)
        allowed = None
        if max_price_divine is not None:
            allowed = {name for name, price in prices.items() if price["divine"] <= max_price_divine}
        async with bridge.exclusive():
            level = (await bridge.call("get_character"))["level"]
            moves = await item_moves(bridge, [slot], level, allowed)
            fields = list(dict.fromkeys(score_fields(goal) + HEADLINE_STATS))
            baseline, stats, _ = await evaluate(bridge, [m.candidate for m in moves], fields)
        scorer = make_scorer(goal, baseline)
        current = scorer(baseline)
        ranked = []
        for move, result in zip(moves, stats):
            if result is not None and scorer(result) > current:
                name = move.label.split("'", 1)[1].rsplit("'", 1)[0]
                ranked.append(
                    (scorer(result), {"name": name, "price": prices.get(name), "changedStats": diff(baseline, result)})
                )
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return {"slot": slot, "league": league, "considered": len(moves), "upgrades": [row for _, row in ranked[:limit]]}

    @mcp.tool()
    async def list_uniques(ctx: Context, slot: str, query: str | None = None, limit: int = 20) -> dict:
        """List uniques from PoB's database that fit a slot, with the raw text equip_item_raw accepts."""
        bridge = await get_manager(ctx).primary()
        return await bridge.call("list_uniques_for_slot", {"slot": slot, "query": query, "limit": limit})

    @mcp.tool()
    async def craft_rare(
        ctx: Context,
        slot: str,
        goal: str = "balanced",
        base: str | None = None,
        item_level: int = 82,
        roll: float = 0.5,
        equip: bool = False,
    ) -> dict:
        """Design the best rare for a slot: picks prefixes and suffixes that can really roll on the base
        at this item level. This is a target to craft or search for, not a crafting recipe; it says
        nothing about odds or cost. roll: 0 (worst) to 1 (perfect). `base` defaults to the equipped
        item's base (see list_item_bases). equip=True also equips it."""
        bridge = await get_manager(ctx).primary()
        fields = score_fields(goal)
        async with bridge.exclusive():
            baseline = (await bridge.call("get_stats"))["stats"]
            rare = await craft_best_rare(
                bridge, slot, fields, make_scorer(goal, baseline), base=base, item_level=item_level, roll=roll
            )
            candidate = {"item": {"slot": slot, "text": rare["itemText"]}}
            before, stats, _ = await evaluate(bridge, [candidate], HEADLINE_STATS)
            if equip:
                await bridge.call("equip_item_raw", {"text": rare["itemText"], "slot": slot})
        rare.pop("score")
        return {**rare, "equipped": equip, "changedStats": diff(before, stats[0] or {})}

    @mcp.tool()
    async def list_item_bases(ctx: Context, slot: str, max_level: int = 100, limit: int = 40) -> list[dict]:
        """List item bases that fit a slot, highest level first, for craft_rare."""
        bridge = await get_manager(ctx).primary()
        return (await bridge.call("list_bases", {"slot": slot, "maxLevel": max_level}))["bases"][:limit]

    @mcp.tool()
    async def list_jewel_sockets(ctx: Context) -> list[dict]:
        """List allocated passive tree jewel sockets and what's in them. Their slot names work in
        equip_item_raw, what_if, craft_rare and find_unique_upgrades."""
        bridge = await get_manager(ctx).primary()
        return (await bridge.call("list_jewel_sockets"))["sockets"]

    @mcp.tool()
    async def create_trade_search(
        ctx: Context,
        slot: str,
        goal: str = "balanced",
        league: str | None = None,
        max_price: float | None = None,
        max_price_currency: str = "exalted",
        max_level: int | None = None,
        instant_buyout_only: bool = False,
        include_corrupted: bool = False,
        jewel_type: str = "Base",
    ) -> dict:
        """Create an official trade site link that searches for upgrades to a slot, with each modifier
        weighted by what it is worth to this build (PoB's weighted search). The user opens the link
        themselves; listings and their prices are only shown there. max_price_currency: exalted,
        chaos, divine, ... jewel_type: "Base" or "Radius"."""
        bridge = await get_manager(ctx).primary()
        league = await get_economy(ctx).resolve_league(league)
        result = await bridge.call(
            "trade_query",
            {
                "slot": slot,
                "statWeights": TRADE_WEIGHTS[normalize_goal(goal)],
                "maxPrice": max_price,
                "maxPriceCurrency": max_price_currency if max_price else None,
                "maxLevel": max_level,
                "instantBuyoutOnly": instant_buyout_only,
                "includeCorrupted": include_corrupted,
                "jewelType": jewel_type,
            },
            timeout=120,
        )
        return {"url": trade_url(league, result["query"]), "league": league, "weightedMods": result["weightedMods"]}

    @mcp.tool()
    async def price_uniques(ctx: Context, names: list[str], league: str | None = None) -> dict:
        """Look up unique item prices on poe.ninja (cheapest listed variant, refreshed hourly).
        League defaults to the current challenge league."""
        economy = get_economy(ctx)
        league = await economy.resolve_league(league)
        prices = {name.lower(): (name, price) for name, price in (await economy.unique_prices(league)).items()}
        found, missing = {}, []
        for name in names:
            match = prices.get(name.strip().lower())
            if match:
                found[match[0]] = match[1]
            else:
                missing.append(name)
        return {"league": league, "prices": found, "notFound": missing}

    @mcp.tool()
    async def get_point_budget(ctx: Context) -> dict:
        """Passive, ascendancy and weapon set points used and remaining at the build's level."""
        bridge = await get_manager(ctx).primary()
        return await bridge.call("point_budget")

    @mcp.tool()
    async def set_level(ctx: Context, level: int) -> dict:
        """Set the character level (1-100)."""
        bridge = await get_manager(ctx).primary()
        return await mutate(bridge, "set_level", {"level": level})
