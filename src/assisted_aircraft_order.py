"""Connect one explicitly approved aircraft checkout to the durable journal.

The caller must own the worker's Chrome and data locks. Readiness and receipt
readers are trusted in-process game adapters. This module is separate from the
read-only preview, the legacy buyer and the autonomous worker loop.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4

import paths
from aircraft_order_preview import AircraftPreviewRequest, _prepared_aircraft_order
from airport_catalog import game_code
from finance_observations import read_checkout_ledger
from fleet_commitment_observations import MAX_WINDOW, read_parked_ids, read_pilot_pending
from investment_journal import InvestmentJournal, _intent_key, _validated_plan, is_verified_in_delivery
from investment_policy import InvestmentPolicy
from investment_preflight import validate_aircraft_preflight
from maintenance_ledger import MaintenanceLedger
from notify import esc
from post_delivery_routing import PostDeliveryRoutingStore
from route_registry import RouteRegistry
from route_stopover import parked_seat_layout, parked_specs


def _is_active_routed_aircraft(identity: str, registration: str, submitted_at: float) -> bool:
    """Confirm via RouteRegistry that an aircraft is already operating an active route post-submit."""
    try:
        snap = RouteRegistry().snapshot()
    except Exception:  # noqa: BLE001 - registry read failure must fail closed
        return False
    reg_norm = str(registration or "").strip().upper()
    for row in snap.get("current_relations") or ():
        if (str(row.get("aircraft_id") or "") == identity
                and str(row.get("registration") or "").strip().upper() == reg_norm
                and isinstance(row.get("game_route_id"), int)
                and row["game_route_id"] > 0):
            return True
    for row in snap.get("relations") or ():
        if (str(row.get("aircraft_id") or "") == identity
                and str(row.get("registration") or "").strip().upper() == reg_norm
                and row.get("route_key")
                and isinstance(row.get("last_seen"), (int, float))
                and float(row["last_seen"]) >= float(submitted_at)):
            return True
    return False


def aircraft_approval_key(plan: Mapping, *, profile_id: str, company_id: str,
                          delivery_hub_id: str, reserve: int) -> str:
    """Bind operator approval to the displayed choice, route and full exposure."""
    approved = [profile_id, company_id, delivery_hub_id, reserve, _validated_plan(plan)]
    return hashlib.sha256(json.dumps(approved, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class AssistedAircraftOrder:
    def __init__(self, journal: InvestmentJournal, policy: InvestmentPolicy, bot, *,
                 read_readiness, read_receipt=None):
        if journal.simulation:
            raise ValueError("A compra assistida exige o diário real do perfil.")
        self.journal = journal
        self.policy = policy
        self.bot = bot
        self.read_readiness = read_readiness
        self.read_receipt = self._read_delivery if read_receipt is None else read_receipt

    def _read_delivery(self, intent, baseline):
        """Combine persisted checkout observations with the delivered aircraft's own details."""
        identity = intent.get("observed_aircraft_id")
        if not identity or not baseline.get("registration"):
            return None
        has_debit = "observed_checkout_debit_at" in intent
        bot = self.bot
        parked_specs_match = None
        parked_seats = None
        try:
            bot.open_popup("routes_main.php", "Routes", "nav_routes")
            parked = read_parked_ids(bot)
            if parked is None:
                return None
            if identity in parked:
                specs = parked_specs(bot, identity)
                seats = parked_seat_layout(bot, identity)
                if (not specs or specs.get("id") != intent["hub_id"] or seats is None
                        or dict(zip("yjf", seats)) != intent["configuration_yjf"]):
                    return None
                parked_specs_match = specs
                parked_seats = seats
        finally:
            bot.close_popup(quiet=True)
        fleet = read_pilot_pending(bot, baseline=True)
        if (not fleet or fleet["company_id"] != baseline["company_id"]
                or fleet["profile_id"] != intent["profile_id"]
                or fleet["registrations_by_id"].get(identity) != baseline["registration"]):
            return None
        if parked_specs_match is not None and parked_seats is not None:
            # Model and engine come from the bound checkout. The roster, airport,
            # seat layout and ledger are independent post-submit observations.
            return {**{k: intent[k] for k in ("profile_id", "model_id", "engine_id", "origin_id", "destination_id")},
                    "source": "game_parked_delivery_and_debit" if has_debit else "game_active_fleet_registration",
                    "verified": True, "observed_at": time.time(),
                    "company_id": fleet["company_id"], "aircraft_id": identity,
                    "registration": baseline["registration"],
                    "hub_id": parked_specs_match["id"], "delivery_hub_id": baseline["delivery_hub_id"],
                    "configuration_yjf": dict(zip("yjf", parked_seats)),
                    "charged_checkout_cost": intent["checkout_cost"]}
        # Fallback: aircraft was already delivered, left Parked, and is operating an active route.
        pending_ids = {str(row.get("id") or "") for row in (fleet.get("pending") or {}).get("rows") or ()}
        if (identity in fleet.get("fleet_ids", ())
                and identity not in pending_ids
                and _is_active_routed_aircraft(identity, baseline["registration"], baseline["submitted_at"])):
            return {**{k: intent[k] for k in ("profile_id", "model_id", "engine_id", "origin_id", "destination_id")},
                    "source": "game_active_fleet_and_debit" if has_debit else "game_active_fleet_registration",
                    "verified": True, "observed_at": time.time(),
                    "company_id": fleet["company_id"], "aircraft_id": identity,
                    "registration": baseline["registration"],
                    "hub_id": intent["hub_id"], "delivery_hub_id": baseline["delivery_hub_id"],
                    "configuration_yjf": intent["configuration_yjf"],
                    "charged_checkout_cost": intent["checkout_cost"]}
        return None

    @contextmanager
    def _exclusive(self):
        self.journal.release_stale_executor()
        owner = uuid4().hex
        if not self.journal.acquire_executor(owner):
            yield None
            return
        try:
            self.journal.recover_submitted(owner_token=owner)
            yield owner
        finally:
            self.journal.release_executor(owner)

    def _company(self) -> str | None:
        if self.bot.stopping or paths.current().label != self.journal.profile_id:
            return None
        self.bot._require_observation_session()
        self.bot._verify_observation_company()
        return self.bot._observation_company_id

    def run(self, plan: Mapping, *, company_id: str, delivery_hub_id: str,
            approval_key: str, reserve: int, allow_autonomous: bool = False) -> dict:
        policy = self.policy
        bot = self.bot
        mode_ok = (
            (policy.mode == "autonomous" and policy.auto_buy_aircraft)
            if allow_autonomous
            else (policy.mode == "approval")
        )
        if (not policy.enabled or not policy.valid or not mode_ok
                or policy.legacy_autobuy_aircraft or bot.dry_run or bot._observation_only or bot.stopping):
            return {"state": "BLOCKED", "reasons": [
                "modo_autonomo_indisponivel" if allow_autonomous else "modo_assistido_indisponivel"
            ]}
        if not callable(self.read_readiness) or not callable(self.read_receipt):
            return {"state": "BLOCKED", "reasons": ["leitores_do_jogo_indisponiveis"]}

        profile_id = self.journal.profile_id
        if plan.get("profile_id", profile_id) != profile_id:
            return {"state": "BLOCKED", "reasons": ["perfil_divergente"]}
        exact = _validated_plan(plan)
        if (exact["kind"] != "aircraft" or "checkout_cost" not in exact
                or "configuration_yjf" not in exact):
            raise ValueError("A compra assistida exige cabine e custos discriminados.")
        if (not isinstance(company_id, str) or not company_id.isascii()
                or not company_id.isdecimal() or company_id.startswith("0") or len(company_id) > 14
                or type(reserve) is not int or reserve < 0
                or approval_key != aircraft_approval_key(
                    exact, profile_id=profile_id, company_id=company_id,
                    delivery_hub_id=delivery_hub_id, reserve=reserve)):
            return {"state": "BLOCKED", "reasons": ["aprovacao_exata_necessaria"]}
        request = AircraftPreviewRequest.from_payload({
            "model_id": exact["model_id"], "delivery_hub_id": delivery_hub_id,
            "engine_id": exact["engine_id"], "configuration_yjf": exact["configuration_yjf"],
            "expected_checkout_cost": exact["checkout_cost"],
        })
        amount = exact["estimated_cost"]
        if (amount > min(policy.max_single_investment, policy.max_cycle_spend, policy.max_daily_spend)
                or policy.max_acquisitions_per_day <= 0):
            return {"state": "BLOCKED", "reasons": ["limites_da_politica"]}

        with self._exclusive() as owner:
            if owner is None:
                return {"state": "BLOCKED", "reasons": ["executor_ocupado"]}
            key = _intent_key(profile_id, exact)
            existing = self.journal.get(key)
            if existing is not None:
                if any(existing.get(name) != value for name, value in exact.items()):
                    return {"state": "BLOCKED", "intent_key": key, "reasons": ["plano_da_intencao_divergente"]}
                if existing["state"] not in ("PROPOSED", "APPROVED", "PRECHECKED"):
                    return {"state": existing["state"], "intent_key": key, "reasons": ["intencao_existente"]}
            unresolved = self.journal.unresolved()["intents"]
            blocking_prior = (
                any(
                    row["intent_key"] != key and not is_verified_in_delivery(row)
                    for row in unresolved
                )
                if allow_autonomous
                else any(row["intent_key"] != key for row in unresolved)
            )
            if blocking_prior:
                return {"state": "BLOCKED", "intent_key": key, "reasons": ["intencao_anterior_pendente"]}
            since = time.time() - 86400
            if (self.journal.budget_exposure_since(since, exclude_intent_key=key) + amount > policy.max_daily_spend
                    or self.journal.acquisition_count_since(
                        since, exclude_intent_key=key) >= policy.max_acquisitions_per_day):
                return {"state": "BLOCKED", "intent_key": key, "reasons": ["limites_de_24h"]}
            intent = {**exact, "intent_key": key, "profile_id": profile_id, "state": "PROPOSED"}
            try:
                reasons = self._prepare_and_submit(
                    exact, existing or intent, request, company_id, reserve, owner,
                    allow_autonomous=allow_autonomous,
                )
            except Exception:
                if (self.journal.get(key) or {}).get("state") == "SUBMITTED":
                    return self._resolve(key, "SUBMITTED")
                reasons = ["checkout_indisponivel"]
            if reasons:
                state = (self.journal.get(key) or {}).get("state", "BLOCKED")
                return {"state": state, "intent_key": key, "reasons": reasons}
            return self._resolve(key, "SUBMITTED")

    def _prepare_and_submit(
        self, plan, intent, request, company_id, reserve, owner, *, allow_autonomous: bool = False,
    ) -> list[str]:
        bot = self.bot
        key = intent["intent_key"]
        if self._company() != company_id:
            return ["companhia_divergente"]
        readiness = self.read_readiness(intent)
        if not isinstance(readiness, Mapping) or readiness.get("company_id") != company_id:
            return ["prontidao_da_companhia_indisponivel"]
        roster = read_pilot_pending(bot, baseline=True)
        if (roster is None or roster["company_id"] != company_id
                or roster["profile_id"] != self.journal.profile_id
                or sorted(row["id"] for row in roster["pending"]["rows"]) != readiness.get("pending_ids")):
            return ["frota_ou_compromissos_divergentes"]

        bot.close_popup(quiet=True)
        ledger = read_checkout_ledger(bot, request.expected_checkout_cost)
        if ledger is None or ledger["cash"] != readiness.get("cash"):
            return ["controle_de_envio_ou_saldo_divergente"]
        if self._company() != company_id:
            return ["companhia_divergente"]
        try:
            bot.open_popup("routes_main.php", "Routes", "nav_routes")
            bot.ajax("ac_orders.php?first=true", "routeAction")
            with _prepared_aircraft_order(
                bot, model_id=request.model_id, hub_id=request.delivery_hub_id, engine_id=request.engine_id,
                configuration_yjf=dict(zip("yjf", request.seats)),
                expected_checkout_cost=request.expected_checkout_cost,
            ) as (quote, submit):
                registration = quote.get("registration")
                if registration:
                    registrations = roster.get("registrations_by_id", {})
                    if (registrations.keys() != set(roster["fleet_ids"])
                            or not all(registrations.values()) or registration in registrations.values()):
                        return ["matricula_do_checkout_indisponivel_ou_em_uso"]
                observation = {
                    **readiness, "source": "game_checkout_dom", "session_authenticated": True,
                    "model_id": quote["model_id"], "engine_selected_id": quote["engine_id"],
                    "hub_selection_id": quote["delivery_hub_id"], "hub_selection_confirmed": True,
                    "configuration_yjf": quote["configuration_yjf"], "price_includes_configuration": True,
                    "checkout_cost": quote["displayed_cost_usd"],
                }
                preflight = validate_aircraft_preflight({**intent, "state": "APPROVED"}, observation, reserve=reserve)
                if not preflight["ready"]:
                    return preflight["reasons"]
                if quote["order_control_available"] is not True or bot.read_money() != observation["cash"]:
                    return ["controle_de_envio_ou_saldo_divergente"]
                registered, _ = self.journal.register(plan)
                cycle_reason = self.journal.approve_in_cycle(
                    key, owner, self.policy.max_cycle_spend,
                    ignore_debit_verified_in_delivery=allow_autonomous,
                )
                if cycle_reason:
                    return [cycle_reason]
                if registered["state"] != "PRECHECKED":
                    self.journal.transition(key, "APPROVED", "PRECHECKED")

                def claim():
                    if bot.stopping or bot.read_money() != ledger["cash"] or not validate_aircraft_preflight(
                        {**intent, "state": "APPROVED"}, observation, reserve=reserve,
                    )["ready"]:
                        return False
                    return self.journal.claim_submission(
                        key, owner,
                        baseline={
                            "company_id": company_id, "delivery_hub_id": request.delivery_hub_id,
                            "fleet_ids": roster["fleet_ids"], "observed_at": roster["observed_at"],
                            **({"registration": registration} if registration else {}),
                            "cash": observation["cash"],
                            "ledger_rows": ledger["ledger_rows"], "ledger_observed_at": ledger["observed_at"],
                        },
                        allow_debit_verified_in_delivery=allow_autonomous,
                    )

                return [] if submit(claim) else ["submissao_bloqueada"]
        finally:
            bot.close_popup(quiet=True)

    def _resolve(self, key: str, expected: str) -> dict:
        baseline = self.journal.submission_baseline(key)
        intent = self.journal.get(key)
        debit = True if "observed_checkout_debit_at" in intent else None
        aircraft_id = intent.get("observed_aircraft_id")
        if baseline is not None:
            company = baseline["company_id"]
            if (baseline.get("ledger_rows") and debit is None
                    and 0 <= time.time() - baseline["submitted_at"] <= MAX_WINDOW):
                try:
                    if self._company() == company:
                        ledger = read_checkout_ledger(self.bot, intent["checkout_cost"])
                        if ledger and self._company() == company:
                            debit = self.journal.observe_checkout_debit(key, ledger, company_id=company)
                except Exception:
                    # An unavailable ledger cannot prevent reading an independent receipt.
                    pass
            if baseline.get("registration") and aircraft_id is None:
                try:
                    roster = read_pilot_pending(self.bot, baseline=True)
                    if roster:
                        aircraft_id = self.journal.observe_checkout_aircraft(
                            key, roster, allow_late_unique_registration=True,
                        )
                except Exception:
                    # A failed fleet read must still leave the single submission reserved.
                    pass
            try:
                if callable(self.read_receipt) and self._company() == company:
                    evidence = self.read_receipt(self.journal.get(key), baseline)
                    if evidence and self._company() == company and self.journal.transition(
                        key, expected, "CONFIRMED", confirmation=evidence,
                    ):
                        return {"state": "CONFIRMED", "intent_key": key, "reasons": []}
            except Exception:
                # Browser failure, missing receipt and contradictory evidence
                # all leave the original single attempt reserved.
                pass
        if expected == "SUBMITTED":
            self.journal.transition(key, "SUBMITTED", "UNKNOWN")
        return {"state": "UNKNOWN", "intent_key": key, "reasons": ["pedido_ou_debito_sem_comprovacao"],
                "isolated_checkout_debit": debit, "observed_aircraft_id": aircraft_id}

    def reconcile(self, key: str) -> dict:
        """Read the recorded checkout after restart without sending another order."""
        with self._exclusive() as owner:
            if owner is None:
                return {"state": "BLOCKED", "reasons": ["executor_ocupado"]}
            intent = self.journal.get(key)
            if intent is None:
                raise KeyError("Intenção não encontrada no perfil.")
            if intent["state"] != "UNKNOWN":
                return {"state": intent["state"], "intent_key": key, "reasons": []}
            outcome = self._resolve(key, "UNKNOWN")
            if outcome.get("state") == "CONFIRMED":
                active = self.journal.active_cycle()
                if active:
                    self.journal.finish_cycle(active["cycle_id"], owner)
            return outcome


