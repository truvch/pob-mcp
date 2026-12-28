"""Compact stat reporting. PoB computes 300+ stats; most calls only need the ones that moved."""

from __future__ import annotations

from .bridge import BridgeProcess

HEADLINE_STATS = [
    "FullDPS", "CombinedDPS", "TotalDPS", "TotalDotDPS", "AverageDamage", "Speed", "CritChance", "CritMultiplier",
    "Minion.CombinedDPS", "Minion.Life",
    "Life", "EnergyShield", "Ward", "Mana", "Spirit", "SpiritUnreserved", "TotalEHP",
    "Armour", "Evasion", "EvadeChance", "EffectiveBlockChance",
    "FireResist", "ColdResist", "LightningResist", "ChaosResist",
    "PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken",
    "Str", "Dex", "Int", "ReqStr", "ReqDex", "ReqInt",
    "LifeRegenRecovery", "EnergyShieldRegenRecovery", "ManaRegenRecovery", "ManaCost", "EffectiveMovementSpeedMod",
]  # fmt: skip


def headline(stats: dict) -> dict:
    return {key: stats[key] for key in HEADLINE_STATS if stats.get(key) is not None}


def diff(before: dict, after: dict, fields: list[str] | None = None) -> dict:
    """{stat: {from, to}} for the stats that changed."""
    changes = {}
    for key in fields or HEADLINE_STATS:
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if isinstance(old, (int, float)) and isinstance(new, (int, float)) and abs(new - old) <= 1e-9 * max(abs(old), abs(new)):
            continue
        changes[key] = {"from": old, "to": new}
    return changes


async def mutate(bridge: BridgeProcess, method: str, params: dict) -> dict:
    """Run a build-changing bridge method and report which headline stats it moved."""
    async with bridge.exclusive():
        before = (await bridge.call("get_stats", {"fields": HEADLINE_STATS}))["stats"]
        result = await bridge.call(method, params)
        after = (await bridge.call("get_stats", {"fields": HEADLINE_STATS}))["stats"]
    return {**result, "changedStats": diff(before, after)}
