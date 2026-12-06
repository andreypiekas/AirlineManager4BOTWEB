"""Staff Training Points observer and prioritized auto-distributor (Company > Staff > Training).

Reads the native ``staff.php?nav=1`` -> ``#btnTrain`` (``staff_train.php``) screen,
tracks all 25 AM4 training skills across all 5 categories (Management, Operation,
Events, Service, Cargo), respects per-skill cooldowns (such as the 24-hour
``#trainingCountdown`` lock on Hangar Training, skill ID 24), and spends training
points strictly according to the operator's saved plan and priority order.

Opt-in only: disabled by default (``enabled=False``). Never clicks ``Reset training``
or ``Increase account``.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

import paths
from notify import esc

log = logging.getLogger("am4bot.training")

PLAN_FILENAME = "staff_training_plan.json"
STATE_FILENAME = "staff_training_state.json"
_LOCK = threading.RLock()
_READ_REFRESH_IDLE_SECONDS = 1800.0   # 30 min passive refresh when disabled or all targets on cooldown
_READ_REFRESH_ACTIVE_SECONDS = 600.0  # 10 min active refresh when waiting for more TP
_MAX_HISTORY = 100
_COUNTDOWN_RE = re.compile(r"^(\d{1,3}):(\d{2}):(\d{2})$")
_LEVEL_RE = re.compile(r"^(\d+)\s*/\s*(\d+|∞|inf|∞)$", re.I)
_COST_RE = re.compile(r"\((\d+)\)")


@dataclass(frozen=True)
class TrainingSkillSpec:
    skill_id: str
    category: str
    category_label: str
    title: str
    description: str
    max_level: int | None       # None = unlimited (∞)
    point_cost: int
    cooldown_hours: float = 0.0
    requirement: str = ""


TRAINING_CATEGORIES: tuple[dict[str, str], ...] = (
    {"id": "management", "label": "Gestão (Management)", "tab_selector": 'button.t-type-btn[data-type="management"]'},
    {"id": "operation", "label": "Operações (Operation)", "tab_selector": 'button.t-type-btn[data-type="operation"]'},
    {"id": "events", "label": "Eventos (Events)", "tab_selector": 'button.t-type-btn[data-type="events"]'},
    {"id": "service", "label": "Serviços & Hangar (Service)", "tab_selector": 'button.t-type-btn[data-type="service"]'},
    {"id": "cargo", "label": "Carga (Cargo)", "tab_selector": 'button.t-type-btn[data-type="cargo"]'},
)

# Complete catalog of all 25 training nodes verified in AM4 staff_train.php DOM
TRAINING_SKILLS: tuple[TrainingSkillSpec, ...] = (
    # --- Category 1: Management (#train-management) ---
    TrainingSkillSpec("1", "management", "Gestão", "Nível de Gestão (Skill training)",
                      "Aumenta o nível de gestão em +1", 5, 1),
    TrainingSkillSpec("2", "management", "Gestão", "Negociação — Queda de moral em cortes",
                      "Reduz a queda de moral em cortes salariais em 1%", 2, 1),
    TrainingSkillSpec("3", "management", "Gestão", "Negociação — Ganho de moral em aumentos",
                      "Aumenta o ganho de moral em aumentos salariais em 1%", 3, 1),
    TrainingSkillSpec("4", "management", "Gestão", "Moral da Equipe (Staff morale)",
                      "Reduz a queda diária de moral em 1%", 3, 1),
    TrainingSkillSpec("5", "management", "Gestão", "Negociação — Cortes salariais",
                      "Aumenta cortes salariais em 1%", 4, 1),
    TrainingSkillSpec("6", "management", "Gestão", "Negociação — Aumentos salariais",
                      "Reduz aumentos salariais em 1%", 4, 1),

    # --- Category 2: Operation (#train-operation) ---
    TrainingSkillSpec("7", "operation", "Operações", "Nível de Técnico (Skill training)",
                      "Aumenta o nível dos técnicos em +1", 6, 1),
    TrainingSkillSpec("8", "operation", "Operações", "Nível de Piloto (Skill training)",
                      "Aumenta o nível dos pilotos em +1", 5, 1),
    TrainingSkillSpec("9", "operation", "Operações", "Redução de Desgaste (A/C wear)",
                      "Reduz o desgaste das aeronaves em 4%", 5, 1),
    TrainingSkillSpec("10", "operation", "Operações", "Eficiência de Piloto",
                      "Aumenta a eficiência dos pilotos em +1", 5, 1),
    TrainingSkillSpec("11", "operation", "Operações", "Custo de Reparo (Technician)",
                      "Reduz o custo de reparos em 2%", 5, 1),
    TrainingSkillSpec("12", "operation", "Operações", "Consumo de Combustível",
                      "Reduz o consumo de combustível em 1%", 3, 1),
    TrainingSkillSpec("13", "operation", "Operações", "Emissão de CO₂",
                      "Reduz a emissão de CO₂ em 1%", 5, 1),
    TrainingSkillSpec("26", "operation", "Operações", "Capacidade de Combustível (+250.000 lb)",
                      "Aumenta o tanque de combustível em +250.000 lb (ilimitado)", None, 2,
                      requirement="Requer 80 pontos gastos em treinamento"),
    TrainingSkillSpec("27", "operation", "Operações", "Capacidade de CO₂ (+250.000 quotas)",
                      "Aumenta o tanque de CO₂ em +250.000 quotas (ilimitado)", None, 1,
                      requirement="Requer 80 pontos gastos em treinamento"),

    # --- Category 3: Events (#train-events) ---
    TrainingSkillSpec("14", "events", "Eventos", "Gerente de Eventos (Event manager)",
                      "Aumenta a quantidade de eventos em +1", 10, 1),

    # --- Category 4: Service (#train-service) ---
    TrainingSkillSpec("15", "service", "Serviços", "Gerente de Frota (Skill training)",
                      "Treinamento de gerente de frota", 8, 1),
    TrainingSkillSpec("16", "service", "Serviços", "Gerente de Lounge/Catering",
                      "Treinamento de gerente de Lounge/Catering", 6, 1),
    TrainingSkillSpec("17", "service", "Serviços", "Limite de Frota (+4 aeronaves)",
                      "Aumenta o limite de frota em +4", 7, 1),
    TrainingSkillSpec("18", "service", "Serviços", "Catering (Desbloqueio)",
                      "Desbloqueia a opção de catering nos voos", 1, 1),
    TrainingSkillSpec("23", "service", "Serviços", "Lounge (Desbloqueio)",
                      "Desbloqueia e evolui o gerenciamento de lounges", 8, 1),
    TrainingSkillSpec("24", "service", "Serviços", "Hangar PAX (+1 vaga · Cooldown 24h)",
                      "Aumenta +1 vaga no hangar PAX (2 pontos · limite de 1 a cada 24h)", None, 2,
                      cooldown_hours=24.0,
                      requirement="Requer 150 vagas de hangar e 80 pontos gastos"),

    # --- Category 5: Cargo (#train-cargo) ---
    TrainingSkillSpec("19", "cargo", "Carga", "Gerente de Carga (+1 aeronave cargo)",
                      "Aumenta o limite de aeronaves de carga em +1", 10, 1),
    TrainingSkillSpec("20", "cargo", "Carga", "Carga Grande (Large load +1%)",
                      "Aumenta a capacidade de carga grande em 1%", 6, 1),
    TrainingSkillSpec("21", "cargo", "Carga", "Carga Pesada (Heavy load +1%)",
                      "Aumenta a capacidade de carga pesada em 1%", 6, 1),
)

SKILLS_BY_ID: dict[str, TrainingSkillSpec] = {spec.skill_id: spec for spec in TRAINING_SKILLS}

# Read all 25 training nodes, available TP (#tPoints), and Hangar #trainingCountdown in one JS pass.
READ_TRAINING_JS = r"""
const pop = document.getElementById('popup');
if (!pop || !window.jQuery || window.jQuery.active !== 0) return null;
if (pop.querySelector('img[src*="loader"], [aria-busy="true"]')) return null;
const tpEl = document.getElementById('tPoints');
const staffMain = document.getElementById('staffMain');
if (!tpEl || !staffMain) return null;
const tpRaw = (tpEl.textContent || '').replace(/[^\d]/g, '');
if (tpRaw === '') return null;
const countdownEl = staffMain.querySelector('#trainingCountdown .countdown_amount, #trainingCountdown');
const countdownText = countdownEl ? (countdownEl.textContent || '').trim() : '';
const skills = {};
for (const lvlEl of staffMain.querySelectorAll('[id^="skill_level_"]')) {
  const m = /^skill_level_(\d+)$/.exec(lvlEl.id || '');
  if (!m) continue;
  const sid = m[1];
  const box = lvlEl.closest('.train-box') || lvlEl.closest('.train-container') || lvlEl.parentElement;
  const dBox = lvlEl.closest('.dBox') || (box && box.parentElement) || box;
  const btn = staffMain.querySelector('button.train-btn[data-type="' + sid + '"]');
  const locked = !!(
    (dBox && dBox.classList.contains('lock'))
    || (box && box.classList.contains('train-lock'))
  );
  const localCdEl = (dBox && dBox.querySelector('#trainingCountdown .countdown_amount, #trainingCountdown'))
    || (box && box.parentElement && box.parentElement.querySelector('#trainingCountdown .countdown_amount, #trainingCountdown'));
  const localCdText = localCdEl ? (localCdEl.textContent || '').trim() : '';
  const effectiveCdText = localCdText || (sid === '24' && !btn ? countdownText : '');
  skills[sid] = {
    level_text: (lvlEl.textContent || '').trim(),
    title: (box && box.getAttribute('data-title')) || '',
    desc: (box && box.getAttribute('data-desc')) || '',
    has_button: !!btn,
    button_disabled: btn ? (!!btn.disabled || btn.classList.contains('disabled')) : true,
    button_text: btn ? (btn.textContent || '').trim() : '',
    locked,
    cooldown_text: effectiveCdText,
  };
}
if (!Object.keys(skills).length) return null;
return {
  available_points: Number(tpRaw),
  global_countdown: countdownText,
  skills,
};
"""


def parse_countdown_seconds(raw: object) -> int:
    """Parse AM4 '#trainingCountdown' HH:MM:SS text into remaining seconds (0 if absent/invalid)."""
    if not isinstance(raw, str):
        return 0
    match = _COUNTDOWN_RE.fullmatch(raw.strip())
    if not match:
        return 0
    hours, minutes, seconds = (int(match[1]), int(match[2]), int(match[3]))
    return max(0, hours * 3600 + minutes * 60 + seconds)


def parse_level_text(raw: object) -> tuple[int | None, int | None]:
    """Parse '#skill_level_<N>' text such as '27/∞' or '5/5' into (level, max_level)."""
    if not isinstance(raw, str):
        return None, None
    text = raw.strip()
    match = _LEVEL_RE.fullmatch(text)
    if match:
        cur = int(match[1])
        top = match[2].lower()
        return cur, None if top in ("∞", "inf") else int(top)
    if text.isdecimal():
        return int(text), None
    return None, None


def parse_button_cost(button_text: object, default_cost: int) -> int:
    if isinstance(button_text, str):
        match = _COST_RE.search(button_text)
        if match:
            val = int(match[1])
            if 1 <= val <= 100:
                return val
    return default_cost


def normalize_training_snapshot(raw: Mapping[str, Any] | None, *, now: float | None = None) -> dict[str, Any] | None:
    """Validate and normalize a raw DOM read from ``READ_TRAINING_JS``."""
    if not isinstance(raw, Mapping):
        return None
    pts = raw.get("available_points")
    if type(pts) is not int or pts < 0 or pts > 100_000:
        return None
    raw_skills = raw.get("skills")
    if not isinstance(raw_skills, Mapping) or not raw_skills:
        return None
    ts = time.time() if now is None else float(now)
    skills: dict[str, dict[str, Any]] = {}
    for sid, spec in SKILLS_BY_ID.items():
        obs = raw_skills.get(sid)
        if not isinstance(obs, Mapping):
            continue
        cur, max_lvl = parse_level_text(obs.get("level_text"))
        if max_lvl is None and spec.max_level is not None and obs.get("level_text") == "":
            max_lvl = spec.max_level
        effective_max = max_lvl if max_lvl is not None else spec.max_level
        cost = parse_button_cost(obs.get("button_text"), spec.point_cost)
        cd_text = str(obs.get("cooldown_text") or "").strip()
        cd_sec = parse_countdown_seconds(cd_text)
        locked = bool(obs.get("locked"))
        has_btn = bool(obs.get("has_button")) and not bool(obs.get("button_disabled"))
        maxed = (
            effective_max is not None and cur is not None and cur >= effective_max
        ) or (not has_btn and not locked and cd_sec == 0 and effective_max is not None)
        skills[sid] = {
            "skill_id": sid,
            "level": cur,
            "max_level": effective_max,
            "cost": cost,
            "has_button": has_btn,
            "locked": locked,
            "maxed": maxed,
            "cooldown_text": cd_text,
            "cooldown_seconds": cd_sec,
            "next_available_at": round(ts + cd_sec, 1) if cd_sec > 0 else None,
        }
    if not skills:
        return None
    return {
        "schema_version": 1,
        "observed_at": ts,
        "available_points": pts,
        "skills": skills,
    }


class StaffTrainingStore:
    """Durable per-profile storage for the operator's training plan and live game state."""

    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir) if data_dir is not None else paths.current().data
        self.plan_path = self.data_dir / PLAN_FILENAME
        self.state_path = self.data_dir / STATE_FILENAME

    @staticmethod
    def default_plan() -> dict[str, Any]:
        return {
            "schema_version": 1,
            "enabled": False,
            "min_points_reserve": 0,
            "max_spends_per_cycle": 1,
            "notify_telegram": True,
            "targets": [],
            "updated_at": None,
        }

    def load_plan(self) -> dict[str, Any]:
        with _LOCK:
            try:
                raw = json.loads(self.plan_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return self.default_plan()
        if not isinstance(raw, dict):
            return self.default_plan()
        return self.validate_plan(raw)

    @classmethod
    def validate_plan(cls, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise ValueError("Plano de treinamento inválido.")
        enabled = bool(payload.get("enabled", False))
        try:
            reserve = int(payload.get("min_points_reserve", 0))
            max_per_cycle = int(payload.get("max_spends_per_cycle", 1))
        except (TypeError, ValueError) as exc:
            raise ValueError("Reserva de pontos e limite por ciclo devem ser inteiros.") from exc
        if reserve < 0 or reserve > 10_000:
            raise ValueError("Reserva mínima de pontos deve ficar entre 0 e 10.000.")
        if max_per_cycle < 1 or max_per_cycle > 25:
            raise ValueError("Máximo de aplicações por ciclo deve ficar entre 1 e 25.")
        notify_tg = bool(payload.get("notify_telegram", True))

        raw_targets = payload.get("targets")
        if raw_targets is None:
            raw_targets = []
        if not isinstance(raw_targets, list):
            raise ValueError("Lista de habilidades alvo inválida.")

        seen: set[str] = set()
        targets: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_targets):
            if not isinstance(item, Mapping):
                continue
            sid = str(item.get("skill_id") or "").strip()
            if sid not in SKILLS_BY_ID or sid in seen:
                continue
            seen.add(sid)
            spec = SKILLS_BY_ID[sid]
            raw_target_lvl = item.get("target_level")
            target_level: int | None = None
            if raw_target_lvl not in (None, "", 0, "0"):
                try:
                    lvl_int = int(raw_target_lvl)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Nível alvo inválido para habilidade #{sid}.") from exc
                if lvl_int < 1 or lvl_int > 10_000:
                    raise ValueError(f"Nível alvo fora da faixa para habilidade #{sid}.")
                if spec.max_level is not None:
                    lvl_int = min(lvl_int, spec.max_level)
                target_level = lvl_int
            try:
                priority = int(item.get("priority", idx + 1))
            except (TypeError, ValueError):
                priority = idx + 1
            raw_cd = item.get("cooldown_hours")
            if raw_cd in (None, ""):
                cooldown_hours = spec.cooldown_hours
            else:
                try:
                    cooldown_hours = max(spec.cooldown_hours, float(raw_cd))
                except (TypeError, ValueError):
                    cooldown_hours = spec.cooldown_hours
            if cooldown_hours > 720.0:
                cooldown_hours = 720.0
            targets.append({
                "skill_id": sid,
                "enabled": bool(item.get("enabled", True)),
                "priority": max(1, priority),
                "target_level": target_level,
                "cooldown_hours": round(cooldown_hours, 2),
            })
        targets.sort(key=lambda t: (t["priority"], int(t["skill_id"])))
        # Re-index priorities cleanly 1..N
        for pos, item in enumerate(targets, start=1):
            item["priority"] = pos
        return {
            "schema_version": 1,
            "enabled": enabled,
            "min_points_reserve": reserve,
            "max_spends_per_cycle": max_per_cycle,
            "notify_telegram": notify_tg,
            "targets": targets,
            "updated_at": payload.get("updated_at"),
        }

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
            "observed_at": raw.get("observed_at"),
            "available_points": raw.get("available_points"),
            "skills": raw.get("skills") if isinstance(raw.get("skills"), dict) else {},
            "last_spent_at": raw.get("last_spent_at") if isinstance(raw.get("last_spent_at"), dict) else {},
            "history": raw.get("history") if isinstance(raw.get("history"), list) else [],
            "last_action": raw.get("last_action"),
        }

    def save_state(self, state: Mapping[str, Any]) -> dict[str, Any]:
        out = {
            "schema_version": 1,
            "observed_at": state.get("observed_at"),
            "available_points": state.get("available_points"),
            "skills": dict(state.get("skills") or {}),
            "last_spent_at": dict(state.get("last_spent_at") or {}),
            "history": list(state.get("history") or [])[-_MAX_HISTORY:],
            "last_action": state.get("last_action"),
        }
        with _LOCK:
            paths.write_atomic(
                self.state_path,
                json.dumps(out, ensure_ascii=False, allow_nan=False, indent=2),
                private=True,
            )
        return out


