"""Advisory analytics over observed airline staff counts and daily salaries.

Consumes the read-only snapshot from ``staff_observations.py`` to compute daily
payroll per aircraft, payroll share of daily revenue, and actionable guidance
for training (fuel/CO2 reduction) and morale management.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from staff_observations import staff_snapshot


def analyze_staff(
    *,
    staff_data: Mapping[str, Any] | None = None,
    fleet_size: int | None = None,
    daily_revenue_usd: float | None = None,
) -> dict[str, Any]:
    """Compute per-aircraft payroll overhead and advisory notes."""
    snapshot = dict(staff_data) if isinstance(staff_data, Mapping) else staff_snapshot()
    staff = snapshot.get("staff") if snapshot.get("status") == "observed" else None
    if not isinstance(staff, Mapping):
        return {
            "status": "sem_observacao_staff",
            "read_only": True,
            "daily_payroll_usd": None,
            "payroll_per_aircraft_usd": None,
            "payroll_pct_of_revenue": None,
            "roles": None,
            "recommendations": [
                "Aguarde o próximo ciclo de observação de pessoal para medir folha salarial e impacto por aeronave."
            ],
        }

    total_daily = sum(int(role.get("daily_total", 0)) for role in staff.values() if isinstance(role, Mapping))
    total_headcount = sum(int(role.get("count", 0)) for role in staff.values() if isinstance(role, Mapping))
    per_aircraft = (round(total_daily / fleet_size, 2)
                    if type(fleet_size) is int and fleet_size > 0 else None)
    pct_rev = (round((total_daily / float(daily_revenue_usd)) * 100.0, 2)
               if isinstance(daily_revenue_usd, (int, float)) and daily_revenue_usd > 0 else None)

    recommendations: list[str] = []
    if pct_rev is not None and pct_rev > 8.0:
        recommendations.append(
            f"Folha diária representa {pct_rev:.1f}% da receita; revise salários excedentes mantendo moral alta."
        )
    elif pct_rev is not None:
        recommendations.append(
            f"Folha diária controlada ({pct_rev:.1f}% da receita diária)."
        )
    if type(fleet_size) is int and fleet_size >= 50:
        recommendations.append(
            "Priorize treinamentos de redução de combustível e CO₂ na equipe: o retorno escala com toda a frota."
        )
    if not recommendations:
        recommendations.append("Monitore a moral da equipe após expansões rápidas de frota.")

    return {
        "status": "ok",
        "read_only": True,
        "observed_at": snapshot.get("observed_at"),
        "total_headcount": total_headcount,
        "daily_payroll_usd": total_daily,
        "payroll_per_aircraft_usd": per_aircraft,
        "payroll_pct_of_revenue": pct_rev,
        "roles": dict(staff),
        "recommendations": recommendations,
    }
