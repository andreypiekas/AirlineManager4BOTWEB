"""Opt-in Fleet Expansion & Replacement Automation:
1. Automatic PAX Hangar Slot Purchase (``hangars.php?type=pax`` -> ``mode=upgrade``)
   with configurable max price cap, cash reserve, 24h limit, and full-hangar guard.
2. Automatic Model Swap (Sell Model X -> Buy Model Y via G4):
   sells the lowest-margin landed aircraft of a configured model (``fleet_details.php``
   -> ``fleet_sell.php`` -> ``fleet_sell.php?mode=do``) only when free cash already covers
   the configured threshold and airport market % is above the configured minimum, freeing
   a PAX hangar slot for G4 to buy the replacement model immediately.

STRICTLY OPT-IN: both automations default to ``enabled=False``. Respects ``bot.dry_run``
and ``bot._observation_only``. Never buys or sells without explicit operator configuration.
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

from selenium.common.exceptions import TimeoutException, WebDriverException

import paths
from fleet_commitment_observations import PASSENGER_HANGAR_JS
from notify import esc
from route_registry import RouteRegistry

log = logging.getLogger("am4bot.fleet_auto")

PLAN_FILENAME = "fleet_automation_plan.json"
STATE_FILENAME = "fleet_automation_state.json"
_LOCK = threading.RLock()
_MAX_HISTORY = 100
_MONEY_RE = re.compile(r"\$\s*([\d,]+)")
_PCT_RE = re.compile(r"(\d{1,3})\s*%")

CLICK_HANGAR_UPGRADE_JS = r"""
const amount = Number(arguments[0]);
const root = document.getElementById('maintAction') || document.getElementById('popup');
if (!root) return { ok: false, reason: 'no_root' };
const target = `Ajax('hangars.php?mode=upgrade&amount=${amount}&type=','runme')`;
const buttons = [...root.querySelectorAll('button[onclick]')].filter(
  b => (b.getAttribute('onclick') || '').includes(target)
);
if (buttons.length !== 1) return { ok: false, reason: 'button_not_unique', count: buttons.length };
const btn = buttons[0];
if (btn.disabled || btn.classList.contains('not-active') || btn.classList.contains('disabled')
    || !btn.classList.contains('btn-success')) {
  return { ok: false, reason: 'button_disabled' };
}
const text = String(btn.textContent || '').trim();
btn.click();
return { ok: true, price_text: text };
"""

READ_SELL_TRIGGER_JS = r"""
const aid = String(arguments[0]);
const root = document.getElementById('detailsAction');
if (!root) return null;
const actions = root.querySelector('#list-actions') || root;
const btn = actions.querySelector(`button[onclick*="fleet_sell.php?id=${aid}"]`);
if (!btn || btn.disabled || btn.classList.contains('disabled') || btn.classList.contains('not-active')) {
  return { available: false };
}
return { available: true, onclick: String(btn.getAttribute('onclick') || '') };
"""

CLICK_SELL_PANEL_JS = r"""
const aid = String(arguments[0]);
const root = document.getElementById('detailsAction');
if (!root) return false;
const actions = root.querySelector('#list-actions') || root;
const btn = actions.querySelector(`button[onclick*="fleet_sell.php?id=${aid}"]`);
if (!btn || btn.disabled || btn.classList.contains('disabled') || btn.classList.contains('not-active')) {
  return false;
}
btn.click();
return true;
"""

READ_SELL_QUOTE_JS = r"""
const aid = String(arguments[0]);
const box = document.getElementById('sellAction');
if (!box) return null;
const doBtn = box.querySelector(`button[onclick*="fleet_sell.php?mode=do&id=${aid}"]`);
const valEl = box.querySelector('td b.text-success, .text-success');
const origEl = box.querySelector('td.text-danger');
const text = String(box.textContent || '');
return {
  has_confirm_button: !!(doBtn && !doBtn.disabled && !doBtn.classList.contains('disabled')),
  value_text: valEl ? String(valEl.textContent || '').trim() : '',
  original_text: origEl ? String(origEl.textContent || '').trim() : '',
  full_text: text,
};
"""

CLICK_SELL_CONFIRM_JS = r"""
const aid = String(arguments[0]);
const box = document.getElementById('sellAction');
if (!box) return false;
const doBtn = box.querySelector(`button[onclick*="fleet_sell.php?mode=do&id=${aid}"]`);
if (!doBtn || doBtn.disabled || doBtn.classList.contains('disabled')) return false;
doBtn.click();
return true;
"""


def parse_usd_text(raw: object) -> int | None:
    if not isinstance(raw, str):
        return None
    m = _MONEY_RE.search(raw)
    if not m:
        return None
    try:
        val = int(m[1].replace(",", ""))
        return val if val >= 0 else None
    except ValueError:
        return None


def parse_sell_quote(raw: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    resale = parse_usd_text(raw.get("value_text"))
    original = parse_usd_text(raw.get("original_text"))
    m_pct = _PCT_RE.search(str(raw.get("full_text") or ""))
    market_pct = int(m_pct[1]) if m_pct else None
    if resale is None:
        return None
    return {
        "has_confirm_button": bool(raw.get("has_confirm_button")),
        "resale_usd": resale,
        "original_usd": original,
        "market_pct": market_pct,
    }


class FleetAutomationStore:
    """Durable per-profile config & execution state for Hangar Buy and Model Swap."""

    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir is not None else paths.current().data
        self.plan_path = self.data_dir / PLAN_FILENAME
        self.state_path = self.data_dir / STATE_FILENAME

    @staticmethod
    def default_plan() -> dict[str, Any]:
        return {
            "schema_version": 1,
            "hangar_buy": {
                "enabled": False,
                "only_when_full": True,
                "amount": 1,
                "max_price_usd": 250_000_000,
                "min_cash_reserve_usd": 50_000_000,
                "max_buys_per_24h": 1,
                "notify_telegram": True,
            },
            "model_swap": {
                "enabled": False,
                "sell_model": "",
                "buy_model": "A380-800",
                "min_cash_before_sell_usd": 225_000_000,
                "min_market_pct": 70,
                "only_when_hangar_full": True,
                "max_swaps_per_24h": 2,
                "notify_telegram": True,
            },
            "updated_at": None,
        }

    @classmethod
    def validate_plan(cls, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise ValueError("Configuração de automação de frota inválida.")
        defaults = cls.default_plan()
        hb_in = payload.get("hangar_buy") if isinstance(payload.get("hangar_buy"), Mapping) else {}
        ms_in = payload.get("model_swap") if isinstance(payload.get("model_swap"), Mapping) else {}

        try:
            hb_amount = int(hb_in.get("amount", defaults["hangar_buy"]["amount"]))
            hb_max_price = int(hb_in.get("max_price_usd", defaults["hangar_buy"]["max_price_usd"]))
            hb_reserve = int(hb_in.get("min_cash_reserve_usd", defaults["hangar_buy"]["min_cash_reserve_usd"]))
            hb_max_24h = int(hb_in.get("max_buys_per_24h", defaults["hangar_buy"]["max_buys_per_24h"]))
        except (TypeError, ValueError) as exc:
            raise ValueError("Parâmetros numéricos da compra de hangar inválidos.") from exc
        if hb_amount not in (1, 10):
            raise ValueError("Quantidade de vagas de hangar deve ser 1 ou 10.")
        if not 0 <= hb_max_price <= 10**13:
            raise ValueError("Teto de preço do hangar fora da faixa permitida.")
        if not 0 <= hb_reserve <= 10**13:
            raise ValueError("Reserva mínima de caixa do hangar fora da faixa permitida.")
        if not 1 <= hb_max_24h <= 20:
            raise ValueError("Limite diário de compras de hangar deve ficar entre 1 e 20.")

        try:
            ms_min_cash = int(ms_in.get("min_cash_before_sell_usd", defaults["model_swap"]["min_cash_before_sell_usd"]))
            ms_min_pct = int(ms_in.get("min_market_pct", defaults["model_swap"]["min_market_pct"]))
            ms_max_24h = int(ms_in.get("max_swaps_per_24h", defaults["model_swap"]["max_swaps_per_24h"]))
        except (TypeError, ValueError) as exc:
            raise ValueError("Parâmetros numéricos da troca de modelo inválidos.") from exc
        if not 0 <= ms_min_cash <= 10**13:
            raise ValueError("Saldo mínimo antes de vender fora da faixa permitida.")
        if not 0 <= ms_min_pct <= 95:
            raise ValueError("Percentual mínimo de mercado deve ficar entre 0% e 95%.")
        if not 1 <= ms_max_24h <= 20:
            raise ValueError("Limite diário de trocas de modelo deve ficar entre 1 e 20.")

        sell_model = str(ms_in.get("sell_model", "") or "").strip()[:80]
        buy_model = str(ms_in.get("buy_model", defaults["model_swap"]["buy_model"]) or "").strip()[:80]
        ms_enabled = bool(ms_in.get("enabled", False))
        if ms_enabled and not sell_model:
            raise ValueError("Escolha qual modelo de aeronave vender antes de ativar a troca de modelo.")
        if sell_model and buy_model and sell_model.casefold() == buy_model.casefold():
            raise ValueError("O modelo a vender não pode ser igual ao modelo substituto.")

        return {
            "schema_version": 1,
            "hangar_buy": {
                "enabled": bool(hb_in.get("enabled", False)),
                "only_when_full": bool(hb_in.get("only_when_full", True)),
                "amount": hb_amount,
                "max_price_usd": hb_max_price,
                "min_cash_reserve_usd": hb_reserve,
                "max_buys_per_24h": hb_max_24h,
                "notify_telegram": bool(hb_in.get("notify_telegram", True)),
            },
            "model_swap": {
                "enabled": ms_enabled,
                "sell_model": sell_model,
                "buy_model": buy_model,
                "min_cash_before_sell_usd": ms_min_cash,
                "min_market_pct": ms_min_pct,
                "only_when_hangar_full": bool(ms_in.get("only_when_hangar_full", True)),
                "max_swaps_per_24h": ms_max_24h,
                "notify_telegram": bool(ms_in.get("notify_telegram", True)),
            },
            "updated_at": payload.get("updated_at"),
        }

    def load_plan(self) -> dict[str, Any]:
        with _LOCK:
            try:
                raw = json.loads(self.plan_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return self.default_plan()
        if not isinstance(raw, dict):
            return self.default_plan()
        try:
            return self.validate_plan(raw)
        except ValueError:
            return self.default_plan()

    def save_plan(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        plan = self.validate_plan(payload)
        plan["updated_at"] = time.time()
        with _LOCK:
            paths.write_atomic(
                self.plan_path,
                json.dumps(plan, ensure_ascii=False, allow_nan=False, indent=2),
                private=True,
            )
        return plan

    def load_state(self) -> dict[str, Any]:
        with _LOCK:
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}
        if not isinstance(raw, dict):
            raw = {}
        return {
            "schema_version": 1,
            "hangar_history": raw.get("hangar_history") if isinstance(raw.get("hangar_history"), list) else [],
            "swap_history": raw.get("swap_history") if isinstance(raw.get("swap_history"), list) else [],
            "last_hangar_status": raw.get("last_hangar_status"),
            "last_swap_status": raw.get("last_swap_status"),
        }

    def save_state(self, state: Mapping[str, Any]) -> dict[str, Any]:
        out = {
            "schema_version": 1,
            "hangar_history": list(state.get("hangar_history") or [])[-_MAX_HISTORY:],
            "swap_history": list(state.get("swap_history") or [])[-_MAX_HISTORY:],
            "last_hangar_status": state.get("last_hangar_status"),
            "last_swap_status": state.get("last_swap_status"),
        }
        with _LOCK:
            paths.write_atomic(
                self.state_path,
                json.dumps(out, ensure_ascii=False, allow_nan=False, indent=2),
                private=True,
            )
        return out


def _recent_count(history: list[dict[str, Any]], window_sec: float = 86400.0, *, now: float | None = None) -> int:
    ts = time.time() if now is None else float(now)
    return sum(
        1 for item in history
        if isinstance(item, dict) and isinstance(item.get("at"), (int, float)) and ts - float(item["at"]) <= window_sec
    )


def _fleet_models_summary() -> list[dict[str, Any]]:
    """Summarize active fleet counts and avg 24h margin per aircraft model from RouteRegistry."""
    snap = RouteRegistry().snapshot()
    rels = snap.get("current_relations") or snap.get("relations") or []
    grouped: dict[str, dict[str, Any]] = {}
    for rel in rels:
        if not isinstance(rel, dict):
            continue
        model = str(rel.get("model") or "").strip()
        if not model:
            continue
        entry = grouped.setdefault(model, {"model": model, "count": 0, "margins": []})
        entry["count"] += 1
        last24 = rel.get("last_24h") if isinstance(rel.get("last_24h"), dict) else {}
        margin = last24.get("estimated_operating_margin")
        if isinstance(margin, (int, float)):
            entry["margins"].append(float(margin))
    out = []
    for item in grouped.values():
        ms = item["margins"]
        out.append({
            "model": item["model"],
            "count": item["count"],
            "avg_margin_24h_usd": round(sum(ms) / len(ms), 2) if ms else None,
        })
    out.sort(key=lambda r: (r["avg_margin_24h_usd"] if r["avg_margin_24h_usd"] is not None else 1e15, -r["count"]))
    return out


def _read_last_hangar_observation() -> dict[str, Any] | None:
    obs_path = paths.current().data / "fleet_commitment_observations.json"
    try:
        raw = json.loads(obs_path.read_text(encoding="utf-8"))
        hangar = raw.get("passenger_hangar") if isinstance(raw, dict) else None
        return hangar if isinstance(hangar, dict) else None
    except (OSError, ValueError):
        return None


def build_fleet_automation_report(
    store: FleetAutomationStore | None = None,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Build JSON payload for GET /api/fleet/automation."""
    ts = time.time() if now is None else float(now)
    st = store or FleetAutomationStore()
    plan = st.load_plan()
    state = st.load_state()
    hangar_obs = _read_last_hangar_observation()
    return {
        "plan": plan,
        "hangar_observation": hangar_obs,
        "fleet_models": _fleet_models_summary(),
        "hangar_buys_24h": _recent_count(state["hangar_history"], now=ts),
        "model_swaps_24h": _recent_count(state["swap_history"], now=ts),
        "last_hangar_status": state.get("last_hangar_status"),
        "last_swap_status": state.get("last_swap_status"),
        "hangar_history": list(reversed(state["hangar_history"]))[:20],
        "swap_history": list(reversed(state["swap_history"]))[:20],
    }


