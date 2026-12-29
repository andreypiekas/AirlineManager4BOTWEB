"""Temporary route rerouting during active 4x Speed Boost with automatic restoration.

When an active 4x Speed Boost drains a route's daily demand to zero (or below operating
cost) and ``skip_unprofitable_departures`` holds the aircraft on the ground, this module
can temporarily reroute landed aircraft (at their owned hub) to a high-demand alternative
route — **only** when projected profit during the remaining boost window clearly covers
both outgoing and return route-creation fees plus a configurable net profit margin.

Once the 4x Speed Boost ends (or when the operator requests restoration in the UI),
every temporarily swapped aircraft is automatically restored back to its exact original
route as soon as it lands at its origin hub.

STRICTLY OPT-IN: disabled by default (``enabled=False``). Even if disabled later, any
aircraft already on an active temporary route will still be restored automatically.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from selenium.common.exceptions import WebDriverException

import paths
from airport_catalog import by_code
from dispatch_profitability import load_profitability_report
from economy import find_model, load_market
from gamemode import EASY
from helpers import fmt
from hub_registry import HubRegistry
from notify import esc
from reroute import _live_route, has_pending_reroute, swap_aircraft_route
from route_optimizer import CO2_PER_PAX_KM, operating_prices_valid, rank_candidates
from route_registry import endpoint, endpoint_matches, route_key

log = logging.getLogger("am4bot.rutas")

STATE_FILENAME = "boost_temp_reroutes.json"
_LOCK = threading.RLock()
_MAX_HISTORY = 100
_BIG_SEATS = 150
_TURNAROUND_H = 0.1
_ENGINE_FUEL = 0.94

# Matches live AM4 4x speed boost banner: e.g. "4x Speed active:09:58:30" or "Velocidade 4x ativo: 02:15:00"
_BOOST_ACTIVE_RE = re.compile(
    r"(?:4x\s*(?:speed|velocidade)|(?:speed|velocidade)\s*4x)\s*(?:active|ativo|ativa)?\s*[:\-]?\s*(\d{1,3}):(\d{2}):(\d{2})",
    re.I,
)

READ_SPEED_BOOST_JS = r"""
const nodes = [
  document.getElementById('flightInfo'),
  document.getElementById('flightInfoSecContainer'),
  document.getElementById('bonus'),
  ...Array.from(document.querySelectorAll('[id*="speed" i], [id*="boost" i], [class*="speed" i], [class*="boost" i], [onclick*="bonus.php"]')),
];
const seen = new Set();
const chunks = [];
for (const n of nodes) {
  if (!n || seen.has(n)) continue;
  seen.add(n);
  const txt = String(n.innerText || n.textContent || '').trim();
  if (txt && /4x/i.test(txt)) {
    for (const line of txt.split(/\r?\n/)) {
      const clean = line.trim();
      if (/4x/i.test(clean) && clean.length <= 120) chunks.push(clean);
    }
  }
}
return chunks.join(' | ').slice(0, 600);
"""

DEFAULT_PLAN: dict[str, Any] = {
    "enabled": False,
    "trigger_mode": "always",  # "always" (restore at 00:00 UTC daily reset) | "boost_4x_only" (restore when 4x ends)
    "only_during_4x_boost": False,
    "min_boost_remaining_hours": 2.0,
    "max_swaps_per_cycle": 3,
    "max_active_temp_routes": 30,
    "max_route_fee_usd": 1_500_000,
    "min_net_profit_after_fees_usd": 200_000,
    "min_cash_reserve_usd": 50_000_000,
    "notify_telegram": True,
}


def next_utc_midnight(now: float | None = None) -> float:
    """Return the epoch timestamp of the next AM4 daily demand reset (00:00 UTC)."""
    ts = time.time() if now is None else float(now)
    return float(((int(ts) // 86400) + 1) * 86400)


def seconds_until_utc_midnight(now: float | None = None) -> int:
    ts = time.time() if now is None else float(now)
    return max(0, int(round(next_utc_midnight(ts) - ts)))


def parse_speed_boost_text(text: str, *, now: float | None = None) -> dict[str, Any]:
    """Parse AM4's 4x Speed Boost countdown text into structured state."""
    ts = time.time() if now is None else float(now)
    raw = str(text or "")
    match = _BOOST_ACTIVE_RE.search(raw)
    if not match:
        return {
            "active": False,
            "remaining_seconds": 0,
            "raw_label": "",
            "checked_at": ts,
        }
    hours, minutes, seconds = int(match.group(1)), int(match.group(2)), int(match.group(3))
    remaining = max(0, hours * 3600 + minutes * 60 + seconds)
    return {
        "active": remaining > 0,
        "remaining_seconds": remaining,
        "raw_label": match.group(0).strip(),
        "checked_at": ts,
    }


