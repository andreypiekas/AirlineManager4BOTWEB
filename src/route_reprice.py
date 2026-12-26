"""Periodic opt-in ticket price optimizer for existing routes (fleet_details.php).

Reads each route's ``#eTicket``, ``#bTicket``, ``#fTicket`` and the native
``ticketPriceSuggest(autoY, autoJ, autoF, ...)`` values from the Auto button
inside ``fleet_details.php?id=<aircraft_id>``. Computes target fares via
``ticket_pricing.optimal_fares`` (when ``optimal_ticket_pricing=on``) or exact
Autoprice, and updates only routes whose current fares drift by >= 2% (and >= $5).

Opt-in only: disabled by default (``options.auto_reprice_routes = off``).
Throttled to check each aircraft at most once every 24h and at most 3 aircraft
per cycle so flight cycles remain fast.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Any

from selenium.common.exceptions import TimeoutException, WebDriverException

import paths
from route_registry import RouteRegistry
from ticket_pricing import optimal_fares

log = logging.getLogger("am4bot.reprice")

STATE_FILENAME = "route_reprice_state.json"
_LOCK = threading.RLock()
_RECHECK_SECONDS = 24 * 3600.0
_MAX_PER_CYCLE = 3
_MIN_PCT_DRIFT = 0.02
_MIN_USD_DRIFT = 5
_SUGGEST_RE = re.compile(r"ticketPriceSuggest\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)")
_ROUTE_ID_RE = re.compile(r"set_ticket_prices\.php.*[?&]id=(\d+)")

READ_TICKET_PANEL_JS = r"""
const root = document.getElementById('detailsAction');
if (!root) return null;
const eEl = root.querySelector('#eTicket');
const bEl = root.querySelector('#bTicket');
const fEl = root.querySelector('#fTicket');
if (!eEl || !bEl || !fEl) return null;
const autoBtn = root.querySelector('button[onclick*="ticketPriceSuggest("]');
const saveBtn = root.querySelector('button[onclick*="set_ticket_prices.php"]');
return {
  e: String(eEl.value || '').replace(/[^\d]/g, ''),
  b: String(bEl.value || '').replace(/[^\d]/g, ''),
  f: String(fEl.value || '').replace(/[^\d]/g, ''),
  auto_onclick: autoBtn ? String(autoBtn.getAttribute('onclick') || '') : '',
  save_onclick: saveBtn ? String(saveBtn.getAttribute('onclick') || '') : '',
  has_save: !!(saveBtn && !saveBtn.disabled),
};
"""

APPLY_TICKET_PRICES_JS = r"""
const [yVal, jVal, fVal] = arguments;
const root = document.getElementById('detailsAction');
if (!root) return false;
const eEl = root.querySelector('#eTicket');
const bEl = root.querySelector('#bTicket');
const fEl = root.querySelector('#fTicket');
const saveBtn = root.querySelector('button[onclick*="set_ticket_prices.php"]');
if (!eEl || !bEl || !fEl || !saveBtn || saveBtn.disabled) return false;
for (const [el, val] of [[eEl, yVal], [bEl, jVal], [fEl, fVal]]) {
  el.value = String(val);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
}
saveBtn.click();
return true;
"""


def parse_ticket_panel(raw: dict[str, Any] | None) -> dict[str, Any] | None:
    """Parse raw DOM values from ``READ_TICKET_PANEL_JS`` into clean ints."""
    if not isinstance(raw, dict):
        return None
    try:
        cur = (int(raw["e"]), int(raw["b"]), int(raw["f"]))
    except (KeyError, TypeError, ValueError):
        return None
    if any(v < 0 for v in cur):
        return None
    m_auto = _SUGGEST_RE.search(str(raw.get("auto_onclick") or ""))
    if not m_auto:
        return None
    auto = (int(m_auto[1]), int(m_auto[2]), int(m_auto[3]))
    if any(v <= 0 for v in auto):
        return None
    m_route = _ROUTE_ID_RE.search(str(raw.get("save_onclick") or ""))
    return {
        "current": cur,
        "autoprice": auto,
        "route_id": m_route[1] if m_route else None,
        "has_save": bool(raw.get("has_save")),
    }


def needs_reprice(current: tuple[int, int, int], target: tuple[int, int, int]) -> bool:
    """True when any class differs by >= 2% and at least $5."""
    for cur_v, tgt_v in zip(current, target):
        if tgt_v <= 0:
            continue
        diff = abs(cur_v - tgt_v)
        if diff >= _MIN_USD_DRIFT and (diff / max(1, tgt_v)) >= _MIN_PCT_DRIFT:
            return True
    return False


class RouteRepriceStore:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir is not None else paths.current().data
        self.path = self.data_dir / STATE_FILENAME

    def load(self) -> dict[str, Any]:
        with _LOCK:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}
        if not isinstance(raw, dict):
            raw = {}
        return {
            "schema_version": 1,
            "checked_at": raw.get("checked_at") if isinstance(raw.get("checked_at"), dict) else {},
            "adjusted_count": int(raw.get("adjusted_count") or 0),
            "last_run_at": raw.get("last_run_at"),
            "history": raw.get("history") if isinstance(raw.get("history"), list) else [],
        }

    def save(self, state: dict[str, Any]) -> None:
        out = {
            "schema_version": 1,
            "checked_at": dict(state.get("checked_at") or {}),
            "adjusted_count": int(state.get("adjusted_count") or 0),
            "last_run_at": state.get("last_run_at"),
            "history": list(state.get("history") or [])[-50:],
        }
        with _LOCK:
            paths.write_atomic(
                self.path,
                json.dumps(out, ensure_ascii=False, allow_nan=False, indent=2),
                private=True,
            )


def run_route_reprice_cycle(
    bot,
    *,
    max_per_cycle: int = _MAX_PER_CYCLE,
    store: RouteRepriceStore | None = None,
) -> dict[str, Any]:
    """Check up to ``max_per_cycle`` existing routes and update stale ticket prices."""
    cfg = bot.config
    if not cfg.get_bool("options", "auto_reprice_routes", False):
        return {"status": "disabled", "checked": 0, "adjusted": 0}
    if getattr(bot, "stopping", False) or getattr(bot, "_observation_only", False):
        return {"status": "skipped", "checked": 0, "adjusted": 0}

    st = store or RouteRepriceStore()
    state = st.load()
    checked_map: dict[str, float] = state["checked_at"]
    now = time.time()

    snap = RouteRegistry().snapshot()
    relations = snap.get("current_relations") or snap.get("relations") or []
    due: list[dict[str, Any]] = []
    for rel in relations:
        if not isinstance(rel, dict):
            continue
        aid = str(rel.get("aircraft_id") or "").strip()
        if not aid or not aid.isdecimal():
            continue
        last_chk = float(checked_map.get(aid) or 0.0)
        if now - last_chk >= _RECHECK_SECONDS:
            due.append({
                "aircraft_id": aid,
                "registration": str(rel.get("registration") or aid),
                "route": str(rel.get("route_key") or ""),
                "last_checked": last_chk,
            })
    due.sort(key=lambda r: r["last_checked"])
    batch = due[:max(1, int(max_per_cycle))]
    if not batch:
        return {"status": "up_to_date", "checked": 0, "adjusted": 0}

    use_optimal = cfg.get_bool("options", "optimal_ticket_pricing", False)
    checked_n = 0
    adjusted_n = 0
    try:
        bot.open_popup("routes_main.php", "Routes", "nav_routes")
        for item in batch:
            if getattr(bot, "stopping", False):
                break
            aid = item["aircraft_id"]
            reg = item["registration"]
            try:
                bot.ajax(f"fleet_details.php?id={aid}", "detailsAction")
                panel = parse_ticket_panel(bot.js(READ_TICKET_PANEL_JS))
            except (TimeoutException, WebDriverException):
                continue
            checked_map[aid] = time.time()
            checked_n += 1
            if panel is None or not panel["has_save"]:
                continue
            target = optimal_fares(panel["autoprice"], getattr(bot, "mode", None), enabled=use_optimal)
            if not needs_reprice(panel["current"], target):
                continue
            if getattr(bot, "dry_run", False):
                log.info(
                    "[SIMULAÇÃO] Ajustaria tarifas de %s (%s): %s → %s (%s).",
                    reg, item["route"], panel["current"], target,
                    "ótimo" if use_optimal else "autoprice",
                )
                continue
            ok = bool(bot.js(APPLY_TICKET_PRICES_JS, target[0], target[1], target[2]))
            if ok:
                bot.pause(0.6, 1.0)
                adjusted_n += 1
                state["adjusted_count"] = int(state.get("adjusted_count") or 0) + 1
                state.setdefault("history", []).append({
                    "at": time.time(),
                    "aircraft_id": aid,
                    "registration": reg,
                    "route": item["route"],
                    "old_fares": list(panel["current"]),
                    "new_fares": list(target),
                    "optimal": use_optimal,
                })
                log.info(
                    "Tarifas ajustadas em %s (%s): Y/J/F %s → %s (%s).",
                    reg, item["route"],
                    "/".join(map(str, panel["current"])),
                    "/".join(map(str, target)),
                    "ótimo" if use_optimal else "autoprice",
                )
    except (TimeoutException, WebDriverException) as exc:
        log.warning("Reajuste de tarifas indisponível neste ciclo (%s).", exc.__class__.__name__)
    finally:
        bot.close_popup(quiet=True)

    state["last_run_at"] = time.time()
    st.save(state)
    return {"status": "ok", "checked": checked_n, "adjusted": adjusted_n}