def evaluate_hangar_buy_readiness(
    hb_plan: Mapping[str, Any],
    *,
    hangar_free: int | None,
    quote_price_usd: int | None,
    free_cash_usd: int | None,
    buys_24h: int,
) -> tuple[bool, str]:
    """Pure decision guard for automatic PAX hangar expansion."""
    if not hb_plan.get("enabled"):
        return False, "desligado"
    if buys_24h >= int(hb_plan.get("max_buys_per_24h") or 1):
        return False, "limite_24h_atingido"
    if hb_plan.get("only_when_full", True) and (hangar_free is None or hangar_free > 0):
        return False, "hangar_ainda_tem_vaga"
    if type(quote_price_usd) is not int or quote_price_usd <= 0:
        return False, "preco_hangar_indisponivel"
    if quote_price_usd > int(hb_plan.get("max_price_usd") or 0):
        return False, "preco_acima_do_teto"
    reserve = int(hb_plan.get("min_cash_reserve_usd") or 0)
    if type(free_cash_usd) is not int or free_cash_usd - quote_price_usd < reserve:
        return False, "caixa_insuficiente"
    return True, "pronto"


def select_swap_candidate(
    relations: list[dict[str, Any]],
    sell_model: str,
) -> list[dict[str, Any]]:
    """Return active fleet aircraft matching ``sell_model``, sorted lowest-margin first."""
    target = sell_model.strip().casefold()
    if not target:
        return []
    matches: list[dict[str, Any]] = []
    for rel in relations:
        if not isinstance(rel, dict):
            continue
        model = str(rel.get("model") or "").strip()
        aid = str(rel.get("aircraft_id") or "").strip()
        if model.casefold() != target or not aid.isdecimal():
            continue
        last24 = rel.get("last_24h") if isinstance(rel.get("last_24h"), dict) else {}
        margin = last24.get("estimated_operating_margin")
        matches.append({
            "aircraft_id": aid,
            "registration": str(rel.get("registration") or aid),
            "model": model,
            "route": str(rel.get("route_key") or ""),
            "margin_24h": float(margin) if isinstance(margin, (int, float)) else 0.0,
        })
    matches.sort(key=lambda r: (r["margin_24h"], int(r["aircraft_id"])))
    return matches


