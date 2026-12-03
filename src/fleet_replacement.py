"""Compare expanding the PAX hangar vs. replacing a low-margin aircraft.

Late-game PAX hangar slots can exceed US$ 180M each. Buying a new aircraft
(e.g. A380-800 at ~US$ 216M) + a new hangar slot (~US$ 181M) costs ~US$ 397M,
whereas retiring a legacy small/medium aircraft frees its slot immediately and
recovers resale cash, dramatically lowering payback when the incumbent's daily
margin is much smaller than the replacement's.

Read-only advisory calculator: never sells aircraft or buys hangars.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

DEFAULT_RESALE_FRACTION = 0.70  # Conservative AM4 baseline when live resale quote is absent


def evaluate_fleet_replacement(
    *,
    fleet_entries: Sequence[Mapping[str, Any]],
    new_aircraft_cost_usd: int,
    new_aircraft_daily_profit_usd: float,
    hangar_slot_cost_usd: int,
    hangar_free_slots: int = 0,
    resale_fraction: float = DEFAULT_RESALE_FRACTION,
    max_candidates: int = 10,
) -> dict[str, Any]:
    """Rank whether expanding the hangar or replacing an existing plane wins on ROI/payback."""
    if (type(new_aircraft_cost_usd) is not int or new_aircraft_cost_usd <= 0
            or not math.isfinite(new_aircraft_daily_profit_usd) or new_aircraft_daily_profit_usd <= 0
            or type(hangar_slot_cost_usd) is not int or hangar_slot_cost_usd < 0):
        return {
            "status": "parametros_invalidos",
            "recommendation": "inconclusivo",
            "expand_option": None,
            "replacement_candidates": [],
        }

    # If a free hangar slot already exists, no slot fee is needed for the next aircraft.
    effective_slot_cost = 0 if (type(hangar_free_slots) is int and hangar_free_slots > 0) else hangar_slot_cost_usd
    expand_capex = new_aircraft_cost_usd + effective_slot_cost
    expand_payback = round(expand_capex / new_aircraft_daily_profit_usd, 2)
    expand_roi = round((new_aircraft_daily_profit_usd * 365.0 / expand_capex) * 100.0, 2)
    expand_option = {
        "capex_usd": expand_capex,
        "hangar_slot_cost_usd": effective_slot_cost,
        "daily_profit_gain_usd": round(new_aircraft_daily_profit_usd, 2),
        "payback_days": expand_payback,
        "roi_365d_pct": expand_roi,
    }

    fraction = max(0.0, min(0.95, float(resale_fraction)))
    candidates: list[dict[str, Any]] = []

    for row in fleet_entries:
        if not isinstance(row, Mapping):
            continue
        incumbent_profit = row.get("daily_profit_usd")
        if type(incumbent_profit) not in (int, float) or not math.isfinite(incumbent_profit):
            continue
        incumbent_profit = float(incumbent_profit)
        net_daily_gain = new_aircraft_daily_profit_usd - incumbent_profit
        if net_daily_gain <= 0:
            continue

        explicit_resale = row.get("resale_value_usd")
        purchase_price = row.get("purchase_price_usd")
        if type(explicit_resale) is int and explicit_resale >= 0:
            resale = explicit_resale
            resale_source = "observed"
        elif type(purchase_price) is int and purchase_price > 0:
            resale = int(round(purchase_price * fraction))
            resale_source = "estimated_fraction"
        else:
            resale = 0
            resale_source = "conservative_zero"

        net_capex = max(1, new_aircraft_cost_usd - resale)
        payback = round(net_capex / net_daily_gain, 2)
        roi = round((net_daily_gain * 365.0 / net_capex) * 100.0, 2)
        capex_saved = expand_capex - net_capex
        beats_expand = payback < expand_payback and effective_slot_cost > 0

        candidates.append({
            "aircraft_id": row.get("aircraft_id"),
            "registration": row.get("registration"),
            "model": row.get("model"),
            "route": row.get("route"),
            "incumbent_daily_profit_usd": round(incumbent_profit, 2),
            "net_daily_profit_gain_usd": round(net_daily_gain, 2),
            "resale_value_usd": resale,
            "resale_source": resale_source,
            "net_capex_usd": net_capex,
            "capex_saved_vs_hangar_usd": capex_saved,
            "payback_days": payback,
            "roi_365d_pct": roi,
            "beats_hangar_expansion": beats_expand,
        })

    candidates.sort(key=lambda item: (item["payback_days"], -item["net_daily_profit_gain_usd"]))
    top = candidates[:max(1, min(50, int(max_candidates)))]

    if effective_slot_cost == 0:
        recommendation = "usar_vaga_livre"
        reason = (f"Há {hangar_free_slots} vaga(s) livre(s) no hangar PAX; não é necessário pagar "
                  "expansão nem vender aeronaves agora.")
    elif top and top[0]["beats_hangar_expansion"]:
        best = top[0]
        recommendation = "substituir_aeronave"
        reason = (
            f"Substituir {best.get('registration') or best.get('model')} reduz o payback de "
            f"{expand_payback:.1f} para {best['payback_days']:.1f} dias e economiza "
            f"US$ {best['capex_saved_vs_hangar_usd']:,} frente à compra de vaga de hangar."
        )
    else:
        recommendation = "expandir_hangar"
        reason = (f"Expandir o hangar (payback {expand_payback:.1f} dias) supera substituir qualquer "
                  "aeronave avaliada da frota atual.")

    return {
        "status": "ok",
        "read_only": True,
        "recommendation": recommendation,
        "reason_ptbr": reason,
        "hangar_free_slots": hangar_free_slots,
        "expand_option": expand_option,
        "replacement_candidates": top,
    }
