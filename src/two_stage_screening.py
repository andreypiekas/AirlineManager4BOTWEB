"""Two-stage hybrid route screening: SQLite 117k pairs -> surgical Top-K live revalidation.

Stage 1 queries the profile's ``native_demand.sqlite3`` (all owned-hub pairs),
filters out occupied routes and physically infeasible pairs, and ranks the Top-K
candidates using ``route_optimizer.estimate_route``.

Stage 2 packages the Top-K finalists into 3-route batches for
``POST /api/admin/route-observation`` and evaluates virgin routes
(``observed_aircraft_on_route == 0`` outside demand events), where ``Today``
equals ``Daily`` by game rule. This never bypasses Gate G0 or fabricates
checkout pricing.
"""
from __future__ import annotations

import sqlite3
import time
from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from airport_catalog import game_code
from gamemode import EASY, GameMode
from native_demand_store import DemandStore
from route_optimizer import CO2_PER_PAX_KM, estimate_route
from ticket_pricing import mode_fares

MIN_SHORT_ROUTE_KM = 400.0
DEFAULT_TOP_K = 15
DEFAULT_MAX_BATCHES = 5


@dataclass(frozen=True)
class _ScreeningCandidate:
    distance: float
    y: int
    j: int
    f: int


def _occupied_pair_keys(occupied_pairs: Sequence[tuple[str, str]] | None) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for pair in occupied_pairs or ():
        if len(pair) != 2:
            continue
        a, b = str(pair[0]).strip().upper(), str(pair[1]).strip().upper()
        if a and b and a != b:
            keys.add((a, b) if a < b else (b, a))
    return keys


def _is_occupied(origin_id: str, dest_id: str, occupied_ids: set[tuple[str, str]],
                 occupied_codes: set[tuple[str, str]]) -> bool:
    id_pair = (origin_id, dest_id) if origin_id < dest_id else (dest_id, origin_id)
    if id_pair in occupied_ids:
        return True
    if occupied_codes:
        o_code = (game_code(origin_id) or "").upper()
        d_code = (game_code(dest_id) or "").upper()
        if o_code and d_code:
            code_pair = (o_code, d_code) if o_code < d_code else (d_code, o_code)
            if code_pair in occupied_codes:
                return True
    return False