def run_fleet_automation_cycle(
    bot,
    *,
    store: FleetAutomationStore | None = None,
) -> dict[str, Any]:
    """Run opt-in Model Swap and PAX Hangar Buy checks before G4 aircraft purchase."""
    if getattr(bot, "stopping", False) or getattr(bot, "_observation_only", False):
        return {"status": "skipped"}

    st = store or FleetAutomationStore()
    plan = st.load_plan()
    state = st.load_state()
    hb = plan["hangar_buy"]
    ms = plan["model_swap"]
    if not hb["enabled"] and not ms["enabled"]:
        return {"status": "disabled"}

    now = time.time()
    result: dict[str, Any] = {"status": "ok", "hangar": None, "swap": None}

    # Resolve conservative cash + hangar free slots
    from maintenance_ledger import MaintenanceLedger

    gross_cash = bot.read_money() if hasattr(bot, "read_money") else None
    if type(gross_cash) is not int:
        stats = bot.stats() if hasattr(bot, "stats") else None
        gross_cash = getattr(stats, "money", None)
    maint_open = sum(
        int(item.get("cost_usd") or 0)
        for item in MaintenanceLedger().entries()
        if isinstance(item, dict) and not item.get("settled")
    )
    free_cash = (gross_cash - maint_open) if type(gross_cash) is int else None
    hangar_obs = _read_last_hangar_observation() or {}
    hangar_free = hangar_obs.get("free") if type(hangar_obs.get("free")) is int else None

    # --- 1. Model Swap (Sell X -> Free slot -> G4 buys Y in same cycle) ---
    if ms["enabled"]:
        swaps_24h = _recent_count(state["swap_history"], now=now)
        swap_outcome = _run_model_swap(
            bot, ms, state=state, free_cash=free_cash, hangar_free=hangar_free, swaps_24h=swaps_24h,
        )
        state["last_swap_status"] = {"at": time.time(), **swap_outcome}
        result["swap"] = swap_outcome
        if swap_outcome.get("state") == "sold":
            hangar_free = (hangar_free or 0) + 1
            if type(free_cash) is int and isinstance(swap_outcome.get("resale_usd"), int):
                free_cash += swap_outcome["resale_usd"]

    # --- 2. Auto-Buy PAX Hangar Slot ---
    if hb["enabled"]:
        buys_24h = _recent_count(state["hangar_history"], now=now)
        hangar_outcome = _run_hangar_buy(
            bot, hb, state=state, free_cash=free_cash, hangar_free=hangar_free, buys_24h=buys_24h,
        )
        state["last_hangar_status"] = {"at": time.time(), **hangar_outcome}
        result["hangar"] = hangar_outcome

    st.save_state(state)
    return result


