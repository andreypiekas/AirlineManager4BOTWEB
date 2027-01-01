"""Autonomous Aircraft Purchase Coordinator (Gate G4).

Runs on the single Selenium-owning worker thread inside ``Bot._cycle()`` ONLY
when the operator explicitly enables:
  - ``[investment] planning_enabled = on``
  - ``[investment] mode = autonomous``
  - ``[investment] auto_buy_aircraft = on``
  - ``[options] autobuy_aircraft = off`` (never coexists with legacy autobuyer)

Every purchase passes the complete 8-stage safety pipeline before delegating
the real checkout to the proven idempotent ``AssistedAircraftOrder`` engine:
  1. Policy & mutual-exclusion gate (fails closed on invalid/disabled policy).
  2. Journal & 24h limits gate (blocks if ANY previous order is unresolved or
     if 24h acquisition count / daily spend cap would be exceeded).
  3. Live hangar (>= 1 free slot) & conservative free cash pre-check.
  4. Exact model & engine resolution against ``market.json`` and
     ``EngineCatalogRegistry`` (fails closed on missing/ambiguous match).
  5. Stage-1 SQLite route screening across owned hubs (excluding occupied
     routes and event-boosted demand).
  6. Stage-2 live game revalidation (top 3 candidates via ``observe_routes``):
     requires ``observed_aircraft_on_route == 0``, ``demand_event_warning is False``,
     live daily demand, and live profit >= ``min_daily_profit``.
  7. Live delivery hub crosswalk (``read_order_hub_options``) + exact read-only
     checkout quote (``probe_aircraft_order``) enforcing ``max_single_investment``,
     ``max_cycle_spend``, remaining ``max_daily_spend``, conservative free cash
     (preserving ``cash_reserve`` + unsettled ``MaintenanceLedger`` entries),
     and optional ``max_payback_days``.
  8. Idempotent submission via ``execute_assisted_g3_on_worker(..., allow_autonomous=True)``
     with atomic ``claim_submission``, debit verification, post-delivery routing
     registration and PT-BR Telegram alert.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import paths
from aircraft_order_preview import AircraftPreviewRequest, probe_aircraft_order
from airport_catalog import by_id as airport_by_id, game_code
from assisted_aircraft_order import (
    AssistedOrderRequest,
    _live_hangar_free,
    aircraft_approval_key,
    execute_assisted_g3_on_worker,
)
from economy import load_market
from engine_catalog import EngineCatalogRegistry
from flight_history_calibration import FlightHistoryCalibrator
from gamemode import EASY
from hub_registry import HubRegistry
from investment_journal import InvestmentJournal, is_verified_in_delivery
from investment_policy import InvestmentPolicy
from maintenance_ledger import MaintenanceLedger
from notify import esc
from owned_delivery_coverage import read_order_hub_options
from post_delivery_routing import PostDeliveryRoutingStore
from route_observation import RouteObservationRequest, observe_routes
from route_optimizer import CO2_PER_PAX_KM, estimate_route
from route_registry import RouteRegistry
from two_stage_screening import screen_native_demand

log = logging.getLogger("am4bot.aviones")

STATUS_FILENAME = "autonomous_purchase_status.json"
MIN_ATTEMPT_INTERVAL_SECONDS = 300.0
TOP_REVALIDATE_CANDIDATES = 3


@dataclass(frozen=True)
class _LiveRouteCandidate:
    distance: float
    y: int
    j: int
    f: int


def _status_path(path: Path | None = None) -> Path:
    return Path(path) if path is not None else paths.current().data / STATUS_FILENAME


def load_autonomous_status(path: Path | None = None) -> dict[str, Any]:
    """Read the latest persisted Gate G4 evaluation record for the active profile."""
    target = _status_path(path)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except (OSError, ValueError):
        pass
    return {"state": "idle", "reason": "aguardando_ativacao", "evaluated_at": None}


def _save_autonomous_status(record: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    payload = {
        "schema_version": 1,
        "profile_id": paths.current().label,
        "evaluated_at": time.time(),
        **record,
    }
    try:
        paths.write_atomic(
            _status_path(path),
            json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2),
            private=True,
        )
    except OSError:
        pass
    return payload


def is_autonomous_g4_enabled(config: Any) -> bool:
    """Return True only when all explicit operator flags for Gate G4 are enabled and valid."""
    policy = InvestmentPolicy.from_config(config)
    return bool(
        policy.enabled
        and policy.valid
        and policy.mode == "autonomous"
        and policy.auto_buy_aircraft
        and not policy.legacy_autobuy_aircraft
    )


def resolve_target_model(config: Any, market: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """Resolve the configured target model (goal_model / aircraft_model) from market.json."""
    wanted = (
        str(config.get("settings", "goal_model", "") or "").strip()
        or str(config.get("settings", "aircraft_model", "") or "").strip()
    )
    if not wanted or wanted.casefold() in ("auto", "automatic", "automático", "automatico"):
        return None
    wanted_cf = wanted.casefold()
    matches = [
        dict(row) for row in market
        if isinstance(row, Mapping)
        and str(row.get("name") or "").strip().casefold() == wanted_cf
        and str(row.get("id") or "").isdecimal()
    ]
    return matches[0] if len(matches) == 1 else None


def resolve_target_engine(
    config: Any,
    model_id: str,
    catalog_snapshot: Mapping[str, Any] | None = None,
) -> tuple[str | None, str]:
    """Resolve ``[settings] engine_preference`` to a unique native engine_id from EngineCatalogRegistry."""
    pref = str(config.get("settings", "engine_preference", "default") or "default").strip()
    snap = catalog_snapshot if catalog_snapshot is not None else EngineCatalogRegistry().snapshot()
    entry = (snap.get("models") or {}).get(str(model_id))
    if not isinstance(entry, Mapping):
        return None, "catalogo_de_motores_indisponivel"
    variants = [
        v for v in (entry.get("variants") or ())
        if isinstance(v, Mapping) and str(v.get("engine_id") or "").isdecimal() and v.get("available") is not False
    ]
    if not variants:
        return None, "sem_variantes_de_motor_no_catalogo"

    low = pref.casefold()
    if low.startswith("name:"):
        needle = pref[5:].strip().casefold()
        if not needle:
            return None, "preferencia_de_motor_invalida"
        hits = [
            v for v in variants
            if needle in str(v.get("label") or "").casefold()
            or needle in str(v.get("name") or "").casefold()
        ]
        if len(hits) == 1:
            return str(hits[0]["engine_id"]), str(hits[0].get("label") or hits[0].get("name") or pref)
        return None, "motor_configurado_nao_identificado_ou_ambiguo"

    if low == "fastest":
        ranked = [
            v for v in variants
            if isinstance(v.get("speed") or v.get("speed_kmh"), (int, float))
            and float(v.get("speed") or v.get("speed_kmh")) > 0
        ]
        if not ranked:
            return None, "velocidade_de_motores_indisponivel"
        best = max(
            ranked,
            key=lambda v: (
                float(v.get("speed") or v.get("speed_kmh")),
                -float(v.get("fuel") or v.get("fuel_lbs_per_km") or 1e9),
            ),
        )
        return str(best["engine_id"]), str(best.get("label") or best.get("name") or "fastest")

    if low == "economical":
        ranked = [
            v for v in variants
            if isinstance(v.get("fuel") or v.get("fuel_lbs_per_km"), (int, float))
            and float(v.get("fuel") or v.get("fuel_lbs_per_km")) > 0
        ]
        if not ranked:
            return None, "consumo_de_motores_indisponivel"
        best = min(
            ranked,
            key=lambda v: (
                float(v.get("fuel") or v.get("fuel_lbs_per_km")),
                -float(v.get("speed") or v.get("speed_kmh") or 0),
            ),
        )
        return str(best["engine_id"]), str(best.get("label") or best.get("name") or "economical")

    # default: pick the variant marked default, or the first catalog variant if unique
    defaults = [v for v in variants if v.get("default") is True]
    chosen = defaults[0] if len(defaults) == 1 else variants[0]
    return str(chosen["engine_id"]), str(chosen.get("label") or chosen.get("name") or "default")


def _norm_hub_text(value: str) -> str:
    stripped = unicodedata.normalize("NFKD", str(value or ""))
    ascii_only = "".join(ch for ch in stripped if not unicodedata.combining(ch))
    return " ".join(ascii_only.casefold().replace(".", " ").replace(",", " ").split())


def _hub_registry_name(origin_id: str) -> str:
    try:
        snap = HubRegistry().snapshot()
        for h in snap.get("hubs") or ():
            if isinstance(h, Mapping) and str(h.get("id") or "") == str(origin_id):
                return str(h.get("name") or "").strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def match_delivery_hub_id(
    origin_id: str,
    hub_options: Sequence[Mapping[str, Any]],
    *,
    hub_name: str | None = None,
) -> str | None:
    """Map an airport ID (e.g. '2499' / DXB) to a unique native #hubSelection delivery_hub_id."""
    airport = airport_by_id(str(origin_id))
    code = (game_code(str(origin_id)) or (getattr(airport, "iata", "") if airport else "") or "").strip().upper()
    icao = (getattr(airport, "icao", "") if airport else "").strip().upper()
    raw_name = (
        str(hub_name).strip()
        if hub_name
        else (_hub_registry_name(str(origin_id))
              or (getattr(airport, "name", "") if airport else "")
              or (getattr(airport, "city", "") if airport else ""))
    )
    full_norm = _norm_hub_text(raw_name)
    city_part = _norm_hub_text(raw_name.split(",", 1)[0]) if raw_name else ""

    exact_hits: list[str] = []
    text_hits: list[str] = []
    for opt in hub_options or ():
        if not isinstance(opt, Mapping) or opt.get("disabled") is True:
            continue
        did = str(opt.get("delivery_hub_id") or opt.get("id") or "").strip()
        if not did.isdecimal():
            continue
        label = str(opt.get("label") or opt.get("text") or "").strip()
        if not label:
            continue
        label_up = label.upper()
        label_norm = _norm_hub_text(label)
        label_parts = {_norm_hub_text(part) for part in label.split(",") if part.strip()}
        tokens = {tok.strip("(),[]- ") for tok in label_up.replace("/", " ").split()}
        if ((code and code in tokens)
                or (icao and icao in tokens)
                or (full_norm and label_norm == full_norm)
                or (city_part and len(city_part) >= 3 and (label_norm == city_part or city_part in label_parts))):
            exact_hits.append(did)
            continue
        if ((city_part and len(city_part) >= 3 and city_part in label_norm)
                or (full_norm and len(full_norm) >= 4 and full_norm in label_norm)
                or (city_part and len(label_norm) >= 4 and label_norm in city_part)):
            text_hits.append(did)

    unique_exact = sorted(set(exact_hits))
    if len(unique_exact) == 1:
        return unique_exact[0]
    unique_text = sorted(set(text_hits))
    if not unique_exact and len(unique_text) == 1:
        return unique_text[0]
    return None


