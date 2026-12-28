"""What-ifs, optimizer, crafting and import against real Path of Building."""

from __future__ import annotations

import json

import pytest
import pytest_asyncio
from pob_env import RING, make_fireball_build, needs_pob, new_bridge

from pob_mcp.bridge import BridgeError, BridgeProcess
from pob_mcp.optimizer.crafting import craft_best_rare
from pob_mcp.optimizer.engine import Options, optimize
from pob_mcp.optimizer.evaluate import evaluate
from pob_mcp.optimizer.goals import make_scorer, score_fields, shortfall

pytestmark = [needs_pob, pytest.mark.asyncio(loop_scope="module")]
FIELDS = score_fields("balanced") + ["Mana", "Str", "Int", "Spirit"]


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def _process():
    bridge = new_bridge()
    await bridge.start()
    await make_fireball_build(bridge)
    snapshot = await bridge.snapshot()
    yield bridge, snapshot
    await bridge.stop()


@pytest_asyncio.fixture(loop_scope="module")
async def bridge(_process) -> BridgeProcess:
    proc, snapshot = _process
    await proc.restore(snapshot)
    return proc


async def stats_of(bridge: BridgeProcess) -> dict:
    return (await bridge.call("get_stats", {"fields": FIELDS}))["stats"]


def assert_same(predicted: dict, actual: dict) -> None:
    for key, value in actual.items():
        if key not in predicted and not value:
            continue  # e.g. minion stats without minions, or Full DPS with no skill ticked for it
        assert predicted.get(key) == pytest.approx(value, rel=1e-6), key


async def changes(bridge: BridgeProcess) -> dict[str, tuple[dict, list]]:
    """One what-if of every kind, with the calls that really make the same change."""
    tree = await bridge.call("tree_candidates", {"radius": 8})
    supports = (await bridge.call("list_valid_supports", {"groupIndex": 1}))["supports"]
    support = sorted(supports, key=lambda s: s["gemId"])[10]["gemId"]
    add, remove = tree["additions"][3]["id"], tree["removals"][-1]["id"]
    unique = next(
        i for i in (await bridge.call("list_uniques_for_slot", {"slot": "Ring 1", "limit": 500}))["items"]
        if i["name"] == "Andvarius"
    )  # fmt: skip
    return {
        "add node": ({"add": [add]}, [("alloc_node", {"id": add})]),
        "add node with dexterity": (
            {"add": [add], "attribute": "Dexterity"},
            [("alloc_node", {"id": add, "attribute": "Dexterity"})],
        ),
        "remove node": ({"remove": [remove]}, [("dealloc_node", {"id": remove})]),
        "swap item": (
            {"item": {"slot": "Ring 1", "text": unique["raw"]}},
            [("equip_item_raw", {"slot": "Ring 1", "text": unique["raw"]})],
        ),
        "empty slot": ({"item": {"slot": "Ring 1"}}, [("unequip_item", {"slot": "Ring 1"})]),
        "swap gem": (
            {"gem": {"group": 1, "index": 2, "gemId": support, "level": 1}},
            [
                ("remove_gem", {"groupIndex": 1, "gemIndex": 2}),
                ("add_gem", {"groupIndex": 1, "index": 2, "gemId": support, "level": 1}),
            ],
        ),
        "config": (
            {"config": {"conditionLowLife": True, "enemyIsBoss": "None"}},
            [
                ("set_config", {"var": "conditionLowLife", "value": True}),
                ("set_config", {"var": "enemyIsBoss", "value": "None"}),
            ],
        ),
    }


async def test_what_if_matches_the_real_change_and_leaves_no_trace(bridge: BridgeProcess) -> None:
    baseline = await stats_of(bridge)
    snapshot = await bridge.snapshot()
    cases = await changes(bridge)
    _, predicted, errors = await evaluate(bridge, [c for c, _ in cases.values()], FIELDS)
    assert errors == [None] * len(cases)
    assert await bridge.snapshot() == snapshot
    assert await stats_of(bridge) == baseline
    for (name, (_, commands)), stats in zip(cases.items(), predicted):
        for method, params in commands:
            await bridge.call(method, params)
        actual = await stats_of(bridge)
        try:
            assert_same(stats, actual)
        except AssertionError as exc:
            raise AssertionError(f"{name}: {exc}") from exc
        await bridge.restore(snapshot)


