"""Cost Index (CI 0..200) optimization for AM4 routes.

In AM4, Cost Index scales flight speed (and fuel burn) nonlinearly between
CI 0 (~60% cruise speed, ~45% fuel burn) and CI 200 (100% cruise speed,
100% fuel burn). When a route's daily demand is already exhausted before 24h at
CI 200, lowering the Cost Index preserves 100% of ticket revenue while cutting
fuel burn and wear.

Read-only advisory optimizer: never modifies aircraft CI automatically.
"""
from __future__ import annotations

import math
from typing import Any

from gamemode import EASY, GameMode
from route_optimizer import ENGINE_FUEL, TURNAROUND_H

MIN_CI = 0
MAX_CI = 200


def speed_factor_for_ci(ci: int) -> float:
    """Approximate cruise speed ratio for CI in [0, 200]."""
    clamped = max(MIN_CI, min(MAX_CI, int(ci)))
    return 0.60 + 0.40 * (clamped / 200.0)


def fuel_factor_for_ci(ci: int) -> float:
    """Approximate fuel burn ratio per km for CI in [0, 200]."""
    clamped = max(MIN_CI, min(MAX_CI, int(ci)))
    # Fuel burn scales roughly linearly-to-convexly with CI: ~0.45 at CI 0, 1.00 at CI 200.
    ratio = clamped / 200.0
    return 0.45 + 0.55 * (ratio ** 1.15)


def recommend_cost_index(
    *,
    distance_km: float,
    cruise_speed_kmh: float,
    fuel_lbs_per_km: float,
    layout_yjf: tuple[int, int, int],
    daily_demand_yjf: tuple[int, int, int],
    fares_yjf: tuple[float, float, float],
    fuel_price_per_1000: float = 650.0,
    load_factor: float = 0.85,
    mode: GameMode = EASY,
    extra_stops: int = 0,
    step: int = 10,
) -> dict[str, Any]:
    """Find the Cost Index (0..200) maximizing daily operating margin on one route."""
    if (not all(math.isfinite(x) and x > 0 for x in (distance_km, cruise_speed_kmh, fuel_lbs_per_km, fuel_price_per_1000))
            or any(v < 0 for v in layout_yjf) or not any(layout_yjf)
            or any(v < 0 for v in daily_demand_yjf)):
        return {"status": "parametros_invalidos", "recommended_ci": MAX_CI}

    load = max(0.1, min(1.0, float(load_factor)))
    step = max(1, min(50, int(step)))

    def evaluate(ci: int) -> dict[str, float]:
        eff_speed = cruise_speed_kmh * mode.speed * speed_factor_for_ci(ci)
        legs = 24.0 / (distance_km / eff_speed + TURNAROUND_H * (1 + max(0, extra_stops)))
        sold = tuple(min(daily_demand_yjf[i], layout_yjf[i] * load * legs) for i in range(3))
        revenue = sum(sold[i] * fares_yjf[i] for i in range(3))
        fuel_lbs = legs * fuel_lbs_per_km * ENGINE_FUEL * fuel_factor_for_ci(ci) * distance_km
        fuel_cost = fuel_lbs * fuel_price_per_1000 / 1000.0
        margin = revenue - fuel_cost
        return {
            "ci": ci,
            "legs_per_day": legs,
            "revenue_per_day": revenue,
            "fuel_lbs_per_day": fuel_lbs,
            "fuel_cost_per_day": fuel_cost,
            "margin_after_fuel_usd": margin,
            "passengers_per_day": sum(sold),
        }

    baseline = evaluate(MAX_CI)
    best = baseline
    for ci in range(MIN_CI, MAX_CI + 1, step):
        cand = evaluate(ci)
        if cand["margin_after_fuel_usd"] > best["margin_after_fuel_usd"] + 1.0:
            best = cand

    savings_usd = round(best["margin_after_fuel_usd"] - baseline["margin_after_fuel_usd"], 2)
    fuel_saved_lbs = round(baseline["fuel_lbs_per_day"] - best["fuel_lbs_per_day"], 1)
    demand_saturated = best["ci"] < MAX_CI and best["passengers_per_day"] >= baseline["passengers_per_day"] * 0.99
    return {
        "status": "ok",
        "read_only": True,
        "recommended_ci": int(best["ci"]),
        "baseline_ci": MAX_CI,
        "demand_saturated_below_200": demand_saturated,
        "recommended_legs_per_day": round(best["legs_per_day"], 2),
        "baseline_legs_per_day": round(baseline["legs_per_day"], 2),
        "daily_margin_gain_usd": savings_usd,
        "daily_fuel_saved_lbs": max(0.0, fuel_saved_lbs),
        "reason_ptbr": (
            f"CI {int(best['ci'])} economiza {max(0.0, fuel_saved_lbs):,.0f} lb/dia de combustível "
            f"(+US$ {savings_usd:,.2f}/dia) mantendo a demanda atendida."
            if int(best["ci"]) < MAX_CI else
            "Manter CI 200: a demanda comporta todos os voos em velocidade máxima."
        ),
    }