def screen_native_demand(
    *,
    model: Mapping[str, Any],
    mode: GameMode = EASY,
    fuel_price: float = 650.0,
    co2_price: float = 125.0,
    load_factor: float = 0.85,
    owned_hub_ids: Sequence[str] | None = None,
    occupied_id_pairs: Sequence[tuple[str, str]] | None = None,
    occupied_code_pairs: Sequence[tuple[str, str]] | None = None,
    min_distance_km: float = MIN_SHORT_ROUTE_KM,
    top_k: int = DEFAULT_TOP_K,
    premium: bool = True,
    optimal_pricing: bool = False,
    allow_stopover: bool = False,
    exclude_event_boosted: bool = False,
    co2_kg_per_pax_km: float = CO2_PER_PAX_KM,
    demand_db_path: Path | None = None,
) -> dict[str, Any]:
    """Stage 1: rank Top-K open routes across owned hubs from native_demand.sqlite3."""
    store = DemandStore(demand_db_path)
    if not store.path.is_file():
        return {
            "status": "sem_banco_demanda",
            "total_rows_scanned": 0,
            "eligible_physical_count": 0,
            "top_k": [],
            "revalidation_batches": [],
            "model_name": model.get("name"),
            "optimal_pricing": bool(optimal_pricing),
            "allow_stopover": bool(allow_stopover),
        }

    max_range = float(model.get("range") or 0)
    min_runway = int(model.get("runway") or 0)
    capacity = int(model.get("capacity") or 0)
    if max_range <= 0 or capacity <= 0:
        return {
            "status": "modelo_invalido",
            "total_rows_scanned": 0,
            "eligible_physical_count": 0,
            "top_k": [],
            "revalidation_batches": [],
            "model_name": model.get("name"),
            "optimal_pricing": bool(optimal_pricing),
            "allow_stopover": bool(allow_stopover),
        }

    hub_filter = [str(h).strip() for h in (owned_hub_ids or ()) if str(h).strip()]
    occ_ids = _occupied_pair_keys(occupied_id_pairs)
    occ_codes = _occupied_pair_keys(occupied_code_pairs)
    limit_k = max(1, min(100, int(top_k)))
    upper_distance = min(25000.0, max_range * 2.0) if allow_stopover else max_range

    where_clause = "WHERE distance_km IS NOT NULL AND distance_km >= ? AND distance_km <= ?"
    params: list[Any] = [float(min_distance_km), float(upper_distance)]
    if min_runway > 0:
        where_clause += " AND (runway_ft IS NULL OR runway_ft >= ?)"
        params.append(min_runway)
    if exclude_event_boosted:
        where_clause += " AND (event_demand_boosted IS NULL OR event_demand_boosted = 0)"
    if hub_filter:
        placeholders = ",".join("?" for _ in hub_filter)
        where_clause += f" AND origin_id IN ({placeholders})"
        params.extend(hub_filter)

    base_select = (
        "SELECT origin_id, destination_id, y, j, f, distance_km, runway_ft, "
        f"event_demand_boosted, observed_at FROM demand {where_clause}"
    )

    scanned = 0
    feasible = 0
    ranked: list[dict[str, Any]] = []
    model_dict = dict(model)
    code_cache: dict[str, str] = {}

    def _code(airport_id: str) -> str:
        cached = code_cache.get(airport_id)
        if cached is None:
            cached = (game_code(airport_id) or airport_id).upper()
            code_cache[airport_id] = cached
        return cached

    with closing(sqlite3.connect(store.path, timeout=5)) as db:
        has_table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'demand'"
        ).fetchone()
        if not has_table:
            return {
                "status": "sem_tabela_demanda",
                "total_rows_scanned": 0,
                "eligible_physical_count": 0,
                "top_k": [],
                "revalidation_batches": [],
                "model_name": model.get("name"),
                "optimal_pricing": bool(optimal_pricing),
            }
        total_matching = int(db.execute(f"SELECT COUNT(*) FROM demand {where_clause}", params).fetchone()[0])
        pool_limit = max(3000, limit_k * 50)
        if total_matching > pool_limit:
            query = f"{base_select} ORDER BY (f * 12 + j * 4 + y) DESC LIMIT ?"
            cursor = db.execute(query, [*params, pool_limit])
            scanned = total_matching
        else:
            cursor = db.execute(base_select, params)
            scanned = total_matching
        for origin_id, dest_id, y, j, f, dist_km, runway_ft, boosted, observed_at in cursor:
            if origin_id == dest_id:
                continue
            id_pair = (origin_id, dest_id) if origin_id < dest_id else (dest_id, origin_id)
            if id_pair in occ_ids:
                continue
            o_code = _code(origin_id)
            d_code = _code(dest_id)
            if occ_codes:
                code_pair = (o_code, d_code) if o_code < d_code else (d_code, o_code)
                if code_pair in occ_codes:
                    continue
            feasible += 1
            raw_dist = float(dist_km)
            needs_stopover = bool(allow_stopover and raw_dist > max_range)
            # Conservative 3% detour estimate for stopover legs (exact stopover validated live in Stage 2).
            eff_dist = min(25000.0, raw_dist * 1.03) if needs_stopover else raw_dist
            cand = _ScreeningCandidate(eff_dist, int(y), int(j), int(f))
            fares = mode_fares(mode, eff_dist, optimal=optimal_pricing)
            econ = estimate_route(
                cand,
                seats=capacity,
                model=model_dict,
                mode=mode,
                load_factor=load_factor,
                fuel_price=fuel_price,
                co2_price=co2_price,
                premium=premium,
                prices=fares,
                co2_kg_per_pax_km=co2_kg_per_pax_km,
            )
            if econ is None or econ.profit_per_day <= 0:
                continue
            ranked.append({
                "origin_id": origin_id,
                "origin_code": o_code,
                "destination_id": dest_id,
                "destination_code": d_code,
                "distance_km": int(round(eff_dist)),
                "direct_distance_km": int(round(raw_dist)),
                "needs_stopover": needs_stopover,
                "runway_ft": int(runway_ft) if runway_ft is not None else None,
                "daily_demand": {"y": int(y), "j": int(j), "f": int(f)},
                "layout_yjf": {"y": econ.layout[0], "j": econ.layout[1], "f": econ.layout[2]},
                "fares_yjf": {"y": fares[0], "j": fares[1], "f": fares[2]},
                "legs_per_day": round(econ.legs_per_day, 2),
                "revenue_per_day": round(econ.revenue_per_day, 2),
                "fuel_cost_per_day": round(econ.fuel_cost_per_day, 2),
                "co2_cost_per_day": round(econ.co2_cost_per_day, 2),
                "profit_per_day": round(econ.profit_per_day, 2),
                "event_demand_boosted": bool(boosted) if boosted is not None else None,
                "observed_at": float(observed_at),
            })

    ranked.sort(key=lambda row: (row["profit_per_day"], row["revenue_per_day"]), reverse=True)
    finalists = ranked[:limit_k]

    # Build ready-to-submit 3-route batches for POST /api/admin/route-observation.
    batches: list[dict[str, Any]] = []
    for idx in range(0, min(len(finalists), DEFAULT_MAX_BATCHES * 3), 3):
        chunk = finalists[idx:idx + 3]
        batches.append({
            "routes": [
                {
                    "origin_id": row["origin_id"],
                    "destination_id": row["destination_id"],
                    "distance_km": max(1, int(row["distance_km"])),
                }
                for row in chunk
            ]
        })

    return {
        "status": "ok" if finalists else "sem_candidatos",
        "generated_at": time.time(),
        "total_rows_scanned": scanned,
        "eligible_physical_count": feasible,
        "profitable_count": len(ranked),
        "model_name": model.get("name"),
        "mode": mode.key,
        "optimal_pricing": bool(optimal_pricing),
        "allow_stopover": bool(allow_stopover),
        "fuel_price": fuel_price,
        "co2_price": co2_price,
        "co2_kg_per_pax_km": co2_kg_per_pax_km,
        "top_k": finalists,
        "revalidation_batches": batches,
    }