def _resolve_model_label(model_id: str) -> str:
    """Resolve a human-readable aircraft model name from market.json when available."""
    try:
        raw = json.loads((paths.current().data / "market.json").read_text(encoding="utf-8"))
        for row in raw.get("models") or ():
            if isinstance(row, dict) and str(row.get("id") or "") == str(model_id) and row.get("name"):
                return str(row["name"])
    except (OSError, ValueError, TypeError):
        pass
    return f"Modelo #{model_id}"


def _notify_aircraft_purchase(
    bot,
    *,
    plan: Mapping,
    registration: str | None = None,
    aircraft_id: str | None = None,
    isolated_debit: bool | None = None,
    state: str = "",
    delivery_confirmed: bool = False,
) -> bool:
    """Send a PT-BR Telegram alert under category='aircraft' without ever failing the caller."""
    notify_fn = getattr(bot, "notify", None)
    if not callable(notify_fn):
        return False
    try:
        model_label = _resolve_model_label(str(plan.get("model_id") or ""))
        hub_id = str(plan.get("hub_id") or "")
        origin_id = str(plan.get("origin_id") or hub_id)
        dest_id = str(plan.get("destination_id") or "")
        hub_code = game_code(hub_id) or hub_id
        origin_code = game_code(origin_id) or origin_id
        dest_code = game_code(dest_id) or dest_id
        cabin = plan.get("configuration_yjf") if isinstance(plan.get("configuration_yjf"), Mapping) else {}
        cabin_txt = (
            f"{int(cabin.get('y', 0))}Y / {int(cabin.get('j', 0))}J / {int(cabin.get('f', 0))}F"
            if cabin else "padrão"
        )
        cost = plan.get("checkout_cost") if plan.get("checkout_cost") is not None else plan.get("estimated_cost")
        cost_txt = f"US$ {int(cost):,}".replace(",", ".") if isinstance(cost, (int, float)) else "n/d"
        if delivery_confirmed:
            title = "✅ <b>Aeronave entregue e confirmada no hub</b>"
            status_line = "Entrega confirmada no hub com cabine validada."
        elif state == "CONFIRMED":
            title = "✅ <b>Aeronave comprada e confirmada</b>"
            status_line = "Compra e recibo confirmados no jogo."
        elif isolated_debit is True:
            title = "🛒 <b>Aeronave encomendada</b>"
            status_line = "Débito confirmado no extrato; aguardando entrega no hub."
        else:
            title = "🛒 <b>Aeronave encomendada</b>"
            status_line = "Pedido enviado ao jogo; aguardando conciliação e entrega."
        details = [f"<b>{esc(model_label)}</b>"]
        if registration:
            details.append(f"Matrícula: <code>{esc(registration)}</code>")
        if aircraft_id:
            details.append(f"ID: <code>{esc(aircraft_id)}</code>")
        lines = [
            title,
            " | ".join(details),
            f"Hub: <b>{esc(hub_code)}</b> | Rota planejada: <b>{esc(origin_code)} → {esc(dest_code)}</b>",
            f"Cabine: {esc(cabin_txt)} | Custo: <b>{esc(cost_txt)}</b>",
            esc(status_line),
        ]
        return bool(notify_fn("\n".join(lines), category="aircraft"))
    except Exception:  # noqa: BLE001 - notification must never interfere with order state
        return False