def _open_maintenance_commitments() -> int:
    try:
        return sum(
            int(item["cost_usd"])
            for item in MaintenanceLedger().entries()
            if not item.get("settled") and isinstance(item.get("cost_usd"), (int, float))
        )
    except Exception:  # noqa: BLE001
        return 0


def _occupied_pairs_from_registry() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    id_pairs: list[tuple[str, str]] = []
    code_pairs: list[tuple[str, str]] = []
    try:
        snap = RouteRegistry().snapshot()
        for rel in snap.get("relations") or ():
            if not isinstance(rel, Mapping):
                continue
            o = rel.get("origin") or {}
            d = rel.get("destination") or {}
            oid, did = str(o.get("id") or "").strip(), str(d.get("id") or "").strip()
            oc, dc = str(o.get("code") or "").strip(), str(d.get("code") or "").strip()
            if oid and did:
                id_pairs.append((oid, did))
            if oc and dc:
                code_pairs.append((oc, dc))
    except Exception:  # noqa: BLE001
        pass
    return id_pairs, code_pairs


def _owned_hub_ids() -> list[str]:
    try:
        snap = HubRegistry().snapshot()
        return sorted({
            str(h["id"]) for h in (snap.get("hubs") or ())
            if isinstance(h, Mapping) and str(h.get("id") or "").isdecimal()
        })
    except Exception:  # noqa: BLE001
        return []


