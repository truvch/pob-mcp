"""pob-mcp server entrypoint: builds the MCPServer, wires up the PoB bridge
lifecycle, and registers every tool module."""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import wraps
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .app_context import AppContext
from .bridge import BridgeError, BridgeManager
from .economy import Economy
from .locate import LuaJitNotFoundError, has_bundled_runtime, locate_luajit, locate_pob

logging.basicConfig(
    level=os.environ.get("POB_MCP_LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("pob_mcp.server")


@asynccontextmanager
async def app_lifespan(server: MCPServer) -> AsyncIterator[AppContext]:
    pob = locate_pob()
    try:
        luajit: str | None = locate_luajit()
    except LuaJitNotFoundError:
        if not has_bundled_runtime(pob):
            raise
        luajit = None
    logger.info("using Path of Building (%s mode) at %s", pob.mode, pob.src_dir)
    logger.info("external luajit: %s", luajit or "none (using PoB's bundled runtime)")
    manager = BridgeManager(pob, luajit)
    economy = Economy()
    try:
        yield AppContext(manager=manager, economy=economy)
    finally:
        await manager.close()
        await economy.close()


class PobServer(MCPServer):
    """Passes the reason for a failed call on to the assistant. The SDK keeps the text of any
    exception other than ToolError to itself, but ours say how to fix the call."""

    def tool(self, *args: Any, **kwargs: Any) -> Callable[[Callable], Callable]:
        register = super().tool(*args, **kwargs)

        def decorate(fn: Callable) -> Callable:
            @wraps(fn)
            async def with_reasons(*a: Any, **kw: Any) -> Any:
                try:
                    return await fn(*a, **kw)
                except (BridgeError, ValueError, NotImplementedError, OSError, httpx.HTTPError) as exc:
                    raise ToolError(str(exc) or type(exc).__name__) from exc

            register(with_reasons)
            return fn

        return decorate


mcp = PobServer(
    name="pob-mcp",
    title="Path of Building - PoE2",
    instructions=(
        "Load, inspect, modify, and optimize Path of Exile 2 builds using Path of Building's real "
        "calculation engine (not a reimplementation). Start with load_build (PoB code, build-site link or "
        ".xml path), import_character (game API JSON) or new_build. To answer 'would X be better?', use "
        "what_if: it is fast and never changes the build. rank_nodes, find_unique_upgrades and craft_rare "
        "search for specific upgrades; optimize_build combines them. Tools that change the build report "
        "the headline stats that moved; use get_stats for any other stat. Every number comes from PoB "
        "under the current configuration (get_config/set_config), so state the assumptions that matter."
    ),
    lifespan=app_lifespan,
)

# Imported after `mcp` is constructed: each module's register() attaches its
# tools to this instance.
from . import (  # noqa: E402
    tools_analysis,
    tools_compare,
    tools_export,
    tools_inspect,
    tools_local,
    tools_mutate,
    tools_specs,
    tools_treesearch,
)
from .optimizer import tool as optimizer_tool  # noqa: E402

tools_inspect.register(mcp)
tools_mutate.register(mcp)
tools_treesearch.register(mcp)
tools_specs.register(mcp)
tools_analysis.register(mcp)
tools_compare.register(mcp)
tools_export.register(mcp)
tools_local.register(mcp)
optimizer_tool.register(mcp)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