def _run_model_swap(
    bot,
    ms: Mapping[str, Any],
    *,
    state: dict[str, Any],
    free_cash: int | None,
    hangar_free: int | None,
    swaps_24h: int,
) -> dict[str, Any]:
    if swaps_24h >= int(ms["max_swaps_per_24h"]):
        return {"state": "blocked", "reason": "limite_24h_atingido"}
    if ms.get("only_when_hangar_full", True) and (hangar_free is None or hangar_free > 0):
        return {"state": "idle", "reason": "hangar_ainda_tem_vaga"}
    min_cash = int(ms["min_cash_before_sell_usd"])
    if type(free_cash) is not int or free_cash < min_cash:
        return {"state": "blocked", "reason": "saldo_abaixo_do_minimo"}

    snap = RouteRegistry().snapshot()
    rels = snap.get("current_relations") or snap.get("relations") or []
    candidates = select_swap_candidate(rels, str(ms["sell_model"]))
    if not candidates:
        return {"state": "idle", "reason": "nenhuma_aeronave_do_modelo_na_frota"}

    min_pct = int(ms["min_market_pct"])
    try:
        bot.open_popup("routes_main.php", "Routes", "nav_routes")
        for cand in candidates[:10]:
            if getattr(bot, "stopping", False):
                return {"state": "skipped", "reason": "stopping"}
            aid = cand["aircraft_id"]
            reg = cand["registration"]
            bot.ajax(f"fleet_details.php?id={aid}", "detailsAction")
            trigger = bot.js(READ_SELL_TRIGGER_JS, aid)
            if not isinstance(trigger, dict) or not trigger.get("available"):
                continue  # Aircraft in flight or maintenance; check next landed candidate
            if not bot.js(CLICK_SELL_PANEL_JS, aid):
                continue
            bot.pause(0.8, 1.2)
            quote = parse_sell_quote(bot.js(READ_SELL_QUOTE_JS, aid))
            if quote is None or not quote["has_confirm_button"]:
                continue
            if quote["market_pct"] is not None and quote["market_pct"] < min_pct:
                log.info(
                    "[TROCA DE MODELO] %s (%s): mercado %d%% abaixo do mínimo %d%%; pulando.",
                    reg, cand["model"], quote["market_pct"], min_pct,
                )
                continue
            if getattr(bot, "dry_run", False):
                log.info(
                    "[SIMULAÇÃO] Venderia %s (%s · %s) por US$ %s (mercado %s%%) para comprar %s.",
                    reg, cand["model"], cand["route"],
                    f"{quote['resale_usd']:,}".replace(",", "."),
                    quote["market_pct"], ms["buy_model"],
                )
                return {
                    "state": "dry_run", "aircraft_id": aid, "registration": reg,
                    "sell_model": cand["model"], "buy_model": ms["buy_model"],
                    "resale_usd": quote["resale_usd"], "market_pct": quote["market_pct"],
                }

            before_cash = bot.read_money()
            if not bot.js(CLICK_SELL_CONFIRM_JS, aid):
                continue
            bot.pause(1.2, 1.8)
            after_cash = bot.read_money()
            entry = {
                "at": time.time(),
                "aircraft_id": aid,
                "registration": reg,
                "sell_model": cand["model"],
                "buy_model": ms["buy_model"],
                "route": cand["route"],
                "resale_usd": quote["resale_usd"],
                "market_pct": quote["market_pct"],
                "cash_before": before_cash,
                "cash_after": after_cash,
            }
            state.setdefault("swap_history", []).append(entry)
            # Align goal_model with buy_model so G4 buys the requested replacement next
            if ms.get("buy_model") and hasattr(bot, "config"):
                cur_goal = (bot.config.get("settings", "goal_model", "") or "").strip()
                if cur_goal.casefold() != str(ms["buy_model"]).strip().casefold():
                    bot.config.set("settings", "goal_model", str(ms["buy_model"]).strip())
                    bot.config.save()
            log.info(
                "[TROCA DE MODELO] Aeronave vendida: %s (%s · %s) por US$ %s (%s%% mercado) · "
                "Vaga liberada para comprar %s.",
                reg, cand["model"], cand["route"],
                f"{quote['resale_usd']:,}".replace(",", "."),
                quote["market_pct"], ms["buy_model"],
            )
            if ms.get("notify_telegram") and callable(getattr(bot, "notify", None)):
                bot.notify(
                    f"🔄 <b>Troca de Modelo — Aeronave vendida</b>\n"
                    f"<b>{esc(cand['model'])}</b> (<code>{esc(reg)}</code>) · Rota: {esc(cand['route'])}\n"
                    f"Revenda: <b>US$ {quote['resale_usd']:,}</b> ({quote['market_pct'] or '?'}% mercado)\n"
                    f"Vaga aberta para comprar <b>{esc(str(ms['buy_model']))}</b>.".replace(",", "."),
                    category="aircraft",
                )
            # Refresh hangar/commitment observation so G4 immediately sees the freed slot
            try:
                from fleet_commitment_observations import collect_fleet_commitment_observations
                bot.close_popup(quiet=True)
                collect_fleet_commitment_observations(bot)
            except Exception:  # noqa: BLE001
                pass
            return {"state": "sold", **entry}
        return {"state": "idle", "reason": "nenhuma_aeronave_pousada_elegivel"}
    except (TimeoutException, WebDriverException) as exc:
        log.warning("[TROCA DE MODELO] Erro ao consultar venda (%s).", exc.__class__.__name__)
        return {"state": "error", "reason": exc.__class__.__name__}
    finally:
        bot.close_popup(quiet=True)


