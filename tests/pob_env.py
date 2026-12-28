"""Finds the real PoB install the end-to-end tests run against, or says why they can't run."""

from __future__ import annotations

import pytest

from pob_mcp.bridge import BridgeProcess
from pob_mcp.locate import LuaJitNotFoundError, PobNotFoundError, has_bundled_runtime, locate_luajit, locate_pob

try:
    POB = locate_pob()
    LUAJIT = None if has_bundled_runtime(POB) else locate_luajit()
    SKIP_REASON = None
except (PobNotFoundError, LuaJitNotFoundError) as exc:
    POB = LUAJIT = None
    SKIP_REASON = str(exc)

needs_pob = pytest.mark.skipif(SKIP_REASON is not None, reason=SKIP_REASON or "")


def new_bridge() -> BridgeProcess:
    return BridgeProcess(POB, LUAJIT)


async def make_fireball_build(bridge: BridgeProcess, level: int = 60) -> None:
    """A small caster build with points spent, a rare ring and two supports."""
    await bridge.call("new_build", {"name": "test"})
    await bridge.call("set_level", {"level": level})
    fireball = next(g for g in (await bridge.call("list_gems", {"query": "fireball"}))["gems"] if g["name"] == "Fireball")
    await bridge.call("add_socket_group", {})
    await bridge.call("add_gem", {"groupIndex": 1, "gemId": fireball["gemId"], "level": 12})
    supports = (await bridge.call("list_valid_supports", {"groupIndex": 1}))["supports"]
    for support in sorted(supports, key=lambda s: s["gemId"])[:2]:
        await bridge.call("add_gem", {"groupIndex": 1, "gemId": support["gemId"], "level": 1})
    await bridge.call("equip_item_raw", {"text": RING, "slot": "Ring 1"})
    additions = (await bridge.call("tree_candidates", {"radius": 8}))["additions"]
    await bridge.call("alloc_node", {"id": additions[0]["id"]})


RING = """Rarity: RARE
Test Loop
Gold Ring
Implicits: 0
+40 to maximum Life
+20% to Fire Resistance"""
