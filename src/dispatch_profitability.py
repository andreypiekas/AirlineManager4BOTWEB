"""Pre-departure route demand & profitability guard.

Before dispatching landed aircraft, fetches each ready aircraft's live
``fleet_details.php?id=<aircraft_id>`` inside the authenticated browser
session (parallel chunked fetch), reads remaining daily demand (``#list-demand``),
cabin seats (``#seat-layout``), ticket prices (``#eTicket``/``#bTicket``/``#fTicket``),
and route distance, and computes expected per-leg revenue vs. fuel + CO2 cost.

If expected profit is below ``settings.min_dispatch_profit_usd`` (default 0,
meaning revenue does not cover fuel + CO2 costs), that aircraft is held back
from departure until demand recovers.

Opt-in only: disabled by default (``options.skip_unprofitable_departures = off``).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from selenium.common.exceptions import WebDriverException

import paths
from economy import load_market
from flight_history_calibration import FlightHistoryCalibrator
from route_optimizer import CO2_PER_PAX_KM

log = logging.getLogger("am4bot.vuelos")

STATE_FILENAME = "dispatch_profitability.json"
_LOCK = threading.RLock()
_KM_RE = re.compile(r"([\d,]+)\s*km\b", re.I)

# Fetch fleet_details.php?id=<aid> in parallel chunks of 6 with 6s timeout per request.
FETCH_READY_DETAILS_BATCH_JS = r"""
const ids = Array.from(arguments[0] || [], String).filter(x => /^\d{1,14}$/.test(x));
const done = arguments[arguments.length - 1];
const nums = txt => (String(txt || '').match(/[\d,]+/g) || []).map(n => Number(n.replace(/,/g, '')));

async function fetchOne(aid) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 6000);
  try {
    const res = await fetch('fleet_details.php?id=' + encodeURIComponent(aid), {
      credentials: 'same-origin',
      signal: ctrl.signal,
    });
    if (!res.ok) return { aircraft_id: aid, ok: false };
    const html = await res.text();
    const doc = new DOMParser().parseFromString(html, 'text/html');
    const seats = [...doc.querySelectorAll('#seat-layout .col-4')].map(c => nums(c.textContent)[0] || 0);
    const demandCols = [...doc.querySelectorAll('#list-demand .col-4')].map(c => nums(c.textContent));
    const remaining = demandCols.map(n => (n.length >= 1 ? n[0] : null));
    const daily = demandCols.map(n => (n.length >= 2 ? n[1] : (n[0] ?? null)));
    const autoBtn = doc.querySelector('[onclick*="ticketPriceSuggest"]');
    const autoRaw = autoBtn ? String(autoBtn.getAttribute('onclick') || '') : '';
    const autoMatch = autoRaw.match(/ticketPriceSuggest\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/);
    const autoPrices = autoMatch ? [Number(autoMatch[1]), Number(autoMatch[2]), Number(autoMatch[3])] : [0, 0, 0];
    const tickets = ['eTicket', 'bTicket', 'fTicket'].map((id, idx) => {
      const el = doc.getElementById(id);
      const val = el ? Number(String(el.value || '').replace(/[^\d]/g, '')) : 0;
      return val > 0 ? val : autoPrices[idx];
    });
    const text = (doc.body && doc.body.textContent) || '';
    const kmMatch = text.match(/([\d,]+)\s*km\b/i);
    const distance_km = kmMatch ? Number(kmMatch[1].replace(/,/g, '')) : 0;
    return {
      aircraft_id: aid,
      ok: seats.length === 3 && remaining.length === 3 && remaining.every(v => typeof v === 'number'),
      seats,
      remaining,
      daily,
      tickets,
      distance_km,
    };
  } catch (_err) {
    return { aircraft_id: aid, ok: false };
  } finally {
    clearTimeout(timer);
  }
}