def _journal_used_pairs(profile_id: str, model_id: str, engine_id: str) -> list[tuple[str, str]]:
    """Exclude (origin_id, destination_id) tuples whose intent_key is already taken in InvestmentJournal."""
    pairs: list[tuple[str, str]] = []
    db_path = paths.current().data / "investment_journal.sqlite3"
    if not db_path.exists():
        return pairs
    try:
        with sqlite3.connect(db_path) as conn:
            rows = conn.execute(
                "SELECT plan_json FROM intents WHERE profile_id=? AND state IN "
                "('PROPOSED','APPROVED','PRECHECKED','SUBMITTED','UNKNOWN','CONFIRMED')",
                (profile_id,),
            ).fetchall()
        for (raw,) in rows:
            plan = json.loads(raw)
            if plan.get("kind") != "aircraft":
                continue
            if (str(plan.get("model_id") or "") == str(model_id)
                    and str(plan.get("engine_id") or "") == str(engine_id)):
                orig = str(plan.get("origin_id") or plan.get("hub_id") or "").strip()
                dest = str(plan.get("destination_id") or "").strip()
                if orig and dest:
                    pairs.append((orig, dest))
    except Exception:  # noqa: BLE001
        pass
    return pairs


def evaluate_and_execute_autonomous_aircraft(
    bot,
    *,
    now: float | None = None,
    min_interval_seconds: float = MIN_ATTEMPT_INTERVAL_SECONDS,
    status_path: Path | None = None,
) -> dict[str, Any]:
    """Run one safe Gate G4 autonomous aircraft evaluation & (if eligible) single purchase."""
    ts = time.time() if now is None else float(now)
    cfg = bot.config
    policy = InvestmentPolicy.from_config(cfg)

    # 1. Explicit opt-in & mutual exclusion gate
    if getattr(bot, "_observation_only", False) or getattr(bot, "stopping", False):
        return {"state": "skipped", "reason": "worker_indisponivel"}
    if not policy.enabled or not policy.valid or policy.mode != "autonomous" or not policy.auto_buy_aircraft:
        return {"state": "idle", "reason": "compra_autonoma_desligada"}
    if policy.legacy_autobuy_aircraft:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "compra_legada_ativa_conflito"},
            path=status_path,
        )

    # Cooldown check (at most 1 full checkout evaluation every min_interval_seconds)
    prev = load_autonomous_status(status_path)
    prev_at = prev.get("evaluated_at")
    if (min_interval_seconds > 0 and isinstance(prev_at, (int, float))
            and ts - float(prev_at) < min_interval_seconds
            and prev.get("state") in ("submitted", "confirmed", "unknown", "dry_run")):
        return {"state": "skipped", "reason": "intervalo_minimo_entre_tentativas"}

    # 2. Policy caps & journal idempotency / 24h limits
    if (policy.max_single_investment <= 0 or policy.max_daily_spend <= 0
            or policy.max_cycle_spend <= 0 or policy.max_acquisitions_per_day <= 0):
        return _save_autonomous_status(
            {"state": "blocked", "reason": "limites_da_politica_nao_configurados"},
            path=status_path,
        )

    profile_id = paths.current().label
    existing_journal = InvestmentJournal.read_existing(since=ts - 86400)
    unverified_intents = [
        row for row in (existing_journal.get("intents") or ())
        if not is_verified_in_delivery(row)
    ]
    if unverified_intents:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "intencao_anterior_pendente"},
            path=status_path,
        )
    period = existing_journal.get("period_usage") or {}
    acquired_24h = int(period.get("acquisition_count") or 0)
    spent_24h = int(period.get("estimated_exposure") or 0)
    if acquired_24h >= policy.max_acquisitions_per_day:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "limite_diario_de_aquisicoes_atingido",
             "acquired_24h": acquired_24h, "max_24h": policy.max_acquisitions_per_day},
            path=status_path,
        )
    remaining_daily = policy.max_daily_spend - spent_24h
    if remaining_daily <= 0:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "limite_diario_de_gasto_atingido",
             "spent_24h": spent_24h, "max_daily_spend": policy.max_daily_spend},
            path=status_path,
        )
    effective_cap = min(policy.max_single_investment, policy.max_cycle_spend, remaining_daily)

    # 3. Live hangar & conservative free cash gate
    hangar_free = _live_hangar_free(bot)
    if type(hangar_free) is not int or hangar_free < 1:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "hangar_sem_vaga_confirmada", "hangar_free": hangar_free},
            path=status_path,
        )
    cash = bot.read_money()
    if type(cash) is not int or cash <= 0:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "saldo_indisponivel"},
            path=status_path,
        )
    reserve = max(0, int(cfg.get_int("settings", "cash_reserve", 100000)))
    commitments = _open_maintenance_commitments()
    free_cash = cash - reserve - commitments

    # 4. Model & engine resolution
    market = load_market()
    model = resolve_target_model(cfg, market)
    if not model:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "modelo_alvo_nao_identificado"},
            path=status_path,
        )
    model_id = str(model["id"])
    model_name = str(model.get("name") or f"Modelo #{model_id}")
    base_price = int(model.get("price") or 0)
    if base_price <= 0:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "preco_base_modelo_indisponivel", "model": model_name},
            path=status_path,
        )
    if base_price > effective_cap:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "preco_base_acima_do_teto",
             "model": model_name, "base_price": base_price, "effective_cap": effective_cap},
            path=status_path,
        )
    if free_cash < base_price:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "caixa_livre_insuficiente",
             "model": model_name, "free_cash": free_cash, "base_price": base_price},
            path=status_path,
        )

    engine_id, engine_label = resolve_target_engine(cfg, model_id)
    if not engine_id:
        return _save_autonomous_status(
            {"state": "blocked", "reason": engine_label, "model": model_name},
            path=status_path,
        )

    # 5. Stage-1 SQLite screening (excluding occupied routes and boosted events)
    owned_hubs = _owned_hub_ids()
    if not owned_hubs:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "sem_hubs_proprios_no_cadastro", "model": model_name},
            path=status_path,
        )
    occ_ids, occ_codes = _occupied_pairs_from_registry()
    # Reserve routes of any in-delivery aircraft or already-used journal intent_keys so G4 never
    # duplicates a route in delivery or collides with a permanently occupied CONFIRMED intent_key.
    occ_ids.extend(_journal_used_pairs(profile_id, model_id, engine_id))
    for row in existing_journal.get("intents") or ():
        orig = str(row.get("origin_id") or row.get("hub_id") or "").strip()
        dest = str(row.get("destination_id") or "").strip()
        if orig and dest:
            occ_ids.append((orig, dest))
    for plan_row in PostDeliveryRoutingStore().awaiting():
        orig = str(plan_row.get("hub_id") or "").strip()
        dest = str(plan_row.get("destination_id") or "").strip()
        if orig and dest:
            occ_ids.append((orig, dest))
    fuel_price = float(bot.fuel_cost_basis())
    co2_price = float(bot.co2_cost_basis())
    load_factor = float(bot.load_factor())
    mode = getattr(bot, "mode", EASY) or EASY
    optimal_pricing = bool(cfg.get_bool("options", "optimal_ticket_pricing", False))
    allow_stopover = bool(cfg.get_bool("options", "route_stopover", False))
    co2_coeff = FlightHistoryCalibrator().calibrated_co2_coeff(model_name, base=CO2_PER_PAX_KM)

    screening = screen_native_demand(
        model=model,
        mode=mode,
        fuel_price=fuel_price,
        co2_price=co2_price,
        load_factor=load_factor,
        owned_hub_ids=owned_hubs,
        occupied_id_pairs=occ_ids,
        occupied_code_pairs=occ_codes,
        top_k=10,
        premium=True,
        optimal_pricing=optimal_pricing,
        allow_stopover=allow_stopover,
        exclude_event_boosted=True,
        co2_kg_per_pax_km=co2_coeff,
    )
    candidates = [
        row for row in (screening.get("top_k") or ())
        if float(row.get("profit_per_day") or 0) >= float(policy.min_daily_profit)
    ][:TOP_REVALIDATE_CANDIDATES]
    if not candidates:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "sem_rotas_candidatas_elegiveis", "model": model_name},
            path=status_path,
        )

    # 6. Stage-2 live game revalidation of top 3 candidates
    cand_by_pair = {
        (str(c["origin_id"]), str(c["destination_id"])): c
        for c in candidates
    }
    req_routes = RouteObservationRequest.from_payload({
        "routes": [
            {
                "origin_id": str(c["origin_id"]),
                "destination_id": str(c["destination_id"]),
                "distance_km": max(1, int(round(float(c["distance_km"])))),
            }
            for c in candidates
        ]
    })
    obs = observe_routes(bot, req_routes, budget_seconds=45)
    observed_rows = [r for r in (obs.get("routes") or ()) if r.get("status") == "observed"]
    all_observed_event_boosted = (
        len(observed_rows) >= 2
        and all(
            (r.get("detail") or {}).get("event_demand_boosted") is True
            or (r.get("detail") or {}).get("demand_event_warning") is True
            for r in observed_rows
        )
    )
    clean_winner = None
    event_baseline_winner = None
    for row in observed_rows:
        detail = row.get("detail") or {}
        if detail.get("observed_aircraft_on_route") != 0:
            continue
        dem = detail.get("observed_daily_demand") or detail.get("daily_demand") or {}
        if not all(isinstance(dem.get(k), int) and dem[k] >= 0 for k in ("y", "j", "f")):
            continue
        cand = cand_by_pair.get((str(row["origin_id"]), str(row["destination_id"]))) or {}
        is_event = bool(
            detail.get("event_demand_boosted") is True
            or detail.get("demand_event_warning") is True
        )
        eval_dem = dem
        if is_event:
            base_dem = cand.get("daily_demand") if isinstance(cand.get("daily_demand"), Mapping) else None
            base_obs_at = cand.get("observed_at")
            has_old_clean_baseline = (
                isinstance(base_obs_at, (int, float))
                and ts - float(base_obs_at) >= 3600.0
            )
            if (not base_dem
                    or cand.get("event_demand_boosted") is True
                    or not all(isinstance(base_dem.get(k), int) and base_dem[k] >= 0 for k in ("y", "j", "f"))
                    or sum(int(base_dem[k]) for k in ("y", "j", "f")) <= 0
                    or not (all_observed_event_boosted or has_old_clean_baseline)):
                continue
            # Use the conservative minimum between live demand and clean pre-event SQLite baseline
            # so cabin Y/J/F sizing and profit never inflate from a temporary global AM4 event.
            eval_dem = {k: min(int(dem[k]), int(base_dem[k])) for k in ("y", "j", "f")}
        dist_km = float(detail.get("distance_km") or cand.get("direct_distance_km") or cand.get("distance_km") or 0)
        dest_rw = int(detail.get("destination_runway_ft") or detail.get("runway_ft") or 0)
        orig_rw = int(detail.get("origin_runway_ft") or dest_rw)
        model_rw = int(model.get("runway") or 0)
        model_range = float(model.get("range") or 0)
        upper_range = min(25000.0, model_range * 2.0) if allow_stopover else model_range
        if dist_km <= 0 or dist_km > upper_range:
            continue
        if dest_rw < model_rw or orig_rw < model_rw:
            continue
        stopover_id = None
        stopover_code = None
        eval_dist = dist_km
        if dist_km > model_range:
            if not allow_stopover:
                continue
            from route_stopover import find_stopover

            stop_obj = find_stopover(
                bot,
                {"id": str(row["origin_id"]), "runway": str(orig_rw)},
                str(row["destination_id"]),
                int(model_range),
                int(upper_range),
                model_rw,
            )
            if stop_obj is None:
                continue
            stopover_id = str(stop_obj.id)
            stopover_code = game_code(stopover_id) or str(stop_obj.name)
            eval_dist = float(getattr(stop_obj, "total_km", 0) or (dist_km * 1.03))
        est = estimate_route(
            _LiveRouteCandidate(distance=eval_dist, y=eval_dem["y"], j=eval_dem["j"], f=eval_dem["f"]),
            seats=int(model.get("capacity") or 0),
            model=model,
            mode=mode,
            load_factor=load_factor,
            fuel_price=fuel_price,
            co2_price=co2_price,
            premium=True,
            optimal_pricing=optimal_pricing,
            co2_kg_per_pax_km=co2_coeff,
        )
        if not est or est.profit_per_day <= 0 or est.profit_per_day < float(policy.min_daily_profit):
            continue
        cabin = {"y": int(est.layout[0]), "j": int(est.layout[1]), "f": int(est.layout[2])}
        entry = {
            "origin_id": str(row["origin_id"]),
            "destination_id": str(row["destination_id"]),
            "origin_code": game_code(str(row["origin_id"])) or str(row["origin_id"]),
            "destination_code": game_code(str(row["destination_id"])) or str(row["destination_id"]),
            "distance_km": int(round(eval_dist)),
            "stopover_id": stopover_id,
            "stopover_code": stopover_code,
            "cabin_yjf": cabin,
            "profit_per_day": float(est.profit_per_day),
            "used_pre_event_baseline": is_event,
            "eval_demand": dict(eval_dem),
            "live_demand": dict(dem),
        }
        if not is_event:
            if clean_winner is None or entry["profit_per_day"] > clean_winner["profit_per_day"]:
                clean_winner = entry
        elif event_baseline_winner is None or entry["profit_per_day"] > event_baseline_winner["profit_per_day"]:
            event_baseline_winner = entry

    live_winner = clean_winner or event_baseline_winner
    if not live_winner:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "nenhuma_rota_passou_revalidacao_ao_vivo", "model": model_name},
            path=status_path,
        )
    if live_winner.get("used_pre_event_baseline"):
        ev_d = live_winner["eval_demand"]
        lv_d = live_winner["live_demand"]
        log.info(
            "[G4 AUTÔNOMO] Evento global de demanda ativo no jogo; usando demanda base limpa pré-evento "
            "para %s → %s (%dY/%dJ/%dF vs. %dY/%dJ/%dF no evento).",
            live_winner["origin_code"], live_winner["destination_code"],
            ev_d["y"], ev_d["j"], ev_d["f"], lv_d["y"], lv_d["j"], lv_d["f"],
        )

    # 7. Live delivery hub mapping + exact read-only checkout quote
    hub_opts_res = read_order_hub_options(bot, model_id=model_id)
    delivery_hub_id = match_delivery_hub_id(live_winner["origin_id"], hub_opts_res.get("options") or ())
    if not delivery_hub_id:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "hub_de_entrega_nao_mapeado",
             "model": model_name, "route": f"{live_winner['origin_code']}->{live_winner['destination_code']}"},
            path=status_path,
        )

    preview_req = AircraftPreviewRequest.from_payload({
        "model_id": model_id,
        "delivery_hub_id": delivery_hub_id,
        "engine_id": engine_id,
        "configuration_yjf": live_winner["cabin_yjf"],
        "expected_checkout_cost": base_price,
    })
    quote = probe_aircraft_order(bot, preview_req)
    # Custom Y/J/F cabins add seat modification fees over base_price: re-verify with exact displayed_cost_usd.
    if (isinstance(quote, Mapping) and quote.get("status") == "mismatch"
            and type(quote.get("displayed_cost_usd")) is int and quote["displayed_cost_usd"] > 0):
        preview_req = AircraftPreviewRequest.from_payload({
            "model_id": model_id,
            "delivery_hub_id": delivery_hub_id,
            "engine_id": engine_id,
            "configuration_yjf": live_winner["cabin_yjf"],
            "expected_checkout_cost": int(quote["displayed_cost_usd"]),
        })
        quote = probe_aircraft_order(bot, preview_req)
    checkout_cost = quote.get("displayed_cost_usd") if isinstance(quote, Mapping) else None
    company_id = (
        (quote.get("company_id") if isinstance(quote, Mapping) else None)
        or hub_opts_res.get("company_id")
        or getattr(bot, "_observation_company_id", None)
    )
    if not company_id and hasattr(bot, "_verify_observation_company"):
        try:
            bot._require_observation_session()
            bot._verify_observation_company()
            company_id = getattr(bot, "_observation_company_id", None)
        except Exception:  # noqa: BLE001 - fail closed below if company_id still missing
            pass
    if (not isinstance(quote, Mapping) or quote.get("order_control_available") is not True
            or type(checkout_cost) is not int or checkout_cost <= 0 or not company_id):
        return _save_autonomous_status(
            {"state": "blocked", "reason": "cotacao_real_do_checkout_indisponivel",
             "model": model_name, "route": f"{live_winner['origin_code']}->{live_winner['destination_code']}"},
            path=status_path,
        )

    if checkout_cost > effective_cap:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "custo_checkout_acima_do_teto",
             "model": model_name, "checkout_cost": checkout_cost, "effective_cap": effective_cap},
            path=status_path,
        )
    if checkout_cost > free_cash:
        return _save_autonomous_status(
            {"state": "blocked", "reason": "caixa_livre_insuficiente_no_checkout",
             "model": model_name, "checkout_cost": checkout_cost, "free_cash": free_cash},
            path=status_path,
        )
    if policy.max_payback_days > 0:
        payback_days = checkout_cost / max(1.0, live_winner["profit_per_day"])
        if payback_days > float(policy.max_payback_days):
            return _save_autonomous_status(
                {"state": "blocked", "reason": "payback_acima_do_limite",
                 "model": model_name, "payback_days": round(payback_days, 1),
                 "max_payback_days": policy.max_payback_days},
                path=status_path,
            )

    route_label = f"{live_winner['origin_code']} → {live_winner['destination_code']}"
    cab = live_winner["cabin_yjf"]
    cabin_label = f"{cab['y']}Y/{cab['j']}J/{cab['f']}F"

    # 8. Dry-run simulation OR real idempotent execution
    if getattr(bot, "dry_run", False):
        log.info(
            "[SIMULAÇÃO G4] Compraria 1x %s (%s) em %s (%s, %s) por US$ %s (lucro est. US$ %s/dia).",
            model_name, engine_label, live_winner["origin_code"], route_label, cabin_label,
            f"{checkout_cost:,}".replace(",", "."),
            f"{int(live_winner['profit_per_day']):,}".replace(",", "."),
        )
        notify_fn = getattr(bot, "notify", None)
        if callable(notify_fn):
            notify_fn(
                f"🧪 <b>SIMULAÇÃO G4</b>: compraria 1x <b>{esc(model_name)}</b> ({esc(engine_label)}) · "
                f"Rota <b>{esc(route_label)}</b> · Cabine {esc(cabin_label)} · "
                f"Custo <b>US$ {checkout_cost:,}</b>.".replace(",", "."),
                silent=True,
                category="simulation",
            )
        return _save_autonomous_status(
            {
                "state": "dry_run",
                "reason": "simulacao_aprovada_sem_gasto",
                "model": model_name,
                "engine_id": engine_id,
                "engine_label": engine_label,
                "route": route_label,
                "cabin_yjf": cab,
                "checkout_cost": checkout_cost,
                "profit_per_day": round(live_winner["profit_per_day"], 2),
            },
            path=status_path,
        )

    digest = hashlib.sha256(
        f"g4:{profile_id}:{company_id}:{model_id}:{live_winner['origin_id']}:{live_winner['destination_id']}:{int(ts)}"
        .encode("utf-8")
    ).hexdigest()
    plan = {
        "kind": "aircraft",
        "profile_id": profile_id,
        "plan_id": f"auto_g4_{model_id}_{live_winner['origin_id']}_{live_winner['destination_id']}_{int(ts)}",
        "snapshot_id": f"sha256:{digest}",
        "model_id": model_id,
        "engine_id": engine_id,
        "hub_id": live_winner["origin_id"],
        "origin_id": live_winner["origin_id"],
        "destination_id": live_winner["destination_id"],
        "configuration_yjf": cab,
        "checkout_cost": checkout_cost,
        "estimated_cost": checkout_cost,
        "capital_costs": {
            "aircraft_cost": checkout_cost,
            "engine_delta_cost": 0,
            "hub_cost": 0,
            "route_fee": 0,
            "hangar_cost": 0,
            "other_fees": 0,
            "total_investment": checkout_cost,
        },
    }
    approval_key = aircraft_approval_key(
        plan,
        profile_id=profile_id,
        company_id=str(company_id),
        delivery_hub_id=str(delivery_hub_id),
        reserve=reserve,
    )
    order_req = AssistedOrderRequest.from_payload({
        "plan": plan,
        "company_id": str(company_id),
        "delivery_hub_id": str(delivery_hub_id),
        "approval_key": approval_key,
        "reserve": reserve,
    })

    log.info(
        "[G4 AUTÔNOMO] Executando compra de 1x %s (%s) · Hub %s · Rota %s · Cabine %s · US$ %s.",
        model_name, engine_label, live_winner["origin_code"], route_label, cabin_label,
        f"{checkout_cost:,}".replace(",", "."),
    )
    result = execute_assisted_g3_on_worker(bot, order_req, allow_autonomous=True)
    if live_winner.get("stopover_id") and result.get("intent_key"):
        try:
            PostDeliveryRoutingStore().register_plan(
                intent_key=str(result["intent_key"]),
                hub_id=live_winner["origin_id"],
                destination_id=live_winner["destination_id"],
                stopover_id=str(live_winner["stopover_id"]),
                model_id=model_id,
                engine_id=engine_id,
                configuration_yjf=cab,
                aircraft_id=result.get("observed_aircraft_id"),
                optimal_pricing=optimal_pricing,
            )
        except Exception:  # noqa: BLE001 - stopover handoff metadata must never break order result
            pass
    return _save_autonomous_status(
        {
            "state": str(result.get("state") or "unknown").lower(),
            "reason": ",".join(result.get("reasons") or ()) or "executado_g4",
            "model": model_name,
            "engine_id": engine_id,
            "engine_label": engine_label,
            "route": route_label,
            "stopover_code": live_winner.get("stopover_code"),
            "cabin_yjf": cab,
            "checkout_cost": checkout_cost,
            "intent_key": result.get("intent_key"),
            "observed_aircraft_id": result.get("observed_aircraft_id"),
            "isolated_checkout_debit": result.get("isolated_checkout_debit"),
            "post_delivery_registered": result.get("post_delivery_registered"),
            "telegram_notified": result.get("telegram_notified"),
        },
        path=status_path,
    )
