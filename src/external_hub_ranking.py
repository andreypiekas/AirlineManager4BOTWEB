"""Fast, read-only external (new) hub opportunity ranker backed by native SQLite + hub_expansion.json.

Combines:
1. Observed external hub prices, points, names and demand samples from ``hub_expansion.json``;
2. Real observed routes in ``native_demand.sqlite3`` (inbound/outbound demand & runway_ft);
3. Offline IATA/ICAO codes from ``airport_catalog``;
4. Target aircraft economics (``route_optimizer.estimate_route`` + ``ticket_pricing.mode_fares``).

Never buys hubs or mutates game state. Designed to respond in <200 ms even on Raspberry Pi.
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import paths
from airport_catalog import game_code
from gamemode import EASY, GameMode
from native_demand_store import DemandStore
from route_optimizer import CO2_PER_PAX_KM, estimate_route
from ticket_pricing import mode_fares


@dataclass(frozen=True)
class _RouteSample:
    distance: float
    y: int
    j: int
    f: int


def _load_hub_expansion_file(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def rank_external_hubs(
    *,
    model: Mapping[str, Any],
    owned_hub_ids: Sequence[str],
    mode: GameMode = EASY,
    fuel_price: float = 650.0,
    co2_price: float = 125.0,
    load_factor: float = 0.85,
    optimal_pricing: bool = False,
    allow_stopover: bool = False,
    limit: int = 25,
    demand_db_path: Path | None = None,
    hub_expansion_path: Path | None = None,
) -> dict[str, Any]:
    """Rank top candidate external hubs using real observed prices, demand, and aircraft economics."""
    data_dir = paths.current().data
    exp_path = Path(hub_expansion_path) if hub_expansion_path is not None else data_dir / "hub_expansion.json"
    store = DemandStore(demand_db_path)

    owned = {str(h).strip() for h in owned_hub_ids if str(h).strip()}
    max_range = float(model.get("range") or 14500.0)
    effective_max_dist = min(25000.0, max_range * 2.0) if allow_stopover else max_range
    min_runway = int(model.get("runway") or 0)
    capacity = int(model.get("capacity") or 600)
    aircraft_price = int(model.get("price") or 215_629_503)
    model_dict = dict(model)

    raw_exp = _load_hub_expansion_file(exp_path)
    raw_candidates = raw_exp.get("candidates")
    if isinstance(raw_candidates, dict):
        cand_map: dict[str, dict[str, Any]] = {
            str(k): dict(v) for k, v in raw_candidates.items() if isinstance(v, dict)
        }
    elif isinstance(raw_candidates, list):
        cand_map = {
            str(v.get("id")): dict(v) for v in raw_candidates if isinstance(v, dict) and v.get("id")
        }
    else:
        cand_map = {}

    # Aggregate best observed route stats per candidate hub from native_demand.sqlite3
    # (inbound routes from owned hubs to destination X are real AM4 demand touching airport X).
    hub_stats: dict[str, dict[str, Any]] = {}
    sqlite_rows = 0
    if store.path.is_file():
        with closing(sqlite3.connect(store.path, timeout=5)) as db:
            has_table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'demand'"
            ).fetchone()
            if has_table:
                where = "WHERE distance_km >= 400 AND distance_km <= ?"
                params: list[Any] = [effective_max_dist]
                if min_runway > 0:
                    where += " AND (runway_ft IS NULL OR runway_ft >= ?)"
                    params.append(min_runway)
                rows = db.execute(
                    f"SELECT origin_id, destination_id, y, j, f, distance_km, runway_ft "
                    f"FROM demand {where} ORDER BY (f * 12 + j * 4 + y) DESC LIMIT 12000",
                    params,
                ).fetchall()
                sqlite_rows = len(rows)
                for orig_id, dest_id, y, j, f, dist_km, runway_ft in rows:
                    o_id, d_id = str(orig_id), str(dest_id)
                    # Evaluate non-owned endpoint(s)
                    for hub_id, peer_id in ((d_id, o_id), (o_id, d_id)):
                        if hub_id in owned or hub_id == peer_id:
                            continue
                        eff_dist = float(dist_km) * (1.03 if float(dist_km) > max_range else 1.0)
                        fares = mode_fares(mode, eff_dist, optimal=optimal_pricing)
                        econ = estimate_route(
                            _RouteSample(eff_dist, int(y), int(j), int(f)),
                            seats=capacity,
                            model=model_dict,
                            mode=mode,
                            load_factor=load_factor,
                            fuel_price=fuel_price,
                            co2_price=co2_price,
                            premium=True,
                            prices=fares,
                            co2_kg_per_pax_km=CO2_PER_PAX_KM,
                        )
                        if econ is None or econ.profit_per_day <= 0:
                            continue
                        st = hub_stats.get(hub_id)
                        if st is None:
                            st = {
                                "runway_ft": int(runway_ft) if runway_ft is not None else None,
                                "profits": [],
                                "best_profit": 0.0,
                                "best_peer_id": peer_id,
                                "best_distance_km": int(round(eff_dist)),
                                "best_needs_stopover": float(dist_km) > max_range,
                                "strong_routes": 0,
                            }
                            hub_stats[hub_id] = st
                        if runway_ft is not None and (st["runway_ft"] is None or int(runway_ft) > st["runway_ft"]):
                            st["runway_ft"] = int(runway_ft)
                        p_day = float(econ.profit_per_day)
                        st["profits"].append(p_day)
                        if p_day >= 3_000_000.0:
                            st["strong_routes"] += 1
                        if p_day > st["best_profit"]:
                            st["best_profit"] = p_day
                            st["best_peer_id"] = peer_id
                            st["best_distance_km"] = int(round(eff_dist))
                            st["best_needs_stopover"] = float(dist_km) > max_range

    # Also incorporate direct external hub demand samples saved in hub_expansion.json
    demand_block = raw_exp.get("demand_samples") if isinstance(raw_exp.get("demand_samples"), dict) else {}
    for hub_id, sample_list in demand_block.items():
        hid = str(hub_id)
        if hid in owned or not isinstance(sample_list, list):
            continue
        for sample in sample_list[:80]:
            if not isinstance(sample, dict):
                continue
            dist_km = sample.get("distance_km")
            y, j, f = sample.get("y"), sample.get("j"), sample.get("f")
            if not all(isinstance(v, (int, float)) for v in (dist_km, y, j, f)):
                continue
            dist_f = float(dist_km)
            if dist_f < 400 or dist_f > effective_max_dist:
                continue
            rw = sample.get("destination_runway_ft") or sample.get("runway_ft")
            if min_runway > 0 and isinstance(rw, (int, float)) and int(rw) < min_runway:
                continue
            eff_dist = dist_f * (1.03 if dist_f > max_range else 1.0)
            fares = mode_fares(mode, eff_dist, optimal=optimal_pricing)
            econ = estimate_route(
                _RouteSample(eff_dist, int(y), int(j), int(f)),
                seats=capacity,
                model=model_dict,
                mode=mode,
                load_factor=load_factor,
                fuel_price=fuel_price,
                co2_price=co2_price,
                premium=True,
                prices=fares,
                co2_kg_per_pax_km=CO2_PER_PAX_KM,
            )
            if econ is None or econ.profit_per_day <= 0:
                continue
            peer_id = str(sample.get("destination_id") or "")
            st = hub_stats.get(hid)
            if st is None:
                st = {
                    "runway_ft": None,
                    "profits": [],
                    "best_profit": 0.0,
                    "best_peer_id": peer_id,
                    "best_distance_km": int(round(eff_dist)),
                    "best_needs_stopover": dist_f > max_range,
                    "strong_routes": 0,
                }
                hub_stats[hid] = st
            p_day = float(econ.profit_per_day)
            st["profits"].append(p_day)
            if p_day >= 3_000_000.0:
                st["strong_routes"] += 1
            if p_day > st["best_profit"]:
                st["best_profit"] = p_day
                st["best_peer_id"] = peer_id
                st["best_distance_km"] = int(round(eff_dist))
                st["best_needs_stopover"] = dist_f > max_range

    ranked_hubs: list[dict[str, Any]] = []
    for hid, st in hub_stats.items():
        cand = cand_map.get(hid) or {}
        code = (game_code(hid, cand.get("code")) or hid).upper()
        name = str(cand.get("name") or "").strip() or code
        hub_price = cand.get("hub_price")
        hub_price_val = int(round(float(hub_price))) if isinstance(hub_price, (int, float)) and hub_price >= 0 else None
        hub_points = cand.get("hub_points") if isinstance(cand.get("hub_points"), int) else None
        top5 = sorted(st["profits"], reverse=True)[:5]
        avg_top5 = round(sum(top5) / len(top5), 2) if top5 else 0.0
        best_profit = round(st["best_profit"], 2)
        peer_code = (game_code(st["best_peer_id"]) or st["best_peer_id"]).upper()
        total_capex = (hub_price_val + aircraft_price) if hub_price_val is not None else None
        payback_days = round(total_capex / best_profit, 1) if (total_capex and best_profit > 0) else None
        # Composite score rewards strong top-5 profit + route depth + lower hub price when known
        score = avg_top5 * 0.65 + best_profit * 0.35 + min(st["strong_routes"], 20) * 80_000.0
        if hub_price_val is not None:
            score -= hub_price_val * 0.008
        ranked_hubs.append({
            "hub_id": hid,
            "code": code,
            "name": name,
            "runway_ft": st["runway_ft"],
            "hub_price_usd": hub_price_val,
            "hub_points": hub_points,
            "best_route": f"{code} ↔ {peer_code}" if peer_code else code,
            "best_distance_km": st["best_distance_km"],
            "best_needs_stopover": bool(st["best_needs_stopover"]),
            "best_profit_per_day": best_profit,
            "avg_top5_profit_per_day": avg_top5,
            "strong_routes_count": st["strong_routes"],
            "sampled_routes_count": len(st["profits"]),
            "estimated_total_capex_usd": total_capex,
            "estimated_payback_days": payback_days,
            "score": round(score, 2),
        })

    ranked_hubs.sort(key=lambda r: (r["score"], r["best_profit_per_day"]), reverse=True)
    max_items = max(1, min(100, int(limit)))
    return {
        "status": "ok" if ranked_hubs else "sem_dados",
        "generated_at": time.time(),
        "model_name": model.get("name"),
        "allow_stopover": bool(allow_stopover),
        "optimal_pricing": bool(optimal_pricing),
        "owned_hubs_excluded": len(owned),
        "sqlite_rows_analyzed": sqlite_rows,
        "candidates_scored": len(ranked_hubs),
        "with_observed_price": sum(1 for r in ranked_hubs if r["hub_price_usd"] is not None),
        "hubs": ranked_hubs[:max_items],
    }