def read_speed_boost_status(bot) -> dict[str, Any]:
    """Read the live 4x Speed Boost countdown from the game's sidebar DOM."""
    js_fn = getattr(bot, "js", None)
    if not callable(js_fn):
        return parse_speed_boost_text("")
    try:
        snippet = js_fn(READ_SPEED_BOOST_JS) or ""
    except WebDriverException:
        return parse_speed_boost_text("")
    return parse_speed_boost_text(str(snippet))


def _clamp_int(value: Any, low: int, high: int, default: int) -> int:
    try:
        num = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(low, min(high, num))


def _clamp_float(value: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, round(num, 2)))


def normalize_plan(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    src = dict(raw) if isinstance(raw, Mapping) else {}
    raw_mode = str(src.get("trigger_mode") or "").strip().lower()
    if raw_mode in ("always", "boost_4x_only"):
        mode = raw_mode
    elif "only_during_4x_boost" in src:
        mode = "boost_4x_only" if bool(src.get("only_during_4x_boost")) else "always"
    else:
        mode = str(DEFAULT_PLAN["trigger_mode"])
    return {
        "enabled": bool(src.get("enabled", DEFAULT_PLAN["enabled"])),
        "trigger_mode": mode,
        "only_during_4x_boost": mode == "boost_4x_only",
        "min_boost_remaining_hours": _clamp_float(
            src.get("min_boost_remaining_hours"), 0.5, 48.0, float(DEFAULT_PLAN["min_boost_remaining_hours"])
        ),
        "max_swaps_per_cycle": _clamp_int(
            src.get("max_swaps_per_cycle"), 1, 30, int(DEFAULT_PLAN["max_swaps_per_cycle"])
        ),
        "max_active_temp_routes": _clamp_int(
            src.get("max_active_temp_routes"), 1, 300, int(DEFAULT_PLAN["max_active_temp_routes"])
        ),
        "max_route_fee_usd": _clamp_int(
            src.get("max_route_fee_usd"), 100_000, 10_000_000, int(DEFAULT_PLAN["max_route_fee_usd"])
        ),
        "min_net_profit_after_fees_usd": _clamp_int(
            src.get("min_net_profit_after_fees_usd"), 0, 50_000_000, int(DEFAULT_PLAN["min_net_profit_after_fees_usd"])
        ),
        "min_cash_reserve_usd": _clamp_int(
            src.get("min_cash_reserve_usd"), 0, 10_000_000_000, int(DEFAULT_PLAN["min_cash_reserve_usd"])
        ),
        "notify_telegram": bool(src.get("notify_telegram", DEFAULT_PLAN["notify_telegram"])),
    }


def project_temp_route_net_profit(
    *,
    distance_km: float,
    cruise_speed_kmh: float,
    seats_capacity: int,
    fuel_lbs_per_km: float,
    demand_yjf: tuple[int, int, int],
    remaining_boost_hours: float,
    estimated_route_fee_usd: int,
    fuel_price_per_1000: float,
    co2_price_per_1000: float,
    load_factor: float = 0.85,
    mode=EASY,
    speed_multiplier: float = 4.0,
    min_net_profit_after_fees_usd: int = 200_000,
) -> dict[str, Any]:
    """Estimate net profit during the remaining boost window after paying BOTH outgoing and return fees."""
    dist = max(0.0, float(distance_km))
    speed = max(1.0, float(cruise_speed_kmh))
    cap = max(0, int(seats_capacity))
    if dist < 300 or cap <= 0 or remaining_boost_hours <= 0:
        return {
            "profitable": False,
            "reason": "parametros_insuficientes",
            "estimated_legs": 0.0,
            "gross_profit_usd": 0.0,
            "round_trip_fees_usd": int(estimated_route_fee_usd) * 2,
            "net_profit_after_fees_usd": float(-int(estimated_route_fee_usd) * 2),
        }

    leg_hours = dist / (speed * mode.speed) + _TURNAROUND_H
    effective_hours = float(remaining_boost_hours) * max(1.0, float(speed_multiplier))
    legs = max(0.0, effective_hours / leg_hours)

    lf = max(0.1, min(1.0, float(load_factor)))
    dy, dj, df = (max(0, int(v)) for v in demand_yjf[:3])
    # Allocate economy-equivalent slots across F -> J -> Y within daily route demand.
    max_total_slots = cap * lf * legs
    pax_f = min(float(df), max_total_slots / 3.0)
    rem_slots = max(0.0, max_total_slots - pax_f * 3.0)
    pax_j = min(float(dj), rem_slots / 2.0)
    rem_slots = max(0.0, rem_slots - pax_j * 2.0)
    pax_y = min(float(dy), rem_slots)

    total_slots_used = pax_y + pax_j * 2.0 + pax_f * 3.0
    effective_legs = min(legs, (total_slots_used / (cap * lf)) if (cap * lf) > 0 else 0.0)
    if effective_legs <= 0:
        return {
            "profitable": False,
            "reason": "demanda_temporaria_insuficiente",
            "estimated_legs": 0.0,
            "gross_profit_usd": 0.0,
            "round_trip_fees_usd": int(estimated_route_fee_usd) * 2,
            "net_profit_after_fees_usd": float(-int(estimated_route_fee_usd) * 2),
        }

    revenue = (
        pax_y * mode.fare(0, dist)
        + pax_j * mode.fare(1, dist)
        + pax_f * mode.fare(2, dist)
    )
    fuel_cost = effective_legs * max(0.0, float(fuel_lbs_per_km)) * _ENGINE_FUEL * dist * max(0.0, float(fuel_price_per_1000)) / 1000.0
    co2_cost = total_slots_used * CO2_PER_PAX_KM * dist * max(0.0, float(co2_price_per_1000)) / 1000.0
    gross_profit = revenue - fuel_cost - co2_cost
    round_trip_fees = max(0, int(estimated_route_fee_usd)) * 2
    net_after_fees = gross_profit - round_trip_fees
    profitable = net_after_fees >= float(min_net_profit_after_fees_usd)
    return {
        "profitable": profitable,
        "reason": "lucrativa_apos_taxas" if profitable else "lucro_nao_cobre_taxas_ida_volta",
        "estimated_legs": round(effective_legs, 2),
        "gross_profit_usd": round(gross_profit, 2),
        "round_trip_fees_usd": round_trip_fees,
        "net_profit_after_fees_usd": round(net_after_fees, 2),
    }


class BoostTempRerouteStore:
    """Thread-safe persistent journal for temporary boost routes and pending restorations."""

    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir is not None else paths.current().data

    @property
    def path(self) -> Path:
        return self.data_dir / STATE_FILENAME

    def load(self) -> dict[str, Any]:
        with _LOCK:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raw = {}
            except (OSError, ValueError):
                raw = {}
            return {
                "plan": normalize_plan(raw.get("plan")),
                "active_swaps": dict(raw.get("active_swaps") or {}) if isinstance(raw.get("active_swaps"), dict) else {},
                "history": list(raw.get("history") or [])[-_MAX_HISTORY:] if isinstance(raw.get("history"), list) else [],
                "last_boost": dict(raw.get("last_boost") or {}) if isinstance(raw.get("last_boost"), dict) else {},
                "last_run": dict(raw.get("last_run") or {}) if isinstance(raw.get("last_run"), dict) else {},
            }

    def _save(self, state: dict[str, Any]) -> None:
        state["history"] = list(state.get("history") or [])[-_MAX_HISTORY:]
        paths.write_atomic(
            self.path,
            json.dumps(state, ensure_ascii=False, allow_nan=False, indent=2),
            private=True,
        )

    def save_plan(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise ValueError("Configuração inválida para troca temporária de rota.")
        with _LOCK:
            state = self.load()
            merged = {**state["plan"], **dict(payload)}
            # Keep trigger_mode and only_during_4x_boost consistent when caller sends only one of them.
            if "trigger_mode" not in payload and "only_during_4x_boost" in payload:
                merged["trigger_mode"] = "boost_4x_only" if bool(payload["only_during_4x_boost"]) else "always"
            state["plan"] = normalize_plan(merged)
            self._save(state)
            return state["plan"]

    def record_boost(self, boost: Mapping[str, Any]) -> None:
        with _LOCK:
            state = self.load()
            state["last_boost"] = dict(boost)
            self._save(state)

    def record_active_swap(self, entry: Mapping[str, Any]) -> None:
        aid = str(entry.get("aircraft_id") or "")
        if not aid:
            return
        with _LOCK:
            state = self.load()
            state["active_swaps"][aid] = dict(entry)
            state["history"].append({
                "at": time.time(),
                "action": "swap_out",
                "aircraft_id": aid,
                "registration": entry.get("registration"),
                "original_route": entry.get("original_route_key"),
                "temp_route": entry.get("temp_route_key"),
                "fee_usd": int(entry.get("outgoing_fee_usd") or 0),
                "projected_net_usd": entry.get("projected_net_usd"),
            })
            self._save(state)

    def update_swap_status(self, aircraft_id: str, status: str, **extra: Any) -> None:
        aid = str(aircraft_id)
        with _LOCK:
            state = self.load()
            if aid not in state["active_swaps"]:
                return
            state["active_swaps"][aid]["status"] = status
            state["active_swaps"][aid]["updated_at"] = time.time()
            for k, v in extra.items():
                state["active_swaps"][aid][k] = v
            self._save(state)

    def mark_restore_requested(self, aircraft_id: str | None = None) -> int:
        """Flag one or all active temporary routes for immediate restoration on next cycle."""
        with _LOCK:
            state = self.load()
            targets = [str(aircraft_id)] if aircraft_id else list(state["active_swaps"].keys())
            count = 0
            for aid in targets:
                if aid in state["active_swaps"]:
                    state["active_swaps"][aid]["restore_requested"] = True
                    state["active_swaps"][aid]["status"] = "restauracao_solicitada"
                    count += 1
            if count:
                self._save(state)
            return count

    def complete_restore(self, aircraft_id: str, *, reason: str, fee_usd: int = 0) -> None:
        aid = str(aircraft_id)
        with _LOCK:
            state = self.load()
            entry = state["active_swaps"].pop(aid, None)
            if entry is not None:
                state["history"].append({
                    "at": time.time(),
                    "action": "restore",
                    "reason": reason,
                    "aircraft_id": aid,
                    "registration": entry.get("registration"),
                    "original_route": entry.get("original_route_key"),
                    "temp_route": entry.get("temp_route_key"),
                    "fee_usd": int(fee_usd),
                })
                self._save(state)

    def record_last_run(self, summary: Mapping[str, Any]) -> None:
        with _LOCK:
            state = self.load()
            state["last_run"] = dict(summary)
            self._save(state)

    def report(self) -> dict[str, Any]:
        state = self.load()
        now = time.time()
        active_list = sorted(
            state["active_swaps"].values(),
            key=lambda r: float(r.get("swapped_at") or 0.0),
            reverse=True,
        )
        return {
            "plan": state["plan"],
            "active_count": len(active_list),
            "active_swaps": active_list,
            "history": list(reversed(state["history"][-20:])),
            "last_boost": state["last_boost"],
            "last_run": state["last_run"],
            "next_utc_reset_at": next_utc_midnight(now),
            "seconds_until_utc_reset": seconds_until_utc_midnight(now),
        }


def _resolve_endpoint_with_id(code: str, existing_ep: Mapping[str, Any] | None = None,
                              hub_map: Mapping[str, str] | None = None) -> dict[str, str] | None:
    """Resolve an airport code into an endpoint dict with a verified numeric AM4 game ID."""
    clean_code = str(code or "").strip().upper()
    if existing_ep and isinstance(existing_ep, Mapping):
        ex_id = str(existing_ep.get("id") or "").strip()
        ex_code = str(existing_ep.get("code") or clean_code).strip().upper()
        ex_name = str(existing_ep.get("name") or "").strip()
        if ex_id.isdigit() and ex_code == clean_code:
            return endpoint(ex_id, code=ex_code, name=ex_name)
    if hub_map and clean_code in hub_map:
        hid = str(hub_map[clean_code]).strip()
        if hid.isdigit():
            return endpoint(hid, code=clean_code)
    cat = by_code(clean_code) if clean_code else None
    if cat is not None and str(cat.game_id or "").isdigit():
        return endpoint(str(cat.game_id), code=clean_code)
    return None


def _estimate_route_fee_usd(distance_km: float) -> int:
    """Conservative upper-bound estimate of AM4's route fee before opening new_route_info.php."""
    # Real AM4 route fees scale roughly ~$70-$90/km + $100k base (e.g. 10,000km -> ~$900k).
    return max(250_000, int(round(120_000 + max(0.0, float(distance_km)) * 85.0)))


def _should_restore(entry: Mapping[str, Any], boost: Mapping[str, Any], now: float) -> bool:
    if entry.get("restore_requested"):
        return True
    entry_mode = str(entry.get("trigger_mode") or ("boost_4x_only" if entry.get("only_during_4x_boost", True) else "always"))
    if entry_mode == "boost_4x_only" and not boost.get("active"):
        return True
    restore_at = float(entry.get("restore_at") or entry.get("boost_ends_at") or 0.0)
    if restore_at > 0 and now >= restore_at:
        return True
    return False


def _route_label(origin: Mapping[str, Any], destination: Mapping[str, Any]) -> str:
    oc = str(origin.get("code") or origin.get("id") or "?").strip().upper()
    dc = str(destination.get("code") or destination.get("id") or "?").strip().upper()
    return f"{oc} ↔ {dc}"


def _reserved_original_keys(active_swaps: Mapping[str, Mapping[str, Any]],
                            blocked_list: list[dict[str, Any]]) -> set[str]:
    """Protect every active swap's original route (and recently exhausted routes) from being picked by another plane."""
    keys: set[str] = set()
    for entry in active_swaps.values():
        rk = str(entry.get("original_route_key") or "").strip()
        if rk:
            keys.add(rk)
        oo = entry.get("original_origin")
        od = entry.get("original_destination")
        if isinstance(oo, Mapping) and isinstance(od, Mapping):
            rk2 = route_key(oo, od)
            if rk2:
                keys.add(rk2)
            if oo.get("code") and od.get("code"):
                keys.add(route_key(endpoint(code=oo["code"]), endpoint(code=od["code"])))
    for row in blocked_list:
        rk = str(row.get("route") or "").strip()
        if rk:
            keys.add(rk)
    return keys


def _restore_due_temp_routes(
    bot,
    registry,
    store: BoostTempRerouteStore,
    boost: Mapping[str, Any],
    plan: Mapping[str, Any],
    *,
    now: float,
) -> dict[str, int]:
    """Restore any expired or operator-requested temporary routes back to their original routes."""
    state = store.load()
    active = state["active_swaps"]
    restored = 0
    restored_ids: set[str] = set()
    waiting_landing = 0
    waiting_hub = 0
    max_restores = max(5, int(plan.get("max_swaps_per_cycle") or 3))

    for aid, entry in list(active.items()):
        if restored >= max_restores or getattr(bot, "stopping", False):
            break
        if not _should_restore(entry, boost, now):
            continue
        orig_origin = entry.get("original_origin") or {}
        orig_dest = entry.get("original_destination") or {}
        orig_relation = {"origin": orig_origin, "destination": orig_dest}
        try:
            live = _live_route(bot, aid)
        except WebDriverException:
            continue
        if live is None:
            continue
        if live.matches(orig_relation) and not live.paused:
            store.complete_restore(aid, reason="ja_restaurada_no_jogo", fee_usd=0)
            log.info("Troca temporária: %s já está de volta na rota original %s.",
                     entry.get("registration") or aid, entry.get("original_route_key"))
            restored += 1
            restored_ids.add(str(aid))
            continue
        if not live.landed or live.paused:
            waiting_landing += 1
            store.update_swap_status(aid, "aguardando_pouso_para_restaurar")
            continue
        if not endpoint_matches(orig_origin, endpoint(code=live.codes[0])):
            waiting_hub += 1
            store.update_swap_status(aid, "aguardando_retorno_ao_hub")
            continue
        if getattr(bot, "dry_run", False):
            log.info(
                "[SIMULAÇÃO] Troca temporária: restauraria %s para a rota original %s.",
                entry.get("registration") or aid, entry.get("original_route_key"),
            )
            continue
        if has_pending_reroute():
            break
        current_row = {
            "aircraft_id": aid,
            "registration": entry.get("registration") or aid,
            "model": entry.get("model") or "",
            "origin": endpoint(code=live.codes[0]),
            "destination": endpoint(code=live.codes[1]),
        }
        reserve = bot.config.get_int("settings", "cash_reserve", 100_000)
        status, fee = swap_aircraft_route(
            bot,
            registry,
            current_row,
            orig_origin,
            orig_dest,
            expected_id=live.id,
            profit=float(entry.get("original_profit_per_day") or 0.0),
            max_fee_usd=int(plan.get("max_route_fee_usd") or 0),
            min_cash_reserve_usd=reserve,
            allow_duplicates=False,
        )
        if status == "trocada":
            reason = "reset_demanda_utc" if entry.get("trigger_mode") == "always" else "boost_encerrado"
            store.complete_restore(aid, reason=reason, fee_usd=fee)
            restored += 1
            restored_ids.add(str(aid))
            reg = entry.get("registration") or aid
            label = entry.get("original_route_label") or entry.get("original_route_key")
            msg = f"{reg} voltou para a rota original {label} (taxa ${fmt(fee)})."
            log.info("Troca temporária restaurada: %s", msg)
            if plan.get("notify_telegram", True):
                bot.notify(f"🔄 <b>Rota original restaurada</b>: {esc(msg)}", category="routes")
        else:
            store.update_swap_status(
                aid,
                f"restauracao_adiada:{status}",
                restore_attempts=int(entry.get("restore_attempts") or 0) + 1,
            )
            log.warning("Troca temporária: restauração de %s adiada (%s).",
                        entry.get("registration") or aid, status)

    return {
        "restored": restored,
        "restored_ids": sorted(restored_ids),
        "waiting_landing": waiting_landing,
        "waiting_hub": waiting_hub,
    }


def run_boost_temp_reroute_cycle(bot, registry, *, data_dir: Path | None = None) -> dict[str, Any]:
    """Run restoration of expired temporary routes and (if enabled) swap exhausted-demand aircraft during 4x boost."""
    from fleet import search_routes

    now = time.time()
    store = BoostTempRerouteStore(data_dir=data_dir)
    state = store.load()
    plan = state["plan"]

    boost = read_speed_boost_status(bot)
    store.record_boost(boost)

    if getattr(bot, "_observation_only", False):
        return {"state": "observation_only", "boost": boost}

    # Phase 1: ALWAYS check and restore expired/requested temporary routes even if opt-in is now OFF.
    restore_stats = _restore_due_temp_routes(bot, registry, store, boost, plan, now=now)

    # Phase 2: Outgoing temporary reroute (strictly opt-in).
    if not plan["enabled"]:
        summary = {"at": now, "state": "disabled", "boost": boost, **restore_stats, "swapped": 0}
        store.record_last_run(summary)
        return summary

    trigger_mode = str(plan.get("trigger_mode") or "always")
    min_sec = int(float(plan["min_boost_remaining_hours"]) * 3600)
    utc_reset_at = next_utc_midnight(now)
    utc_remaining_sec = max(0, int(round(utc_reset_at - now)))

    if trigger_mode == "boost_4x_only":
        if not boost["active"] or boost["remaining_seconds"] < min_sec:
            reason = "boost_4x_inativo" if not boost["active"] else "boost_4x_tempo_insuficiente"
            summary = {"at": now, "state": reason, "boost": boost, **restore_stats, "swapped": 0}
            store.record_last_run(summary)
            return summary
        window_remaining_hours = boost["remaining_seconds"] / 3600.0
        effective_speed_mult = 4.0
        restore_at = now + boost["remaining_seconds"]
        window_label = "boost 4x"
    else:
        # Standard ("always") mode: swap whenever demand is exhausted and restore at 00:00 UTC daily reset.
        if utc_remaining_sec < min_sec:
            summary = {"at": now, "state": "reset_utc_proximo", "boost": boost, **restore_stats, "swapped": 0}
            store.record_last_run(summary)
            return summary
        window_remaining_hours = utc_remaining_sec / 3600.0
        if boost["active"] and boost["remaining_seconds"] > 0:
            boost_overlap_h = min(window_remaining_hours, boost["remaining_seconds"] / 3600.0)
            normal_rest_h = max(0.0, window_remaining_hours - boost_overlap_h)
            effective_speed_mult = (boost_overlap_h * 4.0 + normal_rest_h * 1.0) / window_remaining_hours
            window_label = "até 00:00 UTC (com 4x)"
        else:
            effective_speed_mult = 1.0
            window_label = "até 00:00 UTC"
        restore_at = utc_reset_at

    if has_pending_reroute():
        summary = {"at": now, "state": "troca_pendente", "boost": boost, **restore_stats, "swapped": 0}
        store.record_last_run(summary)
        return summary

    state = store.load()
    active_swaps = state["active_swaps"]
    if len(active_swaps) >= int(plan["max_active_temp_routes"]):
        summary = {"at": now, "state": "limite_rotas_temporarias", "boost": boost, **restore_stats, "swapped": 0}
        store.record_last_run(summary)
        return summary

    prof = load_profitability_report(data_dir=data_dir)
    prof_checked_at = float(prof.get("checked_at") or 0.0)
    # Never act on a stale profitability report from a previous UTC day or >15 min ago
    # (prevents immediately re-swapping a route whose demand just reset at 00:00 UTC).
    if prof_checked_at <= 0 or int(prof_checked_at // 86400) != int(now // 86400) or (now - prof_checked_at) > 900:
        summary = {"at": now, "state": "relatorio_demanda_desatualizado", "boost": boost, **restore_stats, "swapped": 0}
        store.record_last_run(summary)
        return summary

    just_restored = set(restore_stats.get("restored_ids") or ())
    blocked_list = [
        row for row in (prof.get("blocked_aircraft") or [])
        if isinstance(row, dict)
        and str(row.get("reason") or "") in ("demanda_esgotada", "demanda_nao_cobre_custos")
        and str(row.get("aircraft_id") or "") not in active_swaps
        and str(row.get("aircraft_id") or "") not in just_restored
    ]
    if not blocked_list:
        summary = {"at": now, "state": "sem_aeronaves_retidas", "boost": boost, **restore_stats, "swapped": 0}
        store.record_last_run(summary)
        return summary

    fuel_price = float(bot.fuel_cost_basis())
    co2_price = float(bot.co2_cost_basis())
    if not operating_prices_valid(fuel_price, co2_price):
        summary = {"at": now, "state": "precos_insumos_indisponiveis", "boost": boost, **restore_stats, "swapped": 0}
        store.record_last_run(summary)
        return summary

    market = load_market()
    reg_snap = registry.snapshot(allow_duplicates=True)
    rels = {
        str(r.get("aircraft_id")): r
        for r in (reg_snap.get("current_relations") or reg_snap.get("relations") or ())
        if isinstance(r, dict) and r.get("aircraft_id")
    }
    hub_snap = HubRegistry().snapshot()
    owned_hub_ids: set[str] = set()
    hub_code_to_id: dict[str, str] = {}
    raw_hubs = hub_snap.get("hubs") or []
    if isinstance(raw_hubs, list):
        for h in raw_hubs:
            if isinstance(h, dict) and h.get("id"):
                hid = str(h["id"])
                owned_hub_ids.add(hid)
                if h.get("code"):
                    hub_code_to_id[str(h["code"]).upper()] = hid
    elif isinstance(raw_hubs, dict):
        for hid, h in raw_hubs.items():
            if isinstance(h, dict) and h.get("owned", True):
                owned_hub_ids.add(str(hid))
                if h.get("code"):
                    hub_code_to_id[str(h["code"]).upper()] = str(hid)

    reserved_keys = _reserved_original_keys(active_swaps, blocked_list)
    max_swaps = int(plan["max_swaps_per_cycle"])
    swapped = 0
    skipped = 0
    skip_reasons: dict[str, int] = {}

    def _note_skip(reason: str) -> None:
        nonlocal skipped
        skipped += 1
        skip_reasons[reason] = skip_reasons.get(reason, 0) + 1

    for item in blocked_list:
        if swapped >= max_swaps or getattr(bot, "stopping", False):
            break
        if len(active_swaps) + swapped >= int(plan["max_active_temp_routes"]):
            break
        aid = str(item.get("aircraft_id") or "")
        reg = str(item.get("registration") or aid)
        rel = rels.get(aid) or {}
        model_name = str(item.get("model") or rel.get("model") or "")
        model = find_model(market, model_name)
        if not model or not model.get("speed") or not model.get("fuel") or not model.get("capacity"):
            _note_skip("sem_dados_modelo")
            continue
        try:
            live = _live_route(bot, aid)
        except WebDriverException:
            _note_skip("erro_leitura_rota")
            continue
        if not live or not live.landed or live.paused:
            _note_skip("em_voo_ou_pausada")
            continue
        if live.stopover:
            _note_skip("rota_com_escala")
            continue

        cur_origin_code, cur_dest_code = live.codes[0], live.codes[1]
        orig_origin = _resolve_endpoint_with_id(cur_origin_code, rel.get("origin"), hub_code_to_id)
        orig_dest = _resolve_endpoint_with_id(cur_dest_code, rel.get("destination"), hub_code_to_id)
        # Fail-closed: NEVER swap unless we can prove BOTH numeric IDs to guarantee exact restoration later!
        if not orig_origin or not orig_dest:
            _note_skip("aeroporto_sem_id")
            continue
        at_owned_hub = not owned_hub_ids or orig_origin["id"] in owned_hub_ids

        seats = int(model["capacity"])
        max_dist = bot.config.get_int(
            "settings", "route_max_distance_big" if seats >= _BIG_SEATS else "route_max_distance", 6000
        )
        if model.get("range"):
            max_dist = min(max_dist, int(model["range"]))
        min_runway = max(
            int(model.get("runway") or 0),
            bot.config.get_int("settings", "route_min_runway", 5000),
        )

        bot.open_popup("routes_main.php", "Routes", "nav_routes")
        bot.ajax("research_main.php", "routeAction")
        candidates = []
        for dist in (max_dist, max_dist // 2):
            if dist < 500 or getattr(bot, "stopping", False):
                break
            found = search_routes(bot, orig_origin["id"], dist, min_runway)
            for cand in found:
                if not cand.code or cand.arr_id == orig_dest["id"] or cand.code == orig_dest["code"]:
                    continue
                if cand.event_demand_boosted:
                    continue
                # If landed at a non-hub airport, require the temporary destination to be one
                # of our owned hubs so maintenance/A-checks remain reachable on the route.
                if not at_owned_hub and cand.arr_id not in owned_hub_ids:
                    continue
                cand_ep = endpoint(cand.arr_id, code=cand.code)
                if registry.is_occupied(orig_origin, cand_ep, aid):
                    continue
                cand_rk_id = route_key(orig_origin, cand_ep)
                cand_rk_code = route_key(endpoint(code=orig_origin["code"]), endpoint(code=cand.code))
                if cand_rk_id in reserved_keys or cand_rk_code in reserved_keys:
                    continue
                candidates.append(cand)
            if candidates:
                break

        if not candidates:
            _note_skip("sem_candidato_hub" if not at_owned_hub else "sem_candidatos")
            continue

        ranked = rank_candidates(
            candidates,
            seats=seats,
            model=model,
            mode=getattr(bot, "mode", EASY),
            load_factor=float(bot.load_factor()),
            fuel_price=fuel_price,
            co2_price=co2_price,
            premium=bot.config.get_bool("options", "auto_seats", True),
        )
        chosen = None
        chosen_proj = None
        for cand, econ in ranked[:5]:
            est_fee = _estimate_route_fee_usd(cand.distance)
            if est_fee > int(plan["max_route_fee_usd"]):
                continue
            proj = project_temp_route_net_profit(
                distance_km=cand.distance,
                cruise_speed_kmh=float(model["speed"]),
                seats_capacity=seats,
                fuel_lbs_per_km=float(model["fuel"]),
                demand_yjf=(cand.y, cand.j, cand.f),
                remaining_boost_hours=window_remaining_hours,
                estimated_route_fee_usd=est_fee,
                fuel_price_per_1000=fuel_price,
                co2_price_per_1000=co2_price,
                load_factor=float(bot.load_factor()),
                mode=getattr(bot, "mode", EASY),
                speed_multiplier=effective_speed_mult,
                min_net_profit_after_fees_usd=int(plan["min_net_profit_after_fees_usd"]),
            )
            if proj["profitable"]:
                chosen = (cand, econ)
                chosen_proj = proj
                break

        if chosen is None or chosen_proj is None:
            _note_skip("nao_cobre_taxas_ida_volta")
            continue

        cand, econ = chosen
        temp_dest = endpoint(cand.arr_id, code=cand.code, name=cand.name)
        orig_rk = route_key(orig_origin, orig_dest) or _route_label(orig_origin, orig_dest)
        temp_rk = route_key(orig_origin, temp_dest) or _route_label(orig_origin, temp_dest)
        orig_label = _route_label(orig_origin, orig_dest)
        temp_label = _route_label(orig_origin, temp_dest)

        if getattr(bot, "dry_run", False):
            log.info(
                "[SIMULAÇÃO] Troca temporária (%s): trocaria %s de %s para %s "
                "(lucro líq. est. após taxas ida+volta: $%s em %.1fh).",
                window_label, reg, orig_label, temp_label,
                fmt(int(chosen_proj["net_profit_after_fees_usd"])), window_remaining_hours,
            )
            swapped += 1
            continue

        current_row = {
            "aircraft_id": aid,
            "registration": reg,
            "model": model_name,
            "origin": orig_origin,
            "destination": orig_dest,
        }
        status, fee = swap_aircraft_route(
            bot,
            registry,
            current_row,
            orig_origin,
            temp_dest,
            expected_id=live.id,
            profit=econ.profit_per_day,
            max_fee_usd=int(plan["max_route_fee_usd"]),
            min_cash_reserve_usd=max(
                int(plan["min_cash_reserve_usd"]),
                bot.config.get_int("settings", "cash_reserve", 100_000),
            ),
            allow_duplicates=False,
            log_prefix="Troca temporária",
            suppress_notify=True,
        )
        if status == "trocada":
            reserved_keys.add(orig_rk)
            reserved_keys.add(route_key(endpoint(code=orig_origin["code"]), endpoint(code=orig_dest["code"])))
            store.record_active_swap({
                "aircraft_id": aid,
                "registration": reg,
                "model": model_name,
                "original_origin": orig_origin,
                "original_destination": orig_dest,
                "original_route_key": orig_rk,
                "original_route_label": orig_label,
                "original_profit_per_day": rel.get("profit_per_day"),
                "temp_origin": orig_origin,
                "temp_destination": temp_dest,
                "temp_route_key": temp_rk,
                "temp_route_label": temp_label,
                "outgoing_fee_usd": fee,
                "projected_net_usd": round(chosen_proj["net_profit_after_fees_usd"]),
                "trigger_mode": trigger_mode,
                "only_during_4x_boost": trigger_mode == "boost_4x_only",
                "swapped_at": now,
                "restore_at": restore_at,
                "boost_ends_at": restore_at,
                "restore_requested": False,
                "restore_attempts": 0,
                "status": "ativa_ate_reset_utc" if trigger_mode == "always" else "ativa_em_boost",
            })
            swapped += 1
            msg = (
                f"{reg} ({model_name}) movida temporariamente de {orig_label} para {temp_label} "
                f"(taxa ${fmt(fee)}, lucro líq. est. ${fmt(int(chosen_proj['net_profit_after_fees_usd']))} {window_label})."
            )
            log.info("Troca temporária ativada: %s", msg)
            if plan.get("notify_telegram", True):
                bot.notify(f"🔀 <b>Rota temporária ({esc(window_label)})</b>: {esc(msg)}", category="routes")
        else:
            _note_skip(f"recusada:{status}")
            log.info("Troca temporária ignorada para %s: %s.", reg, status)

    summary = {
        "at": now,
        "state": "ok",
        "boost": boost,
        **restore_stats,
        "swapped": swapped,
        "skipped": skipped,
        "skip_reasons": skip_reasons,
        "blocked_evaluated": len(blocked_list),
    }
    if swapped or skipped or restore_stats.get("restored"):
        reasons_txt = ", ".join(f"{k}={v}" for k, v in sorted(skip_reasons.items())) or "nenhum"
        log.info(
            "Troca temporária (%s): %d trocadas | %d restauradas | %d ignoradas (%s) | ativas %d/%d.",
            window_label, swapped, restore_stats.get("restored", 0), skipped, reasons_txt,
            len(active_swaps) + swapped, int(plan["max_active_temp_routes"]),
        )
    store.record_last_run(summary)
    return summary