def _run_hangar_buy(
    bot,
    hb: Mapping[str, Any],
    *,
    state: dict[str, Any],
    free_cash: int | None,
    hangar_free: int | None,
    buys_24h: int,
) -> dict[str, Any]:
    if buys_24h >= int(hb["max_buys_per_24h"]):
        return {"state": "blocked", "reason": "limite_24h_atingido"}
    if hb.get("only_when_full", True) and (hangar_free is None or hangar_free > 0):
        return {"state": "idle", "reason": "hangar_ainda_tem_vaga"}

    amount = int(hb["amount"])
    try:
        bot.open_popup("maintenance_main.php", "Maintenance", "nav_maintenance")
        bot.ajax("hangars.php?type=pax", "maintAction")
        bot.pause(0.5, 0.9)
        live = bot.js(PASSENGER_HANGAR_JS)
        if not isinstance(live, dict):
            return {"state": "unavailable", "reason": "leitura_hangar_indisponivel"}
        live_free = live.get("free") if type(live.get("free")) is int else hangar_free
        quotes = live.get("quotes") if isinstance(live.get("quotes"), dict) else {}
        quote = quotes.get(str(amount)) or quotes.get(amount)
        price_usd = int(quote["cost"]) if isinstance(quote, dict) and type(quote.get("cost")) is int else None
        ok, reason = evaluate_hangar_buy_readiness(
            hb,
            hangar_free=live_free,
            quote_price_usd=price_usd,
            free_cash_usd=free_cash,
            buys_24h=buys_24h,
        )
        if not ok:
            return {"state": "blocked", "reason": reason, "quote_price_usd": price_usd, "hangar_free": live_free}
        assert price_usd is not None
        if getattr(bot, "dry_run", False):
            log.info(
                "[SIMULAÇÃO] Compraria +%d vaga(s) de hangar PAX por US$ %s.",
                amount, f"{price_usd:,}".replace(",", "."),
            )
            return {"state": "dry_run", "amount": amount, "price_usd": price_usd}

        before_cash = bot.read_money()
        click_res = bot.js(CLICK_HANGAR_UPGRADE_JS, amount)
        if not isinstance(click_res, dict) or not click_res.get("ok"):
            return {"state": "error", "reason": str((click_res or {}).get("reason") or "click_failed")}
        bot.pause(1.2, 1.8)
        after_cash = bot.read_money()
        entry = {
            "at": time.time(),
            "amount": amount,
            "price_usd": price_usd,
            "cash_before": before_cash,
            "cash_after": after_cash,
        }
        state.setdefault("hangar_history", []).append(entry)
        log.info(
            "[HANGAR PAX] Comprada expansão +%d vaga(s) por US$ %s (caixa: %s → %s).",
            amount, f"{price_usd:,}".replace(",", "."), before_cash, after_cash,
        )
        if hb.get("notify_telegram") and callable(getattr(bot, "notify", None)):
            bot.notify(
                f"🏗️ <b>Hangar PAX ampliado automaticamente</b>\n"
                f"Capacidade: <b>+{amount} vaga(s)</b> · Custo: <b>US$ {price_usd:,}</b>".replace(",", "."),
                category="aircraft",
            )
        return {"state": "purchased", **entry}
    except (TimeoutException, WebDriverException) as exc:
        log.warning("[HANGAR PAX] Erro ao consultar/comprar hangar (%s).", exc.__class__.__name__)
        return {"state": "error", "reason": exc.__class__.__name__}
    finally:
        bot.close_popup(quiet=True)
