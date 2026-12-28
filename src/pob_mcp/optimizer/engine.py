"""Optimizer search loop.

Each round scores every candidate change with PoB's what-if calculator, applies
the best one for real, and checks that the real result matches the prediction.
Tree changes can also be respecs: refund a weak branch and spend the points
elsewhere, which lets the search leave local optima that adding alone cannot.
It remains a heuristic, not a proof of the best possible build.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from ..bridge import BridgeError, BridgeProcess
from .crafting import craft_best_rare
from .evaluate import score_all
from .goals import Scorer, make_scorer, score_fields
from .moves import GEAR_SLOTS, Move, config_moves, gem_moves, gem_slots, item_moves, respec_move, tree_moves

VALID_SCOPES = ("tree", "respec", "gems", "items", "jewels", "rares", "config")
DEFAULT_SCOPES = ("tree", "respec", "gems", "items", "jewels")
MIN_RELATIVE_GAIN = 1e-4
RESPEC_SHORTLIST = 10
GEM_SHORTLIST = 25
ITEM_SHORTLIST = 60

Progress = Callable[[int, int, str], Awaitable[None]]


@dataclass
class Options:
    goal: str = "balanced"
    scope: tuple[str, ...] = DEFAULT_SCOPES
    max_changes: int = 15
    max_seconds: float = 90.0
    dps_weight: float = 0.5
    defence_weight: float = 0.5
    tree_radius: int = 8
    extra_points: int | None = None
    attribute: str = "Strength"
    config_options: list[str] = field(default_factory=list)
    allowed_uniques: frozenset[str] | None = None
    rare_roll: float = 0.5
    rare_item_level: int = 82


@dataclass
class OptimizeResult:
    baseline_stats: dict
    final_stats: dict
    baseline_score: float
    final_score: float
    applied: list[dict]
    stopped_reason: str
    evaluated: int


class Search:
    def __init__(self, bridge: BridgeProcess, options: Options, fields: list[str], scorer: Scorer):
        self.bridge = bridge
        self.options = options
        self.fields = fields
        self.scorer = scorer
        self.evaluated = 0
        self.rejected: set[str] = set()
        self._shortlists: dict[object, set[str]] = {}

    async def score(self, moves: list[Move]) -> list[tuple[float, Move]]:
        """Moves PoB accepted, best first."""
        moves = [m for m in moves if m.label not in self.rejected]
        self.evaluated += len(moves)
        scores = await score_all(self.bridge, [m.candidate for m in moves], self.fields, self.scorer)
        scored = [(s, m) for s, m in zip(scores, moves) if s is not None]
        return sorted(scored, key=lambda pair: pair[0], reverse=True)

    async def tree(self, current: float, points: int, ascendancy: int) -> list[tuple[float, Move]]:
        """The best tree options, compared per point spent since points are the scarce resource."""
        scope = self.options.scope
        additions, removals = await tree_moves(self.bridge, self.options.tree_radius, self.options.attribute)
        scored_additions = await self.score(additions)
        best: list[tuple[float, Move]] = []
        if "tree" in scope:
            affordable = [(s, m) for s, m in scored_additions if m.fits(points, ascendancy) and s > current]
            if affordable:
                best.append(max(affordable, key=lambda p: (p[0] - current) / max(p[1].points + p[1].ascendancy_points, 1)))
        if "respec" in scope and removals:
            gains = [m for s, m in scored_additions if s > current]
            pairs = []
            for _, removal in (await self.score(removals))[:RESPEC_SHORTLIST]:
                # The best additions this particular refund can pay for. Main tree and
                # ascendancy points can't pay for each other.
                affordable_pairs = (
                    respec_move(removal, addition)
                    for addition in gains
                    if bool(removal.ascendancy_points) == bool(addition.ascendancy_points)
                )
                pairs += [p for p in affordable_pairs if p.fits(points, ascendancy)][:RESPEC_SHORTLIST]
            best += (await self.score(pairs))[:1]
        return best

    async def shortlisted(self, key: object, moves: list[Move], keep: int) -> list[tuple[float, Move]]:
        """Score everything once, then only revisit the options that ranked well."""
        known = self._shortlists.get(key)
        scored = await self.score([m for m in moves if known is None or m.label in known])
        if known is None:
            self._shortlists[key] = {m.label for _, m in scored[:keep]}
        return scored

    async def gems(self) -> list[tuple[float, Move]]:
        scored: list[tuple[float, Move]] = []
        for slot in await gem_slots(self.bridge):
            group = ("gems", slot["group"])
            known = self._shortlists.get(group)
            results = await self.score(gem_moves(slot, only=known))
            if known is None:
                self._shortlists[group] = {m.candidate["gem"]["gemId"] for _, m in results[:GEM_SHORTLIST]}
            scored += results[:1]
        return scored

    async def rares(self) -> list[tuple[float, Move]]:
        """One crafted rare per filled gear slot. Crafting is the slowest scope, so it runs once per slot."""
        moves = []
        for slot in (await self.bridge.call("list_slots"))["slots"]:
            name = slot["slot"]
            if name not in GEAR_SLOTS or not slot["itemId"] or ("rare", name) in self._shortlists:
                continue
            self._shortlists[("rare", name)] = set()
            try:
                rare = await craft_best_rare(
                    self.bridge, name, self.fields, self.scorer,
                    item_level=self.options.rare_item_level, roll=self.options.rare_roll,
                )  # fmt: skip
            except (BridgeError, ValueError):
                continue
            lines = "; ".join(line for affix in rare["affixes"] for line in affix["lines"])
            moves.append(
                Move(
                    label=f"Craft {rare['base']} for {name}: {lines}",
                    kind="rare",
                    candidate={"item": {"slot": name, "text": rare["itemText"]}},
                    commands=[("equip_item_raw", {"text": rare["itemText"], "slot": name})],
                )
            )
        return await self.score(moves)

    async def round(self, current: float, points: int, ascendancy: int) -> tuple[float, Move] | None:
        scope, options = self.options.scope, self.options
        found: list[tuple[float, Move]] = []
        if "tree" in scope or "respec" in scope:
            found += await self.tree(current, points, ascendancy)
        if "gems" in scope:
            found += await self.gems()
        level = (await self.bridge.call("get_character"))["level"]
        if "items" in scope:
            moves = await item_moves(self.bridge, list(GEAR_SLOTS), level, options.allowed_uniques)
            found += (await self.shortlisted("items", moves, ITEM_SHORTLIST))[:1]
        if "jewels" in scope:
            sockets = [s["slot"] for s in (await self.bridge.call("list_jewel_sockets"))["sockets"]]
            moves = await item_moves(self.bridge, sockets, level, options.allowed_uniques)
            # Keyed by the sockets, since new ones appear as the tree grows.
            found += (await self.shortlisted(("jewels", tuple(sockets)), moves, ITEM_SHORTLIST))[:1]
        if "rares" in scope:
            found += await self.rares()
        if "config" in scope:
            found += (await self.score(await config_moves(self.bridge, options.config_options)))[:1]
        better = [pair for pair in found if pair[0] - current > MIN_RELATIVE_GAIN * max(abs(current), 1e-9)]
        return max(better, key=lambda pair: pair[0]) if better else None


async def _no_progress(done: int, total: int, message: str) -> None:
    return None


async def optimize(bridge: BridgeProcess, options: Options, progress: Progress = _no_progress) -> OptimizeResult:
    unknown = set(options.scope) - set(VALID_SCOPES)
    if unknown:
        raise ValueError(f"unknown scope entries: {sorted(unknown)} (expected any of {list(VALID_SCOPES)})")
    if "config" in options.scope and not options.config_options:
        raise ValueError("the config scope needs config_options: name the options you accept being changed")

    started = time.monotonic()
    fields = score_fields(options.goal)

    async def read_score() -> tuple[dict, float]:
        stats = (await bridge.call("get_stats"))["stats"]
        return stats, scorer(stats)

    baseline_stats = (await bridge.call("get_stats"))["stats"]
    scorer = make_scorer(options.goal, baseline_stats, options.dps_weight, options.defence_weight)
    baseline_score = current = scorer(baseline_stats)
    search = Search(bridge, options, fields, scorer)
    budget = await bridge.call("point_budget")
    points = max(budget["remaining"], 0) if options.extra_points is None else options.extra_points
    ascendancy = max(budget["ascendancyRemaining"], 0)
    applied: list[dict] = []
    stopped = "reached max_changes"

    while len(applied) < options.max_changes:
        if time.monotonic() - started > options.max_seconds:
            stopped = "reached max_seconds"
            break
        await progress(len(applied), options.max_changes, f"{len(applied)} changes applied")
        best = await search.round(current, points, ascendancy)
        if best is None:
            stopped = "no further improvement found"
            break
        _, move = best
        snapshot = await bridge.snapshot()
        try:
            for method, params in move.commands:
                await bridge.call(method, params)
            _, actual = await read_score()
        except BridgeError:
            if not bridge.running:
                raise
            actual = current
        if actual <= current:
            # The prediction didn't hold (e.g. the change disabled another item). Undo and move on.
            await bridge.restore(snapshot)
            search.rejected.add(move.label)
            continue
        applied.append({"change": move.label, "kind": move.kind, "points": move.points + move.ascendancy_points, "scoreGain": actual - current})
        current = actual
        points -= move.points
        ascendancy -= move.ascendancy_points

    final_stats, final_score = await read_score()
    return OptimizeResult(
        baseline_stats=baseline_stats,
        final_stats=final_stats,
        baseline_score=baseline_score,
        final_score=final_score,
        applied=applied,
        stopped_reason=stopped,
        evaluated=search.evaluated,
    )