def compute_skill_cooldown_remaining(
    skill_id: str,
    *,
    skill_state: Mapping[str, Any] | None,
    last_spent_at: Mapping[str, Any] | None,
    plan_target: Mapping[str, Any] | None,
    now: float,
) -> tuple[float, float | None]:
    """Return ``(remaining_seconds, next_available_at)`` combining live game countdown + local cooldown."""
    spec = SKILLS_BY_ID.get(skill_id)
    cd_hours = float(plan_target.get("cooldown_hours", spec.cooldown_hours if spec else 0.0)) if plan_target else (
        spec.cooldown_hours if spec else 0.0
    )
    next_candidates: list[float] = []
    if isinstance(skill_state, Mapping):
        game_next = skill_state.get("next_available_at")
        if isinstance(game_next, (int, float)) and float(game_next) > now:
            next_candidates.append(float(game_next))
    if cd_hours > 0 and isinstance(last_spent_at, Mapping):
        last_ts = last_spent_at.get(skill_id)
        if isinstance(last_ts, (int, float)) and float(last_ts) > 0:
            local_next = float(last_ts) + cd_hours * 3600.0
            if local_next > now:
                next_candidates.append(local_next)
    if not next_candidates:
        return 0.0, None
    next_at = max(next_candidates)
    return max(0.0, next_at - now), next_at