def evaluate_virgin_route_eligibility(
    observed_route: Mapping[str, Any],
    *,
    model: Mapping[str, Any],
    mode: GameMode = EASY,
    optimal_pricing: bool = False,
    max_age_seconds: float = 900.0,
    now: float | None = None,
) -> dict[str, Any]:
    """Stage 2: assess a live-observed route when Parked == 0 hides Today/preview.

    When AM4 confirms ``observed_aircraft_on_route == 0`` and no active demand
    event, remaining daily demand equals ``Daily`` by game rule. Reference fares
    come from the verified GameMode formula unless a live preview quote is present.
    """
    now = time.time() if now is None else now
    reasons: list[str] = []
    if observed_route.get("status") != "observed":
        reasons.append("rota_nao_observada")
    stamp = observed_route.get("observed_at")
    if type(stamp) not in (int, float) or not 0 <= now - float(stamp) <= max_age_seconds:
        reasons.append("observacao_expirada")

    detail = observed_route.get("detail") if isinstance(observed_route.get("detail"), Mapping) else {}
    if not detail:
        reasons.append("detalhe_ausente")

    on_route = detail.get("observed_aircraft_on_route")
    if on_route != 0:
        reasons.append("rota_ja_ocupada_ou_indeterminada")
    if detail.get("event_demand_boosted") is not False:
        reasons.append("evento_de_demanda_ativo_ou_incerto")

    daily = detail.get("daily_demand")
    if (not isinstance(daily, Mapping)
            or any(type(daily.get(cls)) is not int or daily[cls] < 0 for cls in ("y", "j", "f"))):
        reasons.append("demanda_diaria_ausente")
        daily = None

    dist = detail.get("distance_km")
    max_range = float(model.get("range") or 0)
    min_runway = int(model.get("runway") or 0)
    if type(dist) not in (int, float) or float(dist) < MIN_SHORT_ROUTE_KM or float(dist) > max_range:
        reasons.append("distancia_fora_do_alcance_ou_curta")

    dest_runway = detail.get("destination_runway_ft")
    if min_runway > 0 and (type(dest_runway) is not int or dest_runway < min_runway):
        reasons.append("pista_destino_insuficiente")

    quote = observed_route.get("existing_aircraft_quote")
    if isinstance(quote, Mapping) and isinstance(quote.get("fares_yjf"), Mapping):
        fares = quote["fares_yjf"]
        fare_source = "game_route_preview"
        route_fee = quote.get("route_fee")
    elif type(dist) in (int, float) and float(dist) > 0:
        y_f, j_f, f_f = mode_fares(mode, float(dist), optimal=optimal_pricing)
        fares = {"y": y_f, "j": j_f, "f": f_f}
        fare_source = "gamemode_formula_reference"
        route_fee = None
    else:
        fares = None
        fare_source = None
        route_fee = None

    eligible = not reasons and daily is not None and fares is not None
    return {
        "eligible_for_g3_review": eligible,
        "virgin_route": on_route == 0,
        "effective_remaining_demand": dict(daily) if (eligible and daily is not None) else None,
        "demand_source": "virgin_route_daily_equals_today" if eligible else None,
        "fares_yjf": fares,
        "fare_source": fare_source,
        "route_fee_usd": route_fee,
        "reasons": reasons,
        "read_only": True,
    }
