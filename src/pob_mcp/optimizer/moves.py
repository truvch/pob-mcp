"""Candidate moves for the optimizer.

A `Move` pairs a what-if candidate (what to evaluate) with the bridge calls
that make the change for real (what to run if it wins)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field

from ..bridge import BridgeProcess
from .evaluate import Candidate

Command = tuple[str, dict]

# Slots where a passive stat item belongs. Swap weapons, flasks and charms are left alone.
GEAR_SLOTS = (
    "Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt",
)  # fmt: skip


@dataclass
class Move:
    label: str
    kind: str
    candidate: Candidate
    commands: list[Command] = field(default_factory=list)
    points: int = 0
    ascendancy_points: int = 0

    def fits(self, points: int, ascendancy_points: int) -> bool:
        return (self.points <= 0 or self.points <= points) and (
            self.ascendancy_points <= 0 or self.ascendancy_points <= ascendancy_points
        )


async def tree_moves(bridge: BridgeProcess, radius: int, attribute: str) -> tuple[list[Move], list[Move]]:
    """Return (additions, removals). Pairing them into respecs is the engine's job."""
    found = await bridge.call("tree_candidates", {"radius": radius})
    additions = [
        Move(
            label=f"Allocate '{n['name']}' ({n['cost']} pt{'s' if n['cost'] != 1 else ''})",
            kind="tree",
            candidate={"add": [n["id"]], "attribute": attribute},
            commands=[("alloc_node", {"id": n["id"], "attribute": attribute})],
            points=0 if n["ascendancy"] else n["cost"],
            ascendancy_points=n["cost"] if n["ascendancy"] else 0,
        )
        for n in found["additions"]
    ]
    removals = [
        Move(
            label=f"Refund '{n['name']}' ({n['refund']} pt{'s' if n['refund'] != 1 else ''})",
            kind="tree",
            candidate={"remove": [n["id"]]},
            commands=[("dealloc_node", {"id": n["id"]})],
            points=0 if n["ascendancy"] else -n["refund"],
            ascendancy_points=-n["refund"] if n["ascendancy"] else 0,
        )
        for n in found["removals"]
    ]
    return additions, removals


def respec_move(removal: Move, addition: Move) -> Move:
    return Move(
        label=f"{removal.label}, then {addition.label[0].lower()}{addition.label[1:]}",
        kind="respec",
        candidate={**addition.candidate, **removal.candidate},
        commands=removal.commands + addition.commands,
        points=removal.points + addition.points,
        ascendancy_points=removal.ascendancy_points + addition.ascendancy_points,
    )


async def gem_slots(bridge: BridgeProcess) -> list[dict]:
    """Support gems that may be swapped: every support in an enabled group. The skill itself never is."""
    slots = []
    for group in (await bridge.call("get_skills"))["socketGroups"]:
        if not group["enabled"]:
            continue
        supports = (await bridge.call("list_valid_supports", {"groupIndex": group["index"]})).get("supports", [])
        support_ids = {s["gemId"] for s in supports}
        in_group = {g["gemId"] for g in group["gems"]}
        for gem in group["gems"]:
            if gem["gemId"] in support_ids:
                options = [s for s in supports if s["gemId"] not in in_group]
                slots.append({"group": group["index"], "gem": gem, "options": options})
    return slots


def gem_moves(slot: dict, only: Collection[str] | None = None) -> list[Move]:
    group, gem = slot["group"], slot["gem"]
    moves = []
    for option in slot["options"]:
        if only is not None and option["gemId"] not in only:
            continue
        gem_args = {"gemId": option["gemId"], "level": gem.get("level") or 1, "quality": gem.get("quality") or 0}
        moves.append(
            Move(
                label=f"Group {group}: swap '{gem.get('nameSpec')}' for '{option['name']}'",
                kind="gem",
                candidate={"gem": {"group": group, "index": gem["index"], **gem_args}},
                commands=[
                    ("remove_gem", {"groupIndex": group, "gemIndex": gem["index"]}),
                    ("add_gem", {"groupIndex": group, "index": gem["index"], **gem_args}),
                ],
            )
        )
    return moves


async def item_moves(
    bridge: BridgeProcess, slots: list[str], max_level: int | None, allowed_names: Collection[str] | None = None
) -> list[Move]:
    """Uniques from PoB's database that fit each slot. `allowed_names` filters by price."""
    equipped = {s["slot"]: s.get("itemName") or "" for s in (await bridge.call("list_slots"))["slots"]}
    moves = []
    for slot in slots:
        found = await bridge.call("list_uniques_for_slot", {"slot": slot, "limit": 1000, "maxLevel": max_level})
        for item in found["items"]:
            if equipped.get(slot, "").startswith(item["name"]):
                continue
            if allowed_names is not None and item["name"] not in allowed_names:
                continue
            moves.append(
                Move(
                    label=f"Equip '{item['name']}' in {slot}",
                    kind="jewel" if slot.startswith("Jewel ") else "item",
                    candidate={"item": {"slot": slot, "text": item["raw"]}},
                    commands=[("equip_item_raw", {"text": item["raw"], "slot": slot})],
                )
            )
    return moves


async def config_moves(bridge: BridgeProcess, options: list[str]) -> list[Move]:
    """Toggle checkboxes / try every list value, only for options the caller named."""
    known = {o["var"]: o for o in (await bridge.call("list_config_options"))["options"]}
    current = (await bridge.call("get_config"))["config"]
    moves = []
    for var in options:
        option = known.get(var)
        if option is None:
            raise ValueError(f"unknown config option {var!r} (see list_config_options)")
        if option["type"] == "check":
            values: list = [not current.get(var, False)]
        elif option["type"] == "list":
            values = [v["val"] for v in option.get("list", []) if v["val"] != current.get(var)]
        else:
            raise ValueError(f"config option {var!r} is a {option['type']}; only check and list options can be searched")
        for value in values:
            moves.append(
                Move(
                    label=f"Set {option.get('label') or var} to {value}",
                    kind="config",
                    candidate={"config": {var: value}},
                    commands=[("set_config", {"var": var, "value": value})],
                )
            )
    return moves