def select_next_training_target(
    plan: Mapping[str, Any],
    state: Mapping[str, Any],
    *,
    now: float | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Pure decision engine: pick the highest-priority eligible skill or return the exact block reason."""
    ts = time.time() if now is None else float(now)
    if not plan.get("enabled"):
        return None, "distribuicao_desligada"
    targets = [t for t in (plan.get("targets") or ()) if isinstance(t, Mapping) and t.get("enabled")]
    if not targets:
        return None, "nenhuma_habilidade_selecionada"

    pts = state.get("available_points")
    if type(pts) is not int:
        return None, "aguardando_leitura_do_jogo"
    reserve = int(plan.get("min_points_reserve") or 0)
    skills = state.get("skills") if isinstance(state.get("skills"), Mapping) else {}
    last_spent = state.get("last_spent_at") if isinstance(state.get("last_spent_at"), Mapping) else {}

    reasons_seen: list[str] = []
    for target in sorted(targets, key=lambda t: (int(t.get("priority", 99)), int(t["skill_id"]))):
        sid = str(target["skill_id"])
        spec = SKILLS_BY_ID.get(sid)
        if spec is None:
            continue
        sk = skills.get(sid)
        if not isinstance(sk, Mapping):
            reasons_seen.append("habilidade_ausente_na_leitura")
            continue
        if sk.get("maxed"):
            reasons_seen.append("habilidade_no_maximo")
            continue
        if sk.get("locked"):
            reasons_seen.append("habilidade_bloqueada")
            continue
        lvl = sk.get("level")
        target_lvl = target.get("target_level")
        if type(target_lvl) is int and type(lvl) is int and lvl >= target_lvl:
            reasons_seen.append("nivel_alvo_atingido")
            continue
        rem_sec, _ = compute_skill_cooldown_remaining(
            sid, skill_state=sk, last_spent_at=last_spent, plan_target=target, now=ts,
        )
        if rem_sec > 0:
            reasons_seen.append("em_cooldown")
            continue
        cost = int(sk.get("cost") or spec.point_cost)
        if pts - cost < reserve:
            reasons_seen.append("pontos_insuficientes")
            continue
        if not sk.get("has_button"):
            reasons_seen.append("botao_indisponivel")
            continue
        return {
            "skill_id": sid,
            "category": spec.category,
            "title": spec.title,
            "cost": cost,
            "current_level": lvl,
            "target_level": target_lvl,
            "cooldown_hours": float(target.get("cooldown_hours", spec.cooldown_hours)),
        }, "pronto"

    # Prioritize the most actionable reason for UI display
    for preferred in ("em_cooldown", "pontos_insuficientes", "habilidade_bloqueada",
                      "nivel_alvo_atingido", "habilidade_no_maximo", "botao_indisponivel"):
        if preferred in reasons_seen:
            return None, preferred
    return None, reasons_seen[0] if reasons_seen else "sem_alvo_elegivel"


def should_poll_training_now(
    plan: Mapping[str, Any],
    state: Mapping[str, Any],
    *,
    now: float | None = None,
    force: bool = False,
) -> bool:
    """Decide whether the worker should open Company > Staff > Training on this cycle."""
    if force:
        return True
    ts = time.time() if now is None else float(now)
    obs_at = state.get("observed_at")
    if not isinstance(obs_at, (int, float)) or obs_at <= 0:
        return True
    age = ts - float(obs_at)
    if not plan.get("enabled"):
        return age >= _READ_REFRESH_IDLE_SECONDS
    candidate, reason = select_next_training_target(plan, state, now=ts)
    if candidate is not None:
        return True
    if reason == "em_cooldown":
        # Do not spam staff.php while every enabled skill (e.g., Hangar 24h) is still cooling down.
        return age >= _READ_REFRESH_IDLE_SECONDS
    return age >= _READ_REFRESH_ACTIVE_SECONDS


def build_training_report(
    store: StaffTrainingStore | None = None,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Build the complete JSON payload for GET /api/staff/training."""
    ts = time.time() if now is None else float(now)
    st = store or StaffTrainingStore()
    plan = st.load_plan()
    state = st.load_state()
    skills_obs = state.get("skills") or {}
    last_spent = state.get("last_spent_at") or {}
    targets_by_id = {str(t["skill_id"]): t for t in (plan.get("targets") or ())}

    catalog_rows: list[dict[str, Any]] = []
    for spec in TRAINING_SKILLS:
        obs = skills_obs.get(spec.skill_id) if isinstance(skills_obs.get(spec.skill_id), Mapping) else {}
        tgt = targets_by_id.get(spec.skill_id)
        rem_sec, next_at = compute_skill_cooldown_remaining(
            spec.skill_id, skill_state=obs, last_spent_at=last_spent, plan_target=tgt, now=ts,
        )
        catalog_rows.append({
            "skill_id": spec.skill_id,
            "category": spec.category,
            "category_label": spec.category_label,
            "title": spec.title,
            "description": spec.description,
            "requirement": spec.requirement,
            "max_level": obs.get("max_level") if obs.get("max_level") is not None else spec.max_level,
            "level": obs.get("level"),
            "cost": int(obs.get("cost") or spec.point_cost),
            "default_cooldown_hours": spec.cooldown_hours,
            "has_button": bool(obs.get("has_button", False)),
            "locked": bool(obs.get("locked", False)),
            "maxed": bool(obs.get("maxed", False)),
            "cooldown_remaining_seconds": int(round(rem_sec)),
            "next_available_at": next_at,
            "selected": tgt is not None and bool(tgt.get("enabled", True)),
            "priority": tgt.get("priority") if tgt else None,
            "target_level": tgt.get("target_level") if tgt else None,
            "cooldown_hours": tgt.get("cooldown_hours") if tgt else spec.cooldown_hours,
        })

    next_target, status_reason = select_next_training_target(plan, state, now=ts)
    return {
        "categories": list(TRAINING_CATEGORIES),
        "skills": catalog_rows,
        "plan": plan,
        "available_points": state.get("available_points"),
        "observed_at": state.get("observed_at"),
        "next_target": next_target,
        "status_reason": status_reason,
        "last_action": state.get("last_action"),
        "history": list(reversed(state.get("history") or ()))[:30],
    }


def _open_training_panel(bot) -> dict[str, Any] | None:
    """Open Company > Staff > Training and read the live DOM snapshot."""
    bot.open_popup("staff.php?nav=1", "Staff", "nav_staff")
    btn = WebDriverWait(bot.driver, 10).until(
        lambda d: d.find_element(By.ID, "btnTrain")
    )
    bot.js("arguments[0].click();", btn)
    raw = WebDriverWait(bot.driver, 15).until(
        lambda d: d.execute_script(READ_TRAINING_JS)
    )
    return normalize_training_snapshot(raw)


def _apply_one_training_click(bot, skill_id: str, category: str) -> dict[str, Any] | None:
    """Switch to the skill's category tab, click .train-btn[data-type=<id>], and re-read DOM."""
    bot.js(
        "const tab = document.querySelector('button.t-type-btn[data-type=\"' + arguments[0] + '\"]');"
        "if (tab) { tab.click(); }",
        category,
    )
    bot.pause(0.3, 0.5)
    clicked = bot.js(
        "const btn = document.querySelector('#staffMain button.train-btn[data-type=\"' + arguments[0] + '\"]');"
        "if (!btn || btn.disabled || btn.classList.contains('disabled')) return false;"
        "btn.click(); return true;",
        skill_id,
    )
    if not clicked:
        return None
    bot.pause(1.0, 1.5)
    raw = WebDriverWait(bot.driver, 15).until(
        lambda d: d.execute_script(READ_TRAINING_JS)
    )
    return normalize_training_snapshot(raw)


def run_staff_training_cycle(
    bot,
    *,
    force_read: bool = False,
    read_only: bool = False,
    store: StaffTrainingStore | None = None,
) -> dict[str, Any]:
    """Observe Company > Staff > Training and apply enabled training plan entries safely."""
    st = store or StaffTrainingStore()
    plan = st.load_plan()
    state = st.load_state()
    now = time.time()

    if getattr(bot, "stopping", False):
        return {"status": "skipped", "reason": "stopping"}
    if not should_poll_training_now(plan, state, now=now, force=force_read):
        return {"status": "skipped", "reason": "not_due"}

    try:
        snapshot = _open_training_panel(bot)
        if snapshot is None:
            return {"status": "unavailable", "reason": "leitura_training_indisponivel"}

        state["observed_at"] = snapshot["observed_at"]
        state["available_points"] = snapshot["available_points"]
        state["skills"] = snapshot["skills"]

        applied: list[dict[str, Any]] = []
        can_spend = (
            not read_only
            and not getattr(bot, "_observation_only", False)
            and bool(plan.get("enabled"))
        )
        max_spends = int(plan.get("max_spends_per_cycle") or 1)

        if can_spend:
            for _ in range(max_spends):
                if getattr(bot, "stopping", False):
                    break
                target, reason = select_next_training_target(plan, state, now=time.time())
                if target is None:
                    state["last_action"] = {"at": time.time(), "state": "idle", "reason": reason}
                    break
                sid = target["skill_id"]
                before_pts = int(state["available_points"])
                before_lvl = target["current_level"]
                if getattr(bot, "dry_run", False):
                    log.info(
                        "[SIMULAÇÃO] Aplicaria treinamento '%s' (#%s) por %d ponto(s) (disponíveis: %d).",
                        target["title"], sid, target["cost"], before_pts,
                    )
                    state["last_action"] = {
                        "at": time.time(), "state": "dry_run",
                        "skill_id": sid, "title": target["title"], "cost": target["cost"],
                    }
                    break

                after = _apply_one_training_click(bot, sid, target["category"])
                if after is None:
                    log.warning("Treinamento '%s' (#%s): botão indisponível ou resposta não confirmada.",
                                target["title"], sid)
                    state["last_action"] = {
                        "at": time.time(), "state": "unconfirmed",
                        "skill_id": sid, "title": target["title"],
                    }
                    break

                after_pts = int(after["available_points"])
                after_skill = after["skills"].get(sid) or {}
                after_lvl = after_skill.get("level")
                state["observed_at"] = after["observed_at"]
                state["available_points"] = after_pts
                state["skills"] = after["skills"]

                confirmed = (
                    after_pts < before_pts
                    or (type(before_lvl) is int and type(after_lvl) is int and after_lvl > before_lvl)
                    or int(after_skill.get("cooldown_seconds") or 0) > 0
                )
                if not confirmed:
                    log.warning(
                        "Treinamento '%s' (#%s): saldo/nível inalterado após clique (%d TP); interrompendo ciclo.",
                        target["title"], sid, after_pts,
                    )
                    state["last_action"] = {
                        "at": time.time(), "state": "unchanged",
                        "skill_id": sid, "title": target["title"],
                    }
                    break

                spent_pts = max(0, before_pts - after_pts) or target["cost"]
                stamp = time.time()
                state.setdefault("last_spent_at", {})[sid] = stamp
                entry = {
                    "at": stamp,
                    "skill_id": sid,
                    "title": target["title"],
                    "points_spent": spent_pts,
                    "level_before": before_lvl,
                    "level_after": after_lvl,
                    "remaining_points": after_pts,
                }
                state.setdefault("history", []).append(entry)
                state["last_action"] = {**entry, "state": "applied"}
                applied.append(entry)
                log.info(
                    "Treinamento aplicado: %s (#%s) · nível %s → %s · -%d TP (restam %d TP).",
                    target["title"], sid, before_lvl, after_lvl, spent_pts, after_pts,
                )
                if plan.get("notify_telegram") and callable(getattr(bot, "notify", None)):
                    cd_note = (
                        f"\n⏳ Próximo disponível em {target['cooldown_hours']:.0f}h."
                        if target["cooldown_hours"] > 0 else ""
                    )
                    bot.notify(
                        f"🎓 <b>Treinamento aplicado</b>\n"
                        f"<b>{esc(target['title'])}</b> · Nível {esc(str(before_lvl))} → <b>{esc(str(after_lvl))}</b>\n"
                        f"Gasto: <b>{spent_pts} TP</b> · Saldo restante: <b>{after_pts} TP</b>{cd_note}",
                        category="aircraft" if sid == "24" else "fleet",
                    )

        st.save_state(state)
        return {
            "status": "ok",
            "available_points": state["available_points"],
            "applied_count": len(applied),
            "applied": applied,
        }
    except (TimeoutException, WebDriverException) as exc:
        log.warning("Leitura/aplicação de treinamento indisponível neste ciclo (%s).", exc.__class__.__name__)
        return {"status": "error", "reason": exc.__class__.__name__}
    finally:
        bot.close_popup(quiet=True)
