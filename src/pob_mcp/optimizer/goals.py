"""Scoring functions for the optimizer.

Which DPS field is meaningful depends on the build (Full DPS only exists once
skills are ticked for it, minion builds report 0 player DPS, ...), so damage is
read from the first usable field in priority order."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

Stats = dict[str, object]
Scorer = Callable[[Stats], float]

GOALS = ("damage", "defence", "balanced")
RESISTS = ("FireResist", "ColdResist", "LightningResist")
RESIST_CAP = 75.0
# Everything the scorers read. Kept small: requesting only these keeps what-ifs fast.
DAMAGE_FIELDS = ["FullDPS", "CombinedDPS", "Minion.CombinedDPS", "TotalDPS", "TotalDot", "AverageDamage"]
DEFENCE_FIELDS = ["Life", "EnergyShield", "Ward", "TotalEHP", *RESISTS, *(f"Missing{r}" for r in RESISTS)]


# Not scored, but a change that worsens a shortfall isn't usable in game.
REQUIREMENT_FIELDS = ["Str", "ReqStr", "Dex", "ReqDex", "Int", "ReqInt", "SpiritUnreserved"]


def _num(stats: Stats, key: str, default: float = 0.0) -> float:
    value = stats.get(key)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return default


def shortfall(stats: Stats) -> float:
    """Attribute points missing for equipped gear and gems, plus over-reserved spirit."""
    missing = sum(max(0.0, _num(stats, f"Req{a}") - _num(stats, a)) for a in ("Str", "Dex", "Int"))
    return missing + max(0.0, -_num(stats, "SpiritUnreserved"))


def score_fields(goal: str) -> list[str]:
    normalized = normalize_goal(goal)
    if normalized == "damage":
        return list(DAMAGE_FIELDS)
    if normalized == "defence":
        return list(DEFENCE_FIELDS)
    return DAMAGE_FIELDS + DEFENCE_FIELDS


def normalize_goal(goal: str) -> str:
    normalized = goal.strip().lower()
    normalized = {"defense": "defence"}.get(normalized, normalized)
    if normalized not in GOALS:
        raise ValueError(f"unknown goal {goal!r} (expected 'damage', 'defence', or 'balanced')")
    return normalized


def damage_score(stats: Stats) -> float:
    full = _num(stats, "FullDPS")
    if full > 0:
        return full
    combined = _num(stats, "CombinedDPS") + _num(stats, "Minion.CombinedDPS")
    if combined > 0:
        return combined
    for key in ("TotalDPS", "TotalDot", "AverageDamage"):
        if _num(stats, key) > 0:
            return _num(stats, key)
    return 0.0


def _missing_resist(stats: Stats, resist: str) -> float:
    # PoB reports the distance to the build's real cap, which can be above 75%.
    if f"Missing{resist}" in stats:
        return _num(stats, f"Missing{resist}")
    return max(0.0, RESIST_CAP - _num(stats, resist)) if resist in stats else 0.0


def defence_score(stats: Stats) -> float:
    pool = _num(stats, "Life") + _num(stats, "EnergyShield") + _num(stats, "Ward")
    # Scale down for uncapped elemental resistances, so the optimizer can't "win" by
    # dumping everything into life/ES. A factor rather than a subtraction: more life and
    # more resistance must both always score higher, however far below the cap a build is.
    missing = sum(_missing_resist(stats, resist) for resist in RESISTS)
    return max(_num(stats, "TotalEHP"), pool) / (1 + missing * 0.01)


@dataclass(frozen=True)
class Baseline:
    dps: float
    defence: float


def balanced_score(stats: Stats, baseline: Baseline, dps_weight: float, defence_weight: float) -> float:
    def change(value: float, base: float) -> float:
        return (value - base) / base if base else 0.0

    return dps_weight * change(damage_score(stats), baseline.dps) + defence_weight * change(
        defence_score(stats), baseline.defence
    )


def make_scorer(
    goal: str,
    baseline_stats: Stats,
    dps_weight: float = 0.5,
    defence_weight: float = 0.5,
) -> Scorer:
    normalized = normalize_goal(goal)
    if normalized == "damage":
        return damage_score
    if normalized == "defence":
        return defence_score
    baseline = Baseline(dps=damage_score(baseline_stats), defence=defence_score(baseline_stats))
    return lambda stats: balanced_score(stats, baseline, dps_weight, defence_weight)
