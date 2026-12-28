"""The optimize_build MCP tool."""

from __future__ import annotations

from mcp.server.mcpserver import Context, MCPServer

from ..app_context import get_economy, get_manager
from ..stats import diff, headline
from .engine import DEFAULT_SCOPES, Options, optimize


def register(mcp: MCPServer) -> None:
    @mcp.tool()
    async def optimize_build(
        ctx: Context,
        goal: str = "balanced",
        scope: list[str] | None = None,
        max_changes: int = 15,
        max_seconds: float = 90,
        apply: bool = True,
        dps_weight: float = 0.5,
        defence_weight: float = 0.5,
        tree_radius: int = 8,
        extra_points: int | None = None,
        attribute: str = "Strength",
        config_options: list[str] | None = None,
        max_price_divine: float | None = None,
        league: str | None = None,
        rare_roll: float = 0.5,
        rare_item_level: int = 82,
        fields: list[str] | None = None,
    ) -> dict:
        """Improve the loaded build toward a goal, scoring every change with PoB's real engine.
        A strong heuristic search, not a guarantee of the best possible build.

        goal: "damage", "defence", or "balanced" (see dps_weight/defence_weight).
        scope: what may change. Default: tree, respec, gems, items, jewels.
            tree: allocate reachable notables, keystones and jewel sockets.
            respec: refund weak branches and spend the points elsewhere.
            gems: swap support gems (never the skill itself).
            items: equip uniques. jewels: socket unique jewels into allocated sockets.
            rares: craft the best rare for each filled gear slot (slower; see rare_roll).
            config: change only the options named in config_options. Those are assumptions about the
                fight, not upgrades, so mention them when reporting the result.
        max_changes / max_seconds: stop limits.
        apply: False previews the result and leaves the build as it was.
        tree_radius: farthest node to consider, in points.
        extra_points: passive points to spend. Default: the points the character has left at its level.
        attribute: what travel nodes grant (Strength, Dexterity or Intelligence).
        max_price_divine / league: only consider uniques poe.ninja lists at or below this price.
        rare_roll: how well crafted affixes roll, 0 (worst) to 1 (perfect).
        fields: stats to compare in the report. Default: headline stats that changed.
        """
        bridge = await get_manager(ctx).primary()
        allowed = None
        if max_price_divine is not None:
            economy = get_economy(ctx)
            prices = await economy.unique_prices(await economy.resolve_league(league))
            allowed = frozenset(name for name, price in prices.items() if price["divine"] <= max_price_divine)
        options = Options(
            goal=goal, scope=tuple(scope or DEFAULT_SCOPES), max_changes=max_changes, max_seconds=max_seconds,
            dps_weight=dps_weight, defence_weight=defence_weight, tree_radius=tree_radius, extra_points=extra_points,
            attribute=attribute, config_options=config_options or [], allowed_uniques=allowed,
            rare_roll=rare_roll, rare_item_level=rare_item_level,
        )  # fmt: skip

        async def progress(done: int, total: int, message: str) -> None:
            await ctx.report_progress(done, total, message)

        async with bridge.exclusive():
            original = await bridge.snapshot()
            finished = False
            try:
                result = await optimize(bridge, options, progress)
                finished = True
            finally:
                # Also covers cancellation and errors: never leave a half-finished search loaded.
                if (not apply or not finished) and bridge.running:
                    await bridge.restore(original)

        return {
            "goal": goal,
            "scope": list(options.scope),
            "applied": apply,
            "changes": result.applied,
            "stoppedReason": result.stopped_reason,
            "candidatesEvaluated": result.evaluated,
            "score": {"from": result.baseline_score, "to": result.final_score},
            "changedStats": diff(result.baseline_stats, result.final_stats, fields),
            "finalStats": headline(result.final_stats),
        }