(async () => {
  const out = [];
  for (let i = 0; i < ids.length; i += 6) {
    const chunk = ids.slice(i, i + 6);
    const part = await Promise.all(chunk.map(fetchOne));
    out.push(...part);
  }
  done(out);
})();
"""


def evaluate_flight_profitability(
    *,
    seats_yjf: Sequence[int],
    remaining_yjf: Sequence[int],
    tickets_yjf: Sequence[int | float],
    distance_km: float,
    fuel_lbs_per_km: float,
    fuel_price_per_1000: float,
    co2_price_per_1000: float,
    load_factor: float = 0.85,
    co2_kg_per_pax_km: float = CO2_PER_PAX_KM,
    min_profit_usd: int = 0,
) -> dict[str, Any]:
    """Compute single-leg expected revenue vs. fuel + CO2 cost given remaining daily demand."""
    sy, sj, sf = (max(0, int(v)) for v in seats_yjf[:3])
    ry, rj, rf = (max(0, int(v)) for v in remaining_yjf[:3])
    py, pj, pf = (max(0.0, float(v)) for v in tickets_yjf[:3])
    lf = max(0.1, min(1.0, float(load_factor)))

    pax_y = min(sy * lf, float(ry))
    pax_j = min(sj * lf, float(rj))
    pax_f = min(sf * lf, float(rf))
    expected_revenue = pax_y * py + pax_j * pj + pax_f * pf

    # Zero remaining demand across all classes always produces $0 revenue -> never profitable.
    if (ry + rj + rf) <= 0:
        fuel_cost = max(0.0, float(fuel_lbs_per_km) * max(0.0, float(distance_km)) / 1000.0 * float(fuel_price_per_1000))
        return {
            "profitable": False,
            "reason": "demanda_esgotada",
            "expected_pax": (0.0, 0.0, 0.0),
            "expected_revenue_usd": 0.0,
            "fuel_cost_usd": round(fuel_cost, 2),
            "co2_cost_usd": 0.0,
            "total_cost_usd": round(fuel_cost, 2),
            "expected_profit_usd": round(-fuel_cost, 2),
        }

    dist = max(0.0, float(distance_km))
    fuel_cost = (max(0.0, float(fuel_lbs_per_km)) * dist / 1000.0) * max(0.0, float(fuel_price_per_1000))
    co2_quotas = (pax_y + pax_j * 2.0 + pax_f * 3.0) * max(0.0, float(co2_kg_per_pax_km)) * dist
    co2_cost = (co2_quotas / 1000.0) * max(0.0, float(co2_price_per_1000))
    total_cost = fuel_cost + co2_cost
    profit = expected_revenue - total_cost
    profitable = profit >= float(min_profit_usd)

    return {
        "profitable": profitable,
        "reason": "lucrativa" if profitable else "demanda_nao_cobre_custos",
        "expected_pax": (round(pax_y, 1), round(pax_j, 1), round(pax_f, 1)),
        "expected_revenue_usd": round(expected_revenue, 2),
        "fuel_cost_usd": round(fuel_cost, 2),
        "co2_cost_usd": round(co2_cost, 2),
        "total_cost_usd": round(total_cost, 2),
        "expected_profit_usd": round(profit, 2),
    }


def load_profitability_report(data_dir: Path | None = None) -> dict[str, Any]:
    path = (Path(data_dir) if data_dir is not None else paths.current().data) / STATE_FILENAME
    with _LOCK:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            return {}


def save_profitability_report(report: Mapping[str, Any], data_dir: Path | None = None) -> None:
    path = (Path(data_dir) if data_dir is not None else paths.current().data) / STATE_FILENAME
    with _LOCK:
        paths.write_atomic(
            path,
            json.dumps(dict(report), ensure_ascii=False, allow_nan=False, indent=2),
            private=True,
        )


def _model_fuel_lookup() -> dict[str, float]:
    out: dict[str, float] = {}
    for row in load_market():
        if isinstance(row, dict) and row.get("name") and row.get("fuel"):
            try:
                out[str(row["name"]).strip().casefold()] = float(row["fuel"])
            except (TypeError, ValueError):
                continue
    return out


def evaluate_ready_departures(
    bot,
    registry,
    *,
    landed_ids: Sequence[str] | None = None,
    min_profit_usd: int | None = None,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Inspect all landed/ready aircraft via live fleet_details.php and flag unprofitable flights."""
    from selective_depart import collect_dispatch_rows

    if landed_ids is None:
        rows = collect_dispatch_rows(bot)
        ids = [str(r["id"]) for r in rows if isinstance(r, dict) and r.get("id")]
    else:
        ids = [str(i) for i in landed_ids if str(i).isdecimal()]

    min_profit = (
        int(bot.config.get_int("settings", "min_dispatch_profit_usd", 0))
        if min_profit_usd is None else int(min_profit_usd)
    )
    if not ids:
        report = {
            "checked_at": time.time(),
            "checked_count": 0,
            "approved_count": 0,
            "blocked_count": 0,
            "min_profit_usd": min_profit,
            "blocked_ids": {},
            "blocked_aircraft": [],
        }
        save_profitability_report(report, data_dir=data_dir)
        return report

    try:
        details_list = bot.driver.execute_async_script(FETCH_READY_DETAILS_BATCH_JS, ids) or []
    except WebDriverException as exc:
        log.warning("Análise de demanda pré-despacho indisponível (%s); mantendo despacho padrão.", exc.__class__.__name__)
        return {
            "checked_at": time.time(),
            "checked_count": 0,
            "approved_count": len(ids),
            "blocked_count": 0,
            "min_profit_usd": min_profit,
            "blocked_ids": {},
            "blocked_aircraft": [],
            "error": exc.__class__.__name__,
        }

    reg_snap = registry.snapshot(allow_duplicates=True)
    rels = {
        str(r.get("aircraft_id")): r
        for r in (reg_snap.get("current_relations") or reg_snap.get("relations") or ())
        if isinstance(r, dict) and r.get("aircraft_id")
    }
    fuel_by_model = _model_fuel_lookup()
    calibrator = FlightHistoryCalibrator()
    fuel_price = float(bot.fuel_cost_basis()) if hasattr(bot, "fuel_cost_basis") else 650.0
    co2_price = float(bot.co2_cost_basis()) if hasattr(bot, "co2_cost_basis") else 125.0
    load_factor = float(bot.load_factor()) if hasattr(bot, "load_factor") else 0.85

    blocked_ids: dict[str, str] = {}
    blocked_aircraft: list[dict[str, Any]] = []
    checked = 0
    approved = 0

    for item in details_list:
        if not isinstance(item, dict) or not item.get("ok"):
            continue
        aid = str(item["aircraft_id"])
        checked += 1
        rel = rels.get(aid) or {}
        reg = str(rel.get("registration") or aid)
        model_name = str(rel.get("model") or "")
        route_key = str(rel.get("route_key") or "")
        dist_km = float(item.get("distance_km") or rel.get("distance_km") or 0.0)
        fuel_lbs_km = fuel_by_model.get(model_name.strip().casefold(), 0.0)
        co2_coeff = calibrator.calibrated_co2_coeff(model_name, base=CO2_PER_PAX_KM) if model_name else CO2_PER_PAX_KM
        rem = item["remaining"]

        # If remaining demand is 0/0/0 we always know revenue is $0 regardless of distance lookup.
        if sum(max(0, int(v)) for v in rem[:3]) > 0 and (dist_km <= 0 or fuel_lbs_km <= 0):
            approved += 1
            continue

        ev = evaluate_flight_profitability(
            seats_yjf=item["seats"],
            remaining_yjf=rem,
            tickets_yjf=item["tickets"],
            distance_km=dist_km,
            fuel_lbs_per_km=fuel_lbs_km,
            fuel_price_per_1000=fuel_price,
            co2_price_per_1000=co2_price,
            load_factor=load_factor,
            co2_kg_per_pax_km=co2_coeff,
            min_profit_usd=min_profit,
        )
        if ev["profitable"]:
            approved += 1
        else:
            blocked_ids[aid] = ev["reason"]
            blocked_aircraft.append({
                "aircraft_id": aid,
                "registration": reg,
                "model": model_name,
                "route": route_key,
                "remaining_yjf": list(rem[:3]),
                "expected_revenue_usd": ev["expected_revenue_usd"],
                "total_cost_usd": ev["total_cost_usd"],
                "expected_profit_usd": ev["expected_profit_usd"],
                "reason": ev["reason"],
            })

    report = {
        "checked_at": time.time(),
        "checked_count": checked,
        "approved_count": approved,
        "blocked_count": len(blocked_ids),
        "min_profit_usd": min_profit,
        "blocked_ids": blocked_ids,
        "blocked_aircraft": blocked_aircraft[:500],
    }
    save_profitability_report(report, data_dir=data_dir)
    log.info(
        "Análise de demanda pré-despacho: %d analisadas | %d lucrativas | %d retidas "
        "(demanda não cobre custos / lucro mín. $%s).",
        checked, approved, len(blocked_ids), f"{min_profit:,}",
    )
    for row in blocked_aircraft[:10]:
        log.info(
            "Voo retido por demanda insuficiente: %s (%s) · demanda restante Y/J/F %s · "
            "receita est. $%s vs. custo $%s (lucro $%s).",
            row["registration"], row["route"] or row["model"],
            "/".join(map(str, row["remaining_yjf"])),
            f"{int(row['expected_revenue_usd']):,}",
            f"{int(row['total_cost_usd']):,}",
            f"{int(row['expected_profit_usd']):,}",
        )
    return report
