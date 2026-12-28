"""Finds the best rare for a slot from the affixes PoB says can roll on its base."""

from __future__ import annotations

from ..bridge import BridgeProcess
from .evaluate import score_all
from .goals import Scorer


async def craft_best_rare(
    bridge: BridgeProcess,
    slot: str,
    fields: list[str],
    scorer: Scorer,
    base: str | None = None,
    item_level: int = 82,
    roll: float = 0.5,
) -> dict:
    """Add one affix at a time, always the one that scores best with those already chosen."""
    pool = await bridge.call("list_affixes", {"slot": slot, "base": base, "itemLevel": item_level})
    base = pool["base"]
    room = {"Prefix": pool["maxPrefixes"], "Suffix": pool["maxSuffixes"]}
    chosen: list[dict] = []

    def candidate(affixes: list[dict]) -> dict:
        rare = {"slot": slot, "base": base, "itemLevel": item_level, "roll": roll, "modIds": [a["modId"] for a in affixes]}
        return {"item": {"slot": slot, "rare": rare}}

    score = (await score_all(bridge, [candidate([])], fields, scorer, usable_only=False))[0]
    if score is None:
        raise ValueError(f"PoB rejected {base} in {slot}")
    while any(room.values()):
        used = {a["group"] for a in chosen}
        options = [a for a in pool["affixes"] if room[a["type"]] > 0 and a["group"] not in used]
        scores = await score_all(bridge, [candidate(chosen + [a]) for a in options], fields, scorer, usable_only=False)
        ranked = [(s, i) for i, s in enumerate(scores) if s is not None and s > score]
        if not ranked:
            break
        score, index = max(ranked)
        chosen.append(options[index])
        room[options[index]["type"]] -= 1

    built = await bridge.call("build_rare", candidate(chosen)["item"]["rare"])
    return {
        "base": base,
        "itemText": built["text"],
        "affixes": [{"type": a["type"], "name": a["name"], "lines": a["lines"], "itemLevel": a["level"]} for a in chosen],
        "score": score,
    }