def reconcile_submitted_aircraft(bot) -> None:
    """Recover a real submission on the worker without issuing another order."""
    pending = InvestmentJournal.read_existing()["intents"]
    candidates = [intent for intent in pending if intent["kind"] == "aircraft"
                  and intent["state"] in ("SUBMITTED", "UNKNOWN")]
    if not candidates:
        return
    journal = InvestmentJournal()
    executor = AssistedAircraftOrder(journal, InvestmentPolicy.from_config(bot.config), bot,
                                    read_readiness=None)
    for intent in candidates:
        if bot.stopping:
            break
        prior_state = intent["state"]
        outcome = executor.reconcile(intent["intent_key"])
        updated = journal.get(intent["intent_key"]) or intent
        baseline = journal.submission_baseline(intent["intent_key"]) or {}
        if prior_state != "CONFIRMED" and outcome.get("state") == "CONFIRMED":
            history = journal.history(intent["intent_key"])
            last_ev = (history[-1].get("evidence") or {}) if history else {}
            if last_ev.get("source") in ("game_active_fleet_and_debit", "game_active_fleet_registration"):
                try:
                    PostDeliveryRoutingStore().mark_state(intent["intent_key"], "routed")
                except Exception:  # noqa: BLE001 - auxiliary routing state must not block confirmation
                    pass
            _notify_aircraft_purchase(
                bot,
                plan=updated,
                registration=baseline.get("registration"),
                aircraft_id=updated.get("observed_aircraft_id"),
                isolated_debit=True,
                state="CONFIRMED",
                delivery_confirmed=True,
            )
        elif (is_verified_in_delivery(updated)
                and isinstance(updated.get("configuration_yjf"), Mapping)
                and updated.get("hub_id") and updated.get("destination_id")):
            try:
                store = PostDeliveryRoutingStore()
                if not store.has_plan(intent["intent_key"]):
                    store.register_plan(
                        intent_key=str(intent["intent_key"]),
                        hub_id=str(updated["hub_id"]),
                        destination_id=str(updated["destination_id"]),
                        model_id=str(updated.get("model_id") or ""),
                        engine_id=str(updated.get("engine_id") or ""),
                        configuration_yjf=updated["configuration_yjf"],
                        registration=baseline.get("registration"),
                        aircraft_id=updated.get("observed_aircraft_id"),
                        optimal_pricing=bool(bot.config.get_bool("options", "optimal_ticket_pricing", False)),
                    )
            except Exception:  # noqa: BLE001 - auxiliary routing state must not block reconciliation
                pass


