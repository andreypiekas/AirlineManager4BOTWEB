"""Advisory analytics over observed airline staff counts and daily salaries.

Consumes the read-only snapshot from ``staff_observations.py`` to compute daily
payroll per aircraft, payroll share of daily revenue, and actionable guidance
for training (fuel/CO2 reduction) and morale management.

For dashboard visibility, if the strict 15-minute window expired between long
cycles, falls back to the last valid persisted observation on disk with
``stale=True`` and ``age_minutes`` explicitly reported (never weakening G0).
"""
from __future__ import annotations

import json
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import paths
from staff_observations import FILENAME, SOURCE, staff_snapshot, validate_staff


def _last_persisted_staff(path: Path | None = None, *, now: float | None = None) -> dict[str, Any] | None:
    target = path if path is not None else paths.current().data / FILENAME
    now = time.time() if now is None else now
    try:
        saved = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(saved, dict) or saved.get("source") != SOURCE:
        return None
    stamp = saved.get("observed_at")
    staff = validate_staff(saved.get("staff"))
    if staff is None or type(stamp) not in (int, float) or stamp <= 0:
        return None
    age_sec = max(0.0, now - float(stamp))
    return {
        "status": "stale",
        "observed_at": float(stamp),
        "age_minutes": round(age_sec / 60.0, 1),
        "staff": staff,
    }


def analyze_staff(
    *,
    staff_data: Mapping[str, Any] | None = None,
    fleet_size: int | None = None,
    daily_revenue_usd: float | None = None,
    allow_stale_display: bool = True,
) -> dict[str, Any]:
    """Compute per-aircraft payroll overhead and advisory notes."""
    stale = False
    age_minutes: float | None = None
    if isinstance(staff_data, Mapping):
        snapshot = dict(staff_data)
    else:
        snapshot = staff_snapshot()
        if snapshot.get("status") != "observed" and allow_stale_display:
            fallback = _last_persisted_staff()
            if fallback is not None:
                snapshot = fallback
                stale = True
                age_minutes = fallback["age_minutes"]

    staff = snapshot.get("staff") if snapshot.get("status") in ("observed", "stale") else None
    if not isinstance(staff, Mapping):
        return {
            "status": "sem_observacao_staff",
            "read_only": True,
            "stale": False,
            "age_minutes": None,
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
    if stale and age_minutes is not None:
        recommendations.append(f"Última leitura de pessoal há {age_minutes:.0f} min (aguardando atualização no ciclo).")
    if not recommendations:
        recommendations.append("Monitore a moral da equipe após expansões rápidas de frota.")

    return {
        "status": "ok",
        "read_only": True,
        "stale": stale,
        "age_minutes": age_minutes,
        "observed_at": snapshot.get("observed_at"),
        "total_headcount": total_headcount,
        "daily_payroll_usd": total_daily,
        "payroll_per_aircraft_usd": per_aircraft,
        "payroll_pct_of_revenue": pct_rev,
        "roles": dict(staff),
        "recommendations": recommendations,
    }
