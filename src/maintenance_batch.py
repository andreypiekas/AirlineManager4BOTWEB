"""Synchronized bulk maintenance & A-check waves ("Parada Geral").

AM4 has a long-standing UI bug where having aircraft sitting in Pending
maintenance hides Page 1 of Fleet -> Routes. Running scattered 1-by-1
repairs and A-checks keeps Pending non-zero all day.

This module lets the operator (manually on demand OR automatically in waves):
  1. Schedule repair, A-check, or both across the entire fleet (or only
     aircraft above configured thresholds) at the same time.
  2. Optionally hold departures ("Parada Geral") while remaining aircraft
     return to their hubs, letting ONLY away-from-base target aircraft fly
     their return leg home so no plane deadlocks at an outstation, then
     automatically resuming normal departures once the wave finishes or hits
     its safety timeout.
  3. Suppress scattered 1-by-1 repairs/A-checks between automatic waves.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import paths
from helpers import fmt
from notify import esc

if TYPE_CHECKING:
    from bot import Bot
    from maintenance import Aircraft

log = logging.getLogger("am4bot.mant")

FILENAME = "maintenance_batch.json"
_LOCK = threading.RLock()

VALID_MODES = ("repair", "check", "both")
VALID_SCOPES = ("all", "thresholds")
ACTIVE_STATUSES = ("queued", "running", "waiting_for_base")

DEFAULT_PLAN: dict[str, Any] = {
    "auto_wave_enabled": False,
    "auto_wave_mode": "both",
    "auto_wave_scope": "thresholds",
    "auto_wave_hold_departures": True,
    "auto_wave_min_aircraft": 10,
    "auto_wave_max_hold_minutes": 180,
    "suppress_scattered": True,
    "notify_telegram": True,
}


def _mode_label(mode: str) -> str:
    return {
        "repair": "Reparo",
        "check": "A-check",
        "both": "Reparo + A-check",
    }.get(mode, mode)


def _scope_label(scope: str) -> str:
    return "toda a frota" if scope == "all" else "acima dos limites"


def _clamp_int(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        num = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def normalize_plan(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    src = raw if isinstance(raw, Mapping) else {}
    mode = str(src.get("auto_wave_mode", DEFAULT_PLAN["auto_wave_mode"]) or "both").strip().lower()
    if mode not in VALID_MODES:
        mode = DEFAULT_PLAN["auto_wave_mode"]
    scope = str(src.get("auto_wave_scope", DEFAULT_PLAN["auto_wave_scope"]) or "thresholds").strip().lower()
    if scope not in VALID_SCOPES:
        scope = DEFAULT_PLAN["auto_wave_scope"]
    return {
        "auto_wave_enabled": bool(src.get("auto_wave_enabled", DEFAULT_PLAN["auto_wave_enabled"])),
        "auto_wave_mode": mode,
        "auto_wave_scope": scope,
        "auto_wave_hold_departures": bool(
            src.get("auto_wave_hold_departures", DEFAULT_PLAN["auto_wave_hold_departures"])
        ),
        "auto_wave_min_aircraft": _clamp_int(
            src.get("auto_wave_min_aircraft"), DEFAULT_PLAN["auto_wave_min_aircraft"], 1, 500
        ),
        "auto_wave_max_hold_minutes": _clamp_int(
            src.get("auto_wave_max_hold_minutes"), DEFAULT_PLAN["auto_wave_max_hold_minutes"], 15, 720
        ),
        "suppress_scattered": bool(src.get("suppress_scattered", DEFAULT_PLAN["suppress_scattered"])),
        "notify_telegram": bool(src.get("notify_telegram", DEFAULT_PLAN["notify_telegram"])),
    }


class MaintenanceBatchStore:
    """Thread-safe atomic per-profile store for batch maintenance waves."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else paths.current().data / FILENAME

    def _load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        if not isinstance(raw, dict):
            raw = {}
        plan = normalize_plan(raw.get("plan"))
        active = raw.get("active_wave")
        if not isinstance(active, dict) or active.get("status") not in ACTIVE_STATUSES:
            active = None
        history = raw.get("history")
        if not isinstance(history, list):
            history = []
        return {
            "schema_version": 1,
            "profile_id": paths.current().label,
            "plan": plan,
            "active_wave": active,
            "history": [dict(h) for h in history if isinstance(h, dict)][-20:],
        }

    def _save(self, data: dict[str, Any]) -> None:
        payload = {
            "schema_version": 1,
            "profile_id": paths.current().label,
            "updated_at": time.time(),
            "plan": normalize_plan(data.get("plan")),
            "active_wave": data.get("active_wave"),
            "history": list(data.get("history") or [])[-20:],
        }
        paths.write_atomic(
            self.path,
            json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2),
            private=True,
        )

    def plan(self) -> dict[str, Any]:
        with _LOCK:
            return dict(self._load()["plan"])

    def save_plan(self, updates: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(updates, Mapping):
            raise ValueError("Payload inválido para configuração de manutenção em massa.")
        if "auto_wave_mode" in updates and str(updates["auto_wave_mode"]).strip().lower() not in VALID_MODES:
            raise ValueError("Modo de manutenção inválido (use repair, check ou both).")
        if "auto_wave_scope" in updates and str(updates["auto_wave_scope"]).strip().lower() not in VALID_SCOPES:
            raise ValueError("Escopo inválido (use all ou thresholds).")
        with _LOCK:
            data = self._load()
            merged = {**data["plan"], **dict(updates)}
            data["plan"] = normalize_plan(merged)
            self._save(data)
            return dict(data["plan"])

    def active_wave(self) -> dict[str, Any] | None:
        with _LOCK:
            wave = self._load().get("active_wave")
            return dict(wave) if isinstance(wave, dict) else None

    def has_active_wave(self) -> bool:
        return self.active_wave() is not None

    def should_suppress_scattered(self) -> bool:
        with _LOCK:
            data = self._load()
            if data.get("active_wave") is not None:
                return True
            plan = data["plan"]
            return bool(plan["auto_wave_enabled"] and plan["suppress_scattered"])

    def active_departure_hold(self, *, now: float | None = None) -> dict[str, Any] | None:
        ts = time.time() if now is None else float(now)
        with _LOCK:
            data = self._load()
            wave = data.get("active_wave")
            if not isinstance(wave, dict) or not wave.get("hold_departures"):
                return None
            max_sec = max(15, int(wave.get("max_hold_minutes") or 180)) * 60
            started = float(wave.get("started_at") or ts)
            if ts - started >= max_sec:
                return None
            return dict(wave)

    def start_wave(
        self,
        *,
        mode: str = "both",
        scope: str = "all",
        hold_departures: bool = True,
        max_hold_minutes: int | None = None,
        source: str = "manual",
        now: float | None = None,
    ) -> dict[str, Any]:
        mode_clean = str(mode or "both").strip().lower()
        scope_clean = str(scope or "all").strip().lower()
        if mode_clean not in VALID_MODES:
            raise ValueError("Modo de manutenção inválido (use repair, check ou both).")
        if scope_clean not in VALID_SCOPES:
            raise ValueError("Escopo inválido (use all ou thresholds).")
        ts = time.time() if now is None else float(now)
        with _LOCK:
            data = self._load()
            if data.get("active_wave") is not None:
                if source == "manual":
                    raise ValueError("Já existe uma onda de manutenção em andamento. Cancele-a antes de iniciar outra.")
                return dict(data["active_wave"])
            default_hold = int(data["plan"]["auto_wave_max_hold_minutes"])
            hold_min = _clamp_int(max_hold_minutes, default_hold, 15, 720)
            wave: dict[str, Any] = {
                "wave_id": uuid4().hex[:12],
                "source": "auto" if source == "auto" else "manual",
                "mode": mode_clean,
                "scope": scope_clean,
                "hold_departures": bool(hold_departures),
                "max_hold_minutes": hold_min,
                "started_at": ts,
                "updated_at": ts,
                "finished_at": None,
                "cycles_run": 0,
                "repaired_ids": [],
                "checked_ids": [],
                "skipped_unavailable_ids": [],
                "pending_away_ids": [],
                "budget_limited": False,
                "timeout_reached": False,
                "total_targets": 0,
                "repaired_count": 0,
                "checked_count": 0,
                "total_cost_usd": 0,
                "status": "queued",
                "summary": (
                    f"Onda agendada ({_mode_label(mode_clean)} · {_scope_label(scope_clean)}) — "
                    "aguardando início do próximo ciclo."
                ),
            }
            data["active_wave"] = wave
            self._save(data)
            return dict(wave)

    def update_wave(self, wave: Mapping[str, Any]) -> dict[str, Any]:
        with _LOCK:
            data = self._load()
            updated = dict(wave)
            updated["updated_at"] = time.time()
            data["active_wave"] = updated
            self._save(data)
            return updated

    def complete_wave(
        self,
        wave: Mapping[str, Any],
        *,
        status: str = "completed",
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = time.time() if now is None else float(now)
        with _LOCK:
            data = self._load()
            finished = dict(wave)
            finished["status"] = status
            finished["updated_at"] = ts
            finished["finished_at"] = ts
            finished["pending_away_ids"] = []
            data["active_wave"] = None
            history = list(data.get("history") or [])
            history.append(finished)
            data["history"] = history[-20:]
            self._save(data)
            return finished

    def cancel_wave(self, *, reason: str = "Cancelada pelo operador.", now: float | None = None) -> dict[str, Any] | None:
        ts = time.time() if now is None else float(now)
        with _LOCK:
            data = self._load()
            wave = data.get("active_wave")
            if not isinstance(wave, dict):
                return None
            wave = dict(wave)
            wave["summary"] = reason
            return self.complete_wave(wave, status="cancelled", now=ts)

    def report(
        self,
        *,
        fleet: Sequence[Any] | None = None,
        repair_wear_pct: int = 50,
        check_hours_min: int = 10,
    ) -> dict[str, Any]:
        with _LOCK:
            data = self._load()
        summary: dict[str, Any] = {
            "fleet_total": 0,
            "at_base": 0,
            "away_from_base": 0,
            "any_wear": 0,
            "above_repair_threshold": 0,
            "below_check_threshold": 0,
            "repair_wear_pct": int(repair_wear_pct),
            "check_hours_min": int(check_hours_min),
            "cached": False,
        }
        if fleet:
            rows = list(fleet)
            summary["cached"] = True
            summary["fleet_total"] = len(rows)
            summary["at_base"] = sum(1 for a in rows if getattr(a, "at_base", False))
            summary["away_from_base"] = len(rows) - summary["at_base"]
            summary["any_wear"] = sum(1 for a in rows if float(getattr(a, "wear", 0.0) or 0.0) > 0.0)
            summary["above_repair_threshold"] = sum(
                1 for a in rows if float(getattr(a, "wear", 0.0) or 0.0) >= repair_wear_pct
            )
            summary["below_check_threshold"] = sum(
                1 for a in rows if int(getattr(a, "hours_to_check", 999) or 999) <= check_hours_min
            )
        return {
            "plan": data["plan"],
            "active_wave": data["active_wave"],
            "history": list(reversed(data["history"])),
            "fleet_summary": summary,
        }


def _select_wave_targets(
    fleet: Sequence["Aircraft"],
    wave: Mapping[str, Any],
    *,
    repair_wear_pct: int,
    check_hours_min: int,
) -> tuple[list["Aircraft"], list["Aircraft"]]:
    """Split remaining target aircraft into A-check targets and repair-only targets.

    In AM4 an A-check also resets wear to 0%, so aircraft scheduled for A-check
    are excluded from redundant repair in the same wave.
    """
    mode = str(wave.get("mode") or "both")
    scope = str(wave.get("scope") or "thresholds")
    repaired = set(str(x) for x in (wave.get("repaired_ids") or ()))
    checked = set(str(x) for x in (wave.get("checked_ids") or ()))
    skipped = set(str(x) for x in (wave.get("skipped_unavailable_ids") or ()))

    want_check: list["Aircraft"] = []
    check_ids: set[str] = set()
    if mode in ("check", "both"):
        for ac in sorted(fleet, key=lambda a: (a.hours_to_check, -a.wear)):
            if ac.id in checked or ac.id in skipped:
                continue
            if scope == "all" or ac.hours_to_check <= check_hours_min:
                want_check.append(ac)
                check_ids.add(ac.id)

    want_repair: list["Aircraft"] = []
    if mode in ("repair", "both"):
        for ac in sorted(fleet, key=lambda a: -a.wear):
            if ac.id in repaired or ac.id in skipped or ac.id in check_ids:
                continue
            if scope == "all":
                if ac.wear > 0.0:
                    want_repair.append(ac)
            elif ac.wear >= repair_wear_pct:
                want_repair.append(ac)

    return want_check, want_repair


def maybe_trigger_auto_wave(
    bot: "Bot",
    fleet: Sequence["Aircraft"],
    *,
    store: MaintenanceBatchStore | None = None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Start an automatic batch maintenance wave when fleet wear/checks hit trigger."""
    st = store or MaintenanceBatchStore()
    plan = st.plan()
    if not plan["auto_wave_enabled"] or st.has_active_wave() or not fleet:
        return None
    repair_at = bot.config.get_int("settings", "repair_wear_pct", 40)
    check_at = bot.config.get_int("settings", "check_hours_min", 20)
    mode = plan["auto_wave_mode"]

    due_ids: set[str] = set()
    critical_ids: set[str] = set()
    critical_wear = max(repair_at + 20, 75)
    for ac in fleet:
        if mode in ("repair", "both") and ac.wear >= repair_at:
            due_ids.add(ac.id)
            if ac.wear >= critical_wear:
                critical_ids.add(ac.id)
        if mode in ("check", "both") and ac.hours_to_check <= check_at:
            due_ids.add(ac.id)
            if ac.hours_to_check <= 0:
                critical_ids.add(ac.id)

    min_ac = int(plan["auto_wave_min_aircraft"])
    if len(due_ids) < min_ac and not critical_ids:
        if due_ids and plan["suppress_scattered"]:
            log.info(
                "Manutenção em massa (automática): %d/%d aeronaves acima do limite "
                "(aguardando lote para evitar bug da 1ª tela do Fleet).",
                len(due_ids), min_ac,
            )
        return None

    reason = (
        f"{len(critical_ids)} aeronave(s) em nível crítico"
        if critical_ids and len(due_ids) < min_ac
        else f"{len(due_ids)} aeronave(s) acima do limite (mín. {min_ac})"
    )
    wave = st.start_wave(
        mode=mode,
        scope=plan["auto_wave_scope"],
        hold_departures=plan["auto_wave_hold_departures"],
        max_hold_minutes=plan["auto_wave_max_hold_minutes"],
        source="auto",
        now=now,
    )
    log.info(
        "Manutenção em massa iniciada automaticamente (%s · %s · %s · Parada Geral=%s).",
        _mode_label(mode), _scope_label(plan["auto_wave_scope"]), reason,
        "SIM" if plan["auto_wave_hold_departures"] else "NÃO",
    )
    if plan["notify_telegram"]:
        bot.notify(
            f"🔧 <b>Onda de manutenção iniciada</b> ({esc(_mode_label(mode))} · {esc(_scope_label(plan['auto_wave_scope']))})\n"
            f"Gatilho: {esc(reason)} | Parada geral: <b>{'ATIVA' if plan['auto_wave_hold_departures'] else 'DESLIGADA'}</b>.",
            category="maintenance",
        )
    return wave


def execute_maintenance_wave(
    bot: "Bot",
    fleet: Sequence["Aircraft"],
    *,
    store: MaintenanceBatchStore | None = None,
    plan_fn=None,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Process one cycle of the active synchronized maintenance wave inside maintenance_main.php."""
    from maintenance import plan_with_cost

    st = store or MaintenanceBatchStore()
    wave = st.active_wave()
    if wave is None:
        return None

    ts = time.time() if now is None else float(now)
    executor = plan_fn or plan_with_cost
    repair_at = bot.config.get_int("settings", "repair_wear_pct", 40)
    check_at = bot.config.get_int("settings", "check_hours_min", 20)

    repaired = set(str(x) for x in (wave.get("repaired_ids") or ()))
    checked = set(str(x) for x in (wave.get("checked_ids") or ()))
    skipped = set(str(x) for x in (wave.get("skipped_unavailable_ids") or ()))
    total_cost = int(wave.get("total_cost_usd") or 0)

    want_check, want_repair = _select_wave_targets(
        fleet, wave, repair_wear_pct=repair_at, check_hours_min=check_at,
    )
    total_targets = max(
        int(wave.get("total_targets") or 0),
        len(repaired | checked) + len(want_check) + len(want_repair),
    )

    pending_away: set[str] = set()
    budget_stopped = False
    cycle_repaired = 0
    cycle_checked = 0

    for ac in want_check:
        if bot.stopping:
            break
        if not ac.at_base:
            pending_away.add(ac.id)
            continue
        if budget_stopped:
            continue
        ok, cost, status = executor(bot, ac, "check")
        if ok:
            checked.add(ac.id)
            if wave.get("mode") == "both":
                repaired.add(ac.id)
            total_cost += int(cost or 0)
            cycle_checked += 1
        elif status == "away_from_base":
            pending_away.add(ac.id)
        elif status == "budget":
            budget_stopped = True
        elif status in ("clean", "unavailable"):
            skipped.add(ac.id)

    for ac in want_repair:
        if bot.stopping:
            break
        if ac.id in repaired or ac.id in checked:
            continue
        if not ac.at_base:
            pending_away.add(ac.id)
            continue
        if budget_stopped:
            continue
        ok, cost, status = executor(bot, ac, "repair")
        if ok:
            repaired.add(ac.id)
            total_cost += int(cost or 0)
            cycle_repaired += 1
        elif status == "away_from_base":
            pending_away.add(ac.id)
        elif status == "budget":
            budget_stopped = True
        elif status == "clean":
            repaired.add(ac.id)
        elif status == "unavailable":
            skipped.add(ac.id)

    wave["repaired_ids"] = sorted(repaired)
    wave["checked_ids"] = sorted(checked)
    wave["skipped_unavailable_ids"] = sorted(skipped)
    wave["pending_away_ids"] = sorted(pending_away)
    wave["repaired_count"] = len(repaired)
    wave["checked_count"] = len(checked)
    wave["total_targets"] = total_targets
    wave["total_cost_usd"] = total_cost
    wave["cycles_run"] = int(wave.get("cycles_run") or 0) + 1
    wave["budget_limited"] = bool(budget_stopped)

    elapsed_min = max(0.0, (ts - float(wave.get("started_at") or ts)) / 60.0)
    max_hold = max(15, int(wave.get("max_hold_minutes") or 180))
    timed_out = elapsed_min >= max_hold
    cfg_plan = st.plan()

    if bot.stopping:
        wave["status"] = "waiting_for_base"
        wave["summary"] = (
            f"Onda interrompida temporariamente: {len(repaired)} reparo(s), {len(checked)} A-check(s), "
            f"{len(pending_away)} fora da base."
        )
        return st.update_wave(wave)

    if not pending_away or timed_out or (budget_stopped and not pending_away):
        wave["timeout_reached"] = bool(timed_out and pending_away)
        reason_tail = ""
        if wave["timeout_reached"]:
            reason_tail = f" (tempo máx. de {max_hold} min atingido; {len(pending_away)} ainda fora da base — decolagens liberadas)"
        elif budget_stopped:
            reason_tail = " (interrompida por limite de caixa)"
        wave["summary"] = (
            f"Concluída: {len(repaired)} reparo(s), {len(checked)} A-check(s), "
            f"custo US$ {fmt(total_cost)}{reason_tail}."
        )
        finished = st.complete_wave(wave, status="completed", now=ts)
        log.info("Manutenção em massa concluída: %s", finished["summary"])
        if cfg_plan.get("notify_telegram", True):
            bot.notify(
                f"✅ <b>Manutenção em massa concluída</b> ({esc(_mode_label(wave['mode']))})\n"
                f"Reparos: <b>{len(repaired)}</b> | A-checks: <b>{len(checked)}</b> | "
                f"Custo: <b>US$ {esc(fmt(total_cost))}</b>"
                + (f"\n{esc(reason_tail.strip(' ()'))}" if reason_tail else "\nDecolagens normais liberadas."),
                category="maintenance",
            )
        return finished

    wave["status"] = "waiting_for_base"
    wave["summary"] = (
        f"Em andamento (ciclo {wave['cycles_run']}): {len(repaired)} reparo(s), {len(checked)} A-check(s) "
        f"(+{cycle_repaired}R / +{cycle_checked}A agora) · aguardando {len(pending_away)} aeronave(s) fora da base "
        f"({int(elapsed_min)}/{max_hold} min)."
    )
    log.info("Manutenção em massa: %s", wave["summary"])
    return st.update_wave(wave)