_GAME_ID_RE = re.compile(r"^[1-9][0-9]{0,13}$")


@dataclass(frozen=True)
class AssistedOrderRequest:
    """Validated one-shot operator-approved G3 pilot aircraft purchase request."""
    plan: dict
    company_id: str
    delivery_hub_id: str
    approval_key: str
    reserve: int

    @classmethod
    def from_payload(cls, payload: Mapping) -> "AssistedOrderRequest":
        required = {"plan", "company_id", "delivery_hub_id", "approval_key", "reserve"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise ValueError("Informe plan, company_id, delivery_hub_id, approval_key e reserve.")
        plan = payload["plan"]
        if not isinstance(plan, Mapping):
            raise ValueError("Plano inválido.")
        exact = _validated_plan(plan)
        if exact["kind"] != "aircraft" or "checkout_cost" not in exact or "configuration_yjf" not in exact:
            raise ValueError("A compra assistida G3 exige aeronave com cabine Y/J/F e custos discriminados.")
        company_id = payload["company_id"]
        delivery_hub_id = payload["delivery_hub_id"]
        approval_key = payload["approval_key"]
        reserve = payload["reserve"]
        if (type(company_id) is not str or not _GAME_ID_RE.fullmatch(company_id)
                or type(delivery_hub_id) is not str or not _GAME_ID_RE.fullmatch(delivery_hub_id)
                or type(approval_key) is not str or len(approval_key) != 64
                or type(reserve) is not int or reserve < 0):
            raise ValueError("Identificadores, chave de aprovação ou reserva inválidos.")
        return cls(
            plan=dict(plan),
            company_id=company_id,
            delivery_hub_id=delivery_hub_id,
            approval_key=approval_key,
            reserve=reserve,
        )


def _live_hangar_free(bot) -> int | None:
    stats_free = bot.stats().hangar_free if hasattr(bot, "stats") else None
    if type(stats_free) is int and stats_free >= 0:
        return stats_free
    obs_path = paths.current().data / "fleet_commitment_observations.json"
    try:
        raw = json.loads(obs_path.read_text(encoding="utf-8"))
        hangar = raw.get("passenger_hangar") if isinstance(raw, dict) else None
        if isinstance(hangar, dict) and type(hangar.get("free")) is int:
            return hangar["free"]
    except (OSError, ValueError):
        pass
    return None


def execute_assisted_g3_on_worker(
    bot, order_request: AssistedOrderRequest, *, allow_autonomous: bool = False,
) -> dict:
    """Execute one explicitly approved G3 (or G4 autonomous) purchase on the worker thread."""
    profile_id = paths.current().label
    policy = InvestmentPolicy.from_config(bot.config)
    journal = InvestmentJournal(profile_id=profile_id)
    plan = order_request.plan

    def read_readiness(intent: Mapping) -> dict | None:
        hangar_free = _live_hangar_free(bot)
        if type(hangar_free) is not int or hangar_free < 1:
            return None
        cash = bot.read_money()
        if type(cash) is not int or cash < 0:
            return None
        roster = read_pilot_pending(bot, baseline=True)
        if not roster or roster["company_id"] != order_request.company_id:
            return None
        pending_ids = sorted(row["id"] for row in roster["pending"]["rows"])
        pending_regs = {str(row.get("registration") or "").upper() for row in roster["pending"]["rows"]}
        # In AM4, repairs and A-checks debit upfront on scheduling; deduct any unsettled local ledger entry.
        open_commitments = sum(
            int(item["cost_usd"])
            for item in MaintenanceLedger().entries()
            if not item.get("settled") and (
                item.get("aircraft_id") in pending_ids or item.get("registration") in pending_regs
            )
        )
        now = time.time()
        return {
            "company_id": order_request.company_id,
            "profile_id": profile_id,
            "snapshot_id": intent["snapshot_id"],
            "observed_at": now,
            "origin_id": intent["origin_id"],
            "destination_id": intent["destination_id"],
            "cash": cash,
            "pending_ids": pending_ids,
            "commitments_verified": True,
            "pending_commitments": open_commitments,
            "delivery_hub_mapping": {
                "source": "game_owned_hub_crosswalk",
                "verified": True,
                "profile_id": profile_id,
                "snapshot_id": intent["snapshot_id"],
                "observed_at": now,
                "pairs": [{"airport_id": intent["hub_id"], "delivery_hub_id": order_request.delivery_hub_id}],
            },
            "model_available": True,
            "engine_available": True,
            "route_available": True,
            "route_feasible": True,
            "demand_verified": True,
            "capacity_available": True,
            "price_includes_engine": True,
        }

    executor = AssistedAircraftOrder(journal, policy, bot, read_readiness=read_readiness)
    result = executor.run(
        plan,
        company_id=order_request.company_id,
        delivery_hub_id=order_request.delivery_hub_id,
        approval_key=order_request.approval_key,
        reserve=order_request.reserve,
        allow_autonomous=allow_autonomous,
    )
    # Register post-delivery routing handoff as soon as an order is submitted or confirmed.
    if (result.get("state") in ("CONFIRMED", "SUBMITTED")
            or result.get("isolated_checkout_debit") is True
            or result.get("observed_aircraft_id")):
        key = result.get("intent_key")
        stored = journal.get(key) if key else None
        baseline = journal.submission_baseline(key) if key else None
        try:
            PostDeliveryRoutingStore().register_plan(
                intent_key=str(key or ""),
                hub_id=str(plan["hub_id"]),
                destination_id=str(plan["destination_id"]),
                model_id=str(plan["model_id"]),
                engine_id=str(plan["engine_id"]),
                configuration_yjf=plan["configuration_yjf"],
                registration=(baseline or {}).get("registration"),
                aircraft_id=result.get("observed_aircraft_id") or (stored or {}).get("observed_aircraft_id"),
                optimal_pricing=bool(bot.config.get_bool("options", "optimal_ticket_pricing", False)),
            )
            result["post_delivery_registered"] = True
        except Exception:  # noqa: BLE001 - never lose purchase result on auxiliary file error
            result["post_delivery_registered"] = False
        result["telegram_notified"] = _notify_aircraft_purchase(
            bot,
            plan=plan,
            registration=(baseline or {}).get("registration"),
            aircraft_id=result.get("observed_aircraft_id") or (stored or {}).get("observed_aircraft_id"),
            isolated_debit=result.get("isolated_checkout_debit"),
            state=str(result.get("state") or ""),
        )
    return result