async def test_a_bad_candidate_does_not_spoil_the_batch(bridge: BridgeProcess) -> None:
    candidates = [
        {"gem": {"group": 1, "index": 2, "gemId": "nope"}},
        {"add": [1]},
        {"item": {"slot": "Ring 1", "text": "not an item"}},
        {},
    ]
    baseline, stats, errors = await evaluate(bridge, candidates, FIELDS)
    assert all(errors[:3]) and stats[:3] == [None] * 3
    assert stats[3] == baseline


async def test_added_gems_survive_a_reload(bridge: BridgeProcess) -> None:
    await bridge.call("add_gem", {"groupIndex": 1, "gemId": "Metadata/Items/Gems/SkillGemFireball", "level": 5})
    xml = await bridge.snapshot()
    assert 'enableGlobal1="nil"' not in xml and 'count="nil"' not in xml


async def test_full_dps_counts_only_ticked_groups(bridge: BridgeProcess) -> None:
    assert not (await bridge.call("get_stats", {"fields": ["FullDPS"]}))["stats"].get("FullDPS")
    await bridge.call("set_socket_group", {"groupIndex": 1, "includeInFullDPS": True})
    real = (await bridge.call("get_stats", {"fields": ["FullDPS"]}))["stats"]["FullDPS"]
    baseline, _, _ = await evaluate(bridge, [], ["FullDPS"])
    assert real > 0 and baseline["FullDPS"] == pytest.approx(real)


async def test_edits_that_cannot_work_raise_instead_of_reporting_ok(bridge: BridgeProcess) -> None:
    unreachable = next(
        n for n in (await bridge.call("search_tree", {"type": "Notable", "limit": 2000}))["nodes"] if n["pathCost"] is None
    )
    for method, params in [
        ("alloc_node", {"id": unreachable["id"]}),
        ("add_gem", {"groupIndex": 1, "gemId": "nope"}),
        ("equip_item_raw", {"slot": "Helmet", "text": RING}),
        ("set_main_skill", {"index": 9}),
    ]:
        with pytest.raises(BridgeError):
            await bridge.call(method, params)


async def test_optimizer_improves_the_build_within_its_point_budget(bridge: BridgeProcess) -> None:
    before = await bridge.call("point_budget")
    options = Options(goal="balanced", max_changes=4, max_seconds=60, extra_points=12)
    result = await optimize(bridge, options)
    after = await bridge.call("point_budget")
    assert result.applied, result.stopped_reason
    assert result.final_score > result.baseline_score
    assert after["used"] - before["used"] <= 12
    assert shortfall(result.final_stats) <= shortfall(result.baseline_stats)
    # What it reports is what the build really has.
    scorer = make_scorer("balanced", result.baseline_stats)
    assert scorer((await bridge.call("get_stats"))["stats"]) == pytest.approx(result.final_score)


async def test_optimizer_can_respec_with_no_points_to_spend(bridge: BridgeProcess) -> None:
    # Spend points on something with no damage value, so there's a branch worth trading in.
    additions = (await bridge.call("tree_candidates", {"radius": 8}))["additions"]
    waste = next(n for n in additions if n["name"] == "Mental Toughness")
    await bridge.call("alloc_node", {"id": waste["id"]})
    before = await bridge.call("point_budget")
    result = await optimize(bridge, Options(goal="damage", scope=("respec",), max_changes=2, extra_points=0))
    after = await bridge.call("point_budget")
    assert [c["kind"] for c in result.applied] == ["respec"] * len(result.applied)
    assert result.applied
    assert after["used"] <= before["used"]
    assert result.final_score > result.baseline_score


