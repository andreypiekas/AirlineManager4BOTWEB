"""Optimal ticket pricing multipliers above AM4 Autoprice.

In Airline Manager 4, Autoprice leaves 4-10% ticket revenue on the table.
Raising fares to the game's optimal multiplier band (minus $1 safety margin)
lifts revenue per leg without burning additional fuel or CO2.

Disabled by default (``options.optimal_ticket_pricing = off``) to preserve
legacy behavior until explicitly enabled by the operator.
"""
from __future__ import annotations

import math
from typing import Iterable

from gamemode import GameMode

# Conservative AM4 community multipliers proven safe against zero-demand drop-off.
OPTIMAL_MULTIPLIERS: dict[str, tuple[float, float, float]] = {
    "easy": (1.10, 1.08, 1.06),
    "realism": (1.08, 1.06, 1.04),
}


def multipliers_for_mode(mode: GameMode | str | None) -> tuple[float, float, float]:
    key = mode.key if isinstance(mode, GameMode) else str(mode or "easy").strip().casefold()
    return OPTIMAL_MULTIPLIERS.get(key, OPTIMAL_MULTIPLIERS["easy"])


def optimal_fare(autoprice: float | int, multiplier: float) -> int:
    """Compute one class fare: floor(autoprice * mult) - 1, never below autoprice."""
    base = max(0, int(round(float(autoprice))))
    if base <= 0 or not math.isfinite(multiplier) or multiplier <= 1.0:
        return base
    lifted = math.floor(base * multiplier) - 1
    return max(base, lifted)


def optimal_fares(
    autoprices: Iterable[float | int],
    mode: GameMode | str | None,
    *,
    enabled: bool = True,
    multipliers: tuple[float, float, float] | None = None,
) -> tuple[int, int, int]:
    """Return (Y, J, F) integer ticket fares with optional optimal uplift."""
    raw = tuple(autoprices)
    if len(raw) != 3:
        raise ValueError("Informe exatamente três tarifas (Y, J, F).")
    base = tuple(max(0, int(round(float(value)))) for value in raw)
    if not enabled:
        return base  # type: ignore[return-value]
    mults = multipliers if multipliers is not None else multipliers_for_mode(mode)
    return tuple(optimal_fare(price, mult) for price, mult in zip(base, mults))  # type: ignore[return-value]


def mode_fares(mode: GameMode, distance_km: float, *, optimal: bool = False) -> tuple[int, int, int]:
    """Derive (Y, J, F) fares from GameMode formulas, optionally with optimal uplift."""
    auto = tuple(mode.fare(cls, distance_km) for cls in range(3))
    return optimal_fares(auto, mode, enabled=optimal)


def fare_uplift_summary(autoprices: Iterable[float | int], mode: GameMode | str | None) -> dict:
    """Explain exact per-passenger revenue uplift by cabin class."""
    base = optimal_fares(autoprices, mode, enabled=False)
    opt = optimal_fares(base, mode, enabled=True)
    classes = ("y", "j", "f")
    details = {}
    for idx, cls in enumerate(classes):
        delta = opt[idx] - base[idx]
        pct = round((delta / base[idx]) * 100.0, 2) if base[idx] > 0 else 0.0
        details[cls] = {
            "autoprice": base[idx],
            "optimal": opt[idx],
            "delta_usd": delta,
            "uplift_pct": pct,
        }
    return {
        "mode": mode.key if isinstance(mode, GameMode) else str(mode or "easy"),
        "multipliers": multipliers_for_mode(mode),
        "classes": details,
    }
