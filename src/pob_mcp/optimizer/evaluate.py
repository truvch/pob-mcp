"""Batched what-if evaluation on top of the bridge's `evaluate` method."""

from __future__ import annotations

from typing import Any

from ..bridge import BridgeProcess
from .goals import REQUIREMENT_FIELDS, Scorer, shortfall

Candidate = dict[str, Any]
# Small enough that one batch stays far below the RPC timeout even on slow builds.
BATCH_SIZE = 40
BATCH_TIMEOUT = 120.0


async def evaluate(
    bridge: BridgeProcess, candidates: list[Candidate], fields: list[str]
) -> tuple[dict, list[dict | None], list[str | None]]:
    """Return (baseline stats, stats per candidate, error per candidate)."""
    baseline: dict = {}
    stats: list[dict | None] = []
    errors: list[str | None] = []
    for start in range(0, max(len(candidates), 1), BATCH_SIZE):
        batch = candidates[start : start + BATCH_SIZE]
        response = await bridge.call("evaluate", {"candidates": batch, "fields": fields}, timeout=BATCH_TIMEOUT)
        baseline = response["baseline"]
        for result in response["results"]:
            stats.append(result.get("stats"))
            errors.append(result.get("error"))
    return baseline, stats, errors


async def score_all(
    bridge: BridgeProcess, candidates: list[Candidate], fields: list[str], scorer: Scorer, usable_only: bool = True
) -> list[float | None]:
    """Score each candidate; None where PoB rejected it, or (with usable_only) where it would leave
    the character further from meeting its attribute and spirit requirements."""
    if not candidates:
        return []
    baseline, stats, _ = await evaluate(bridge, candidates, fields + REQUIREMENT_FIELDS)
    limit = shortfall(baseline) + 1e-6 if usable_only else float("inf")
    return [scorer(s) if s is not None and shortfall(s) <= limit else None for s in stats]