async def test_optimizer_only_changes_named_config_options(bridge: BridgeProcess) -> None:
    with pytest.raises(ValueError, match="config_options"):
        await optimize(bridge, Options(scope=("config",)))
    before = (await bridge.call("get_config"))["config"]
    result = await optimize(
        bridge, Options(goal="damage", scope=("config",), config_options=["enemyIsBoss", "conditionEnemyShocked"])
    )
    after = (await bridge.call("get_config"))["config"]
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert result.applied and changed <= {"enemyIsBoss", "conditionEnemyShocked"}


async def test_crafted_rare_is_legal_and_better(bridge: BridgeProcess) -> None:
    fields = score_fields("defence")
    baseline = (await bridge.call("get_stats"))["stats"]
    scorer = make_scorer("defence", baseline)
    rare = await craft_best_rare(bridge, "Ring 1", fields, scorer)
    kinds = [a["type"] for a in rare["affixes"]]
    assert 0 < kinds.count("Prefix") <= 3 and 0 < kinds.count("Suffix") <= 3
    await bridge.call("equip_item_raw", {"slot": "Ring 1", "text": rare["itemText"]})
    actual = scorer((await bridge.call("get_stats"))["stats"])
    assert actual == pytest.approx(rare["score"], rel=1e-6)
    assert actual > scorer(baseline)


async def test_affixes_respect_item_level(bridge: BridgeProcess) -> None:
    low = await bridge.call("list_affixes", {"slot": "Ring 1", "base": "Gold Ring", "itemLevel": 10})
    assert low["affixes"] and all(a["level"] <= 10 for a in low["affixes"])


async def test_jewel_sockets_accept_jewels(bridge: BridgeProcess) -> None:
    sockets = (await bridge.call("search_tree", {"type": "Socket", "limit": 200}))["nodes"]
    socket = min((s for s in sockets if s["pathCost"]), key=lambda s: s["pathCost"])
    await bridge.call("alloc_node", {"id": socket["id"]})
    slots = (await bridge.call("list_jewel_sockets"))["sockets"]
    assert [s["nodeId"] for s in slots] == [socket["id"]]
    slot = slots[0]["slot"]
    assert (await bridge.call("list_uniques_for_slot", {"slot": slot}))["total"] > 0
    rare = await craft_best_rare(
        bridge, slot, score_fields("defence"), make_scorer("defence", await stats_of(bridge)), base="Emerald"
    )
    kinds = [a["type"] for a in rare["affixes"]]
    assert kinds.count("Prefix") <= 2 and kinds.count("Suffix") <= 2


async def test_trade_query_weights_real_mods(bridge: BridgeProcess) -> None:
    result = await bridge.call(
        "trade_query", {"slot": "Ring 1", "statWeights": [{"stat": "TotalEHP", "weightMult": 1}]}, timeout=120
    )
    query = json.loads(result["query"])
    assert query["stats"][0]["type"].startswith("weight")
    assert result["weightedMods"] == len(query["stats"][0]["filters"]) > 5


async def test_import_character(bridge: BridgeProcess) -> None:
    character = {
        "name": "Tester", "class": "Witch", "level": 42, "league": "Standard",
        "equipment": [{
            "id": "x", "frameType": 2, "name": "Doom Loop", "typeLine": "Gold Ring", "baseType": "Gold Ring",
            "inventoryId": "Ring", "ilvl": 60, "properties": [], "explicitMods": ["+50 to maximum Life"],
        }],
        "passives": {"hashes": []},
    }  # fmt: skip
    result = await bridge.call("import_character", {"json": json.dumps({"character": character})})
    assert result["name"] == "Tester"
    assert (await bridge.call("get_character"))["level"] == 42
    items = {s["slot"]: s["itemName"] for s in (await bridge.call("list_slots"))["slots"]}
    assert items["Ring 1"] == "Doom Loop, Gold Ring"
    with pytest.raises(BridgeError, match="character"):
        await bridge.call("import_character", {"json": "{}"})
