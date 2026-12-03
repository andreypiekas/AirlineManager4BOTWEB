"""G0 -> G3 readiness semaphore and one-shot signed approval bridge.

Provides a transparent 6-check readiness dashboard for operators and issues
short-lived, anti-replay approval tokens bound to ``aircraft_approval_key``.
While ``InvestmentPolicy.report()['execution_available']`` is False (Gate G0),
approval requests are audited and fail closed without sending any game order.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import paths
from assisted_aircraft_order import aircraft_approval_key
from investment_journal import InvestmentJournal
from investment_policy import InvestmentPolicy

TOKEN_TTL_SECONDS = 600
FILENAME = "assisted_approval_tokens.json"
_LOCK = threading.RLock()


def build_readiness_semaphore(
    *,
    policy: InvestmentPolicy,
    free_cash_summary: Mapping[str, Any] | None = None,
    hangar_free: int | None = None,
    best_route: Mapping[str, Any] | None = None,
    checkout_quote: Mapping[str, Any] | None = None,
    journal_unresolved_count: int = 0,
    required_cost_usd: int | None = None,
) -> dict[str, Any]:
    """Build the 6-light G0 -> G3 operator semaphore with clear PT-BR reasons."""
    policy_report = policy.report()
    free_cash = (free_cash_summary or {}).get("conservative_free_cash_usd")
    cost = required_cost_usd
    if cost is None and isinstance(checkout_quote, Mapping):
        cost = checkout_quote.get("displayed_cost_usd")

    if type(free_cash) is int and type(cost) is int and cost > 0:
        cash_ok = free_cash >= cost
        cash_light = {
            "status": "ok" if cash_ok else "blocked",
            "label": "Caixa livre conservador",
            "detail": (f"US$ {free_cash:,} livres >= US$ {cost:,}"
                       if cash_ok else f"US$ {free_cash:,} livres < US$ {cost:,}"),
        }
    elif type(free_cash) is int:
        cash_light = {
            "status": "warning",
            "label": "Caixa livre conservador",
            "detail": f"US$ {free_cash:,} livres (aguardando custo de checkout)",
        }
    else:
        unpriced = (free_cash_summary or {}).get("unpriced_pending_count")
        detail = (f"Faltam valores de {unpriced} manutenção(ões) pendente(s) no ledger."
                  if unpriced else "Saldo ou compromissos de manutenção ainda sem conciliação.")
        cash_light = {"status": "blocked", "label": "Caixa livre conservador", "detail": detail}

    if type(hangar_free) is int and hangar_free >= 1:
        hangar_light = {"status": "ok", "label": "Vaga no hangar PAX",
                        "detail": f"{hangar_free} vaga(s) livre(s)"}
    elif type(hangar_free) is int:
        hangar_light = {"status": "blocked", "label": "Vaga no hangar PAX",
                        "detail": "Hangar lotado (0 vagas livres)"}
    else:
        hangar_light = {"status": "warning", "label": "Vaga no hangar PAX",
                        "detail": "Leitura de vagas do hangar ainda não confirmada"}

    route_ok = bool(isinstance(best_route, Mapping) and best_route.get("eligible_for_g3_review") is True)
    route_reasons = list(best_route.get("reasons", ())) if isinstance(best_route, Mapping) else ["sem_rota_finalista"]
    route_light = {
        "status": "ok" if route_ok else "blocked",
        "label": "Melhor rota revalidada",
        "detail": "Rota virgem revalidada e elegível" if route_ok else f"Pendente ({', '.join(route_reasons)})",
    }

    event_ok = bool(isinstance(best_route, Mapping) and "evento_de_demanda_ativo_ou_incerto" not in route_reasons)
    event_light = {
        "status": "ok" if event_ok else "blocked",
        "label": "Sem evento de demanda",
        "detail": "Demanda normal confirmada" if event_ok else "Evento de demanda ativo ou não conferido",
    }

    quote_ok = bool(
        isinstance(checkout_quote, Mapping)
        and checkout_quote.get("status") == "matched"
        and type(checkout_quote.get("displayed_cost_usd")) is int
    )
    quote_light = {
        "status": "ok" if quote_ok else "blocked",
        "label": "Prévia de checkout (motor + hub + cabine)",
        "detail": (f"Confirmado US$ {checkout_quote['displayed_cost_usd']:,}"
                   if quote_ok else "Prévia nativa do checkout ainda pendente"),
    }

    journal_ok = journal_unresolved_count == 0
    journal_light = {
        "status": "ok" if journal_ok else "blocked",
        "label": "Journal de compras limpo",
        "detail": ("Zero intenções pendentes" if journal_ok
                   else f"{journal_unresolved_count} intenção(ões) pendente(s) de conciliação"),
    }

    checks = {
        "free_cash": cash_light,
        "hangar_slot": hangar_light,
        "best_route": route_light,
        "no_demand_event": event_light,
        "checkout_quote": quote_light,
        "journal_clean": journal_light,
    }
    all_ready = all(item["status"] == "ok" for item in checks.values())
    blockers = [key for key, item in checks.items() if item["status"] != "ok"]
    return {
        "release_gate": policy_report["release_gate"],
        "execution_available": policy_report["execution_available"],
        "ready_for_g3_pilot": all_ready,
        "blocking_checks": blockers,
        "checks": checks,
        "summary_ptbr": (
            "Todos os 6 pré-requisitos passaram; pronto para autorização explícita de piloto G3."
            if all_ready else
            f"Faltam {len(blockers)} pré-requisito(s) para liberar piloto G3: {', '.join(blockers)}."
        ),
    }


class AssistedApprovalStore:
    """One-shot anti-replay approval token store scoped to the active profile."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path is not None else paths.current().data / FILENAME

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _save(self, records: dict[str, dict[str, Any]]) -> None:
        paths.write_atomic(
            self.path,
            json.dumps(records, ensure_ascii=False, allow_nan=False, indent=2),
            private=True,
        )

    def issue(
        self,
        plan: Mapping[str, Any],
        *,
        profile_id: str,
        company_id: str,
        delivery_hub_id: str,
        reserve: int,
        ttl_seconds: int = TOKEN_TTL_SECONDS,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Issue one signed approval token bound to the exact plan and cash reserve."""
        now = time.time() if now is None else now
        approval_key = aircraft_approval_key(
            plan,
            profile_id=profile_id,
            company_id=company_id,
            delivery_hub_id=delivery_hub_id,
            reserve=reserve,
        )
        token = secrets.token_urlsafe(24)
        expires_at = now + max(60, min(1800, int(ttl_seconds)))
        record = {
            "token": token,
            "approval_key": approval_key,
            "profile_id": profile_id,
            "company_id": company_id,
            "delivery_hub_id": delivery_hub_id,
            "reserve": reserve,
            "plan": dict(plan),
            "issued_at": now,
            "expires_at": expires_at,
            "consumed_at": None,
        }
        with _LOCK:
            records = {
                key: item for key, item in self._load().items()
                if float(item.get("expires_at", 0)) > now - 3600
            }
            records[token] = record
            self._save(records)
        return {
            "token": token,
            "approval_key": approval_key,
            "expires_at": expires_at,
            "ttl_seconds": int(expires_at - now),
        }

    def consume_and_validate(
        self,
        token: str,
        *,
        policy: InvestmentPolicy,
        profile_id: str | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Validate anti-replay & TTL, then enforce the current release gate."""
        now = time.time() if now is None else now
        active_profile = profile_id or paths.current().label
        if not isinstance(token, str) or not token.strip():
            return {"accepted": False, "status": "token_invalido", "reasons": ["token_ausente"]}
        with _LOCK:
            records = self._load()
            entry = records.get(token)
            if not isinstance(entry, dict):
                return {"accepted": False, "status": "token_desconhecido", "reasons": ["token_desconhecido"]}
            if entry.get("profile_id") != active_profile:
                return {"accepted": False, "status": "perfil_divergente", "reasons": ["perfil_divergente"]}
            if entry.get("consumed_at") is not None:
                return {"accepted": False, "status": "replay_bloqueado", "reasons": ["token_ja_utilizado"]}
            if now > float(entry.get("expires_at", 0)):
                return {"accepted": False, "status": "token_expirado", "reasons": ["token_expirado"]}
            entry["consumed_at"] = now
            self._save(records)

        policy_report = policy.report()
        if not policy_report.get("execution_available"):
            return {
                "accepted": False,
                "status": "bloqueado_pelo_gate",
                "release_gate": policy_report["release_gate"],
                "approval_key": entry["approval_key"],
                "reasons": list(policy_report["blocking_reasons"]),
                "read_only": True,
            }

        journal = InvestmentJournal(profile_id=active_profile)
        unresolved = journal.unresolved()["intents"]
        if unresolved:
            return {
                "accepted": False,
                "status": "journal_pendente",
                "approval_key": entry["approval_key"],
                "reasons": ["intencao_anterior_pendente"],
            }
        return {
            "accepted": True,
            "status": "aprovado_para_executor",
            "approval_key": entry["approval_key"],
            "plan": entry["plan"],
            "company_id": entry["company_id"],
            "delivery_hub_id": entry["delivery_hub_id"],
            "reserve": entry["reserve"],
            "reasons": [],
        }
