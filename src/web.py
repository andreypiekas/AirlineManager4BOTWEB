"""Web dashboard: the same statistics, log, controls and settings as the desktop window, in a browser.

A small stdlib HTTP server (no extra dependencies) runs in a daemon thread next to the bot. It serves
assets/web/index.html and a JSON API:

* GET  /api/status            snapshot of the dashboard (dashboard.snapshot) + last log id
* GET  /api/log?since=<id>    new log lines
* GET  /api/settings          tabs with their fields / switches, current values and help texts
* POST /api/settings          {"settings": {key: int}, "options": {key: bool}, "text": {key: str}}
* POST /api/control           {"action": "start" | "stop" | "run_now" | "quit"}  (quit: stop the bot and close
                              the program; used by scripts/web_parar.ps1)
* POST /api/admin/game-source-probe  authorized, read-only snapshot of the active game's DOM
* POST /api/admin/flight-history-probe  authorized, read-only structural history for one aircraft
* POST /api/admin/aircraft-order-preview  authorized, configured quote in the observation worker
* GET  /api/research/demand          scan progress or one observation by origin_id/destination_id
* POST /api/research/demand/request {"confirm": true} queues a read-only scan
* GET  /api/research/historical     historical origins and candidates filtered by distance, runway and cabin

Safety: by default it only listens on 127.0.0.1. To open it to the local network ([web] host = 0.0.0.0)
a token is required ([web] token in config/secrets.ini); without one the server stays on 127.0.0.1.
POSTs need the X-AM4 header (a cross-site page cannot send it) and, without a token, only local Host
names are accepted (no DNS rebinding). Credentials and Telegram secrets are never sent to the page.
"""
from __future__ import annotations

import hmac
import ipaddress
import json
import logging
import math
import os
import re
import sqlite3
import socket
import threading
import time
import urllib.request
from configparser import ConfigParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional
from urllib.parse import parse_qs, urlparse

import paths
from dashboard import snapshot, recent_verified_money, fleet_summary
from economy import AUTO_GOAL_LABEL, is_auto_goal, load_market, load_market_evidence, load_state
from i18n import language, t, tip
from route_registry import RouteRegistry, endpoint
from hub_registry import HubRegistry, build_hub_operations_view
from hub_expansion import HubExpansionRegistry
from engine_catalog import EngineCatalogRegistry
from hub_aircraft_research import HubAircraftResearchRegistry
from owned_hub_research_ingestion import OwnedHubResearchInputsRegistry
from owned_hub_research_feed import build_owned_hub_research_queue
from research_economics_preview import configured_price_assumptions
from route_detail_evidence import RouteDetailRegistry
from hub_recommendations import rank_next_aircraft
from investment_policy import AUDITED_POLICY_LIMITS, InvestmentPolicy, MODES, audited_policy_values
from investment_journal import InvestmentJournal
from native_demand_store import DemandStore
from historical_routes import HistoricalRoutes
from route_creation import has_pending_creation
from reroute import has_pending_reroute
from investment_plan_bridge import build_aircraft_intent_plan
from aircraft_order_preview import AircraftPreviewRequest
from assisted_aircraft_order import AssistedOrderRequest
from route_observation import RouteObservationRequest
from expansion_metrics import build_expansion_metrics
from portfolio_planner import compare_portfolio
from portfolio_planner import compare_audited_portfolio
from expansion_economics import rank_expansion_economics
from audited_economics_registry import AuditedEconomicsRegistry
from audited_game_snapshot import replay_external_research_page, replay_research_page, snapshot_summary
from planning_cycle import planning_cycle_summary
from expansion_feasibility import assess_expansion
from settings_schema import ALL_FIELDS, ALL_SWITCHES, OPTION_DEFAULTS, TABS, TEXT_SETTINGS, clamp_settings, parse_int
from assisted_approval_bridge import AssistedApprovalStore, build_readiness_semaphore
from cost_index_optimizer import recommend_cost_index
from fleet_replacement import evaluate_fleet_replacement
from flight_history_calibration import FlightHistoryCalibrator
from gamemode import EASY, REALISM
from maintenance_ledger import MaintenanceLedger, conservative_cash_summary
from post_delivery_routing import PostDeliveryRoutingStore
from staff_advisor import analyze_staff
from two_stage_screening import screen_native_demand

if TYPE_CHECKING:
    from bot import Bot
    from config import AppConfig
    from logsetup import LogBuffer

log = logging.getLogger("am4bot.app")

PAGE = Path("assets/web/index.html")
STATIC_ASSETS = {
    "/assets/cockpit120.css": (Path("assets/web/css/cockpit120.css"), "text/css; charset=utf-8"),
    "/assets/cockpit120.js": (Path("assets/web/js/cockpit120.js"), "application/javascript; charset=utf-8"),
}
COOKIE = "am4token"
MAX_BODY = 64 * 1024


def _local_investment_snapshot() -> dict:
    try:
        return {
            **InvestmentJournal.read_existing(since=time.time() - 86400),
            "read_only": True, "execution_available": False,
        }
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        return {
            "intents": [], "count": None, "estimated_exposure": None,
            "period_usage": None, "cycle_usage": None, "read_only": True, "execution_available": False,
            "blocking_reasons": ["diario_indisponivel"],
        }


def _local_investment_blockers(journal: dict) -> list[str]:
    reasons = list(journal.get("blocking_reasons", []))
    if journal.get("estimated_exposure") is None or journal.get("count") is None:
        reasons.append("diario_indisponivel")
    elif journal["count"] > 0:
        reasons.append("intencoes_locais_a_conciliar")
    try:
        if has_pending_creation():
            reasons.append("criacao_rota_a_conciliar")
        if has_pending_reroute():
            reasons.append("redirecionamento_a_conciliar")
    except OSError:
        reasons.append("diario_rotas_indisponivel")
    return list(dict.fromkeys(reasons))


def _block_local_investment(portfolio: dict, journal: dict) -> None:
    _block_portfolio(portfolio, _local_investment_blockers(journal))


def _block_portfolio(portfolio: dict, blockers: list[str]) -> None:
    if blockers:
        portfolio["blocking_reasons"] = list(dict.fromkeys([*portfolio["blocking_reasons"], *blockers]))
        portfolio["status"] = "inconclusivo"
        if "decision" in portfolio:
            portfolio["decision"] = "nao_comprar"


def _selected_aircraft_id(cfg) -> str | None:
    """Resolve the configured model exactly; an unresolved selection excludes every candidate."""
    goal = cfg.get("settings", "goal_model", "") if cfg.get_bool("options", "save_for_goal", False) else ""
    if goal and is_auto_goal(goal):
        return None
    name = (goal or cfg.get("settings", "aircraft_model", "")).strip().casefold()
    if not name:
        return None
    market = load_market_evidence()
    if market.get("fresh") is not True:
        return ""
    models = market["models"]
    matches = [str(row.get("id")) for row in models if row["name"].strip().casefold() == name]
    if len(matches) != 1 or not re.fullmatch(r"[1-9][0-9]{0,11}", matches[0]):
        return ""
    return matches[0] if sum(str(row.get("id")) == matches[0] for row in models) == 1 else ""


def _current_audited_finance_blockers(bot, evaluation: dict, record: dict, journal: dict,
                                      controls: dict, passenger_hangar: dict,
                                      cash_limits: dict) -> list[str]:
    """Require the audited snapshot to agree with the current account and ledger."""
    blockers = []
    money, observed_at = recent_verified_money(bot)
    cash = evaluation["provenance"]["cash"]
    previous_stamps = [cash["observed_at"]]
    for key in ("captured_observed_at", "live_observed_at"):
        stamp = cash_limits.get(key)
        if stamp is not None:
            previous_stamps.append(stamp)
    if (type(money) is not int or money < 0 or type(observed_at) not in (int, float)
            or not math.isfinite(observed_at) or observed_at < max(previous_stamps)):
        blockers.append("saldo_vivo_a_confirmar")
    elif money != cash["value"]["available"]:
        blockers.append("saldo_vivo_divergente_a3")
    # A new confirmation may alter the balance, hangar, fleet and spending
    # controls even if the current balance happens to equal the old amount.
    last_confirmed = journal["period_usage"]["last_confirmed_at"]
    if last_confirmed is not None:
        if type(last_confirmed) not in (int, float) or not math.isfinite(last_confirmed):
            blockers.append("diario_indisponivel")
        else:
            evidence = {**record["portfolio_evidence"], "controls": controls}
            timestamps = [row["observed_at_oldest"] for row in record["evaluations"]]
            for group in ("controls", "confidence_evidence", "diversification_evidence"):
                timestamps.extend(proof["observed_at"] for proof in evidence.get(group, {}).values())
            timestamps.append(passenger_hangar["observed_at"])
            if any(last_confirmed > stamp for stamp in timestamps):
                blockers.append("snapshot_anterior_compra_confirmada")
    return blockers


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


class _ExclusiveServer(ThreadingHTTPServer):
    """The port belongs to one program only. On Windows SO_REUSEADDR (http.server's default) lets a second
    program bind a port that is already listening, so a second bot would not notice the first one."""

    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def instance_answers(port: int, token: str = "", host: str = "127.0.0.1") -> bool:
    """True when a copy of the bot (desktop app or web mode) answers on this dashboard port."""
    request = urllib.request.Request(f"http://{host}:{port}/api/status", headers={"X-Token": token})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # never through a system proxy
    try:
        with opener.open(request, timeout=1.5) as response:
            return "state_key" in json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return False


def other_hosts(cfg: "AppConfig") -> list[str]:
    """[web] remote_instances: other machines that may run the same profiles (for example the Raspberry)."""
    return [host.strip() for host in cfg.get("web", "remote_instances", "").split(",") if host.strip()]


def running_instance(cfg: "AppConfig", include_local: bool = True) -> Optional[str]:
    """Where another copy of this profile's bot already runs ("127.0.0.1" or a remote host), else None.
    Two copies would fight over the same airline (and, on one machine, the same Chrome profile), so the
    second one must not start its bot. *include_local* False skips this machine (our own dashboard)."""
    port, token = cfg.get_int("web", "port", 8744), cfg.web_token
    for host in (["127.0.0.1"] if include_local else []) + other_hosts(cfg):
        if instance_answers(port, token, host):
            return host
    return None


def profile_token(profile: paths.Profile) -> str:
    parser = ConfigParser(interpolation=None)
    parser.read(profile.secrets, encoding="utf-8")
    return parser.get("web", "token", fallback="").strip()


def profile_running(profile: paths.Profile) -> bool:
    return instance_answers(profile.port(), profile_token(profile))


class WebDashboard:
    def __init__(self, bot: "Bot", cfg: "AppConfig", buffer: "LogBuffer",
                 restart_in: Callable[[], Optional[int]] = lambda: None,
                 start_bot: Optional[Callable[[], None]] = None,
                 on_quit: Optional[Callable[[], None]] = None):
        self.bot = bot
        self.cfg = cfg
        self.buffer = buffer
        self.restart_in = restart_in
        self.start_bot = start_bot or bot.start
        self.on_quit = on_quit
        self.server: Optional[ThreadingHTTPServer] = None
        self.url = ""
        self._screening_lock = threading.Lock()
        self._screening_cache: dict[tuple, tuple[float, dict]] = {}
        self._hub_expansion_lock = threading.Lock()
        self._hub_expansion_cache: dict[str, tuple[float, dict]] = {}
        self._external_ranking_cache: dict[tuple, tuple[float, dict]] = {}

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> bool:
        host = self.cfg.get("web", "host", "127.0.0.1") or "127.0.0.1"
        port = self.cfg.get_int("web", "port", 8744)
        if not _is_loopback(host) and not self.cfg.web_token:
            log.warning("Web: para permitir acesso pela rede local, configure [web] token em config/secrets.ini; "
                        "por enquanto, somente 127.0.0.1 será utilizado.")
            host = "127.0.0.1"
        try:
            self.server = _ExclusiveServer((host, port), self._handler())
        except OSError as exc:
            if running_instance(self.cfg):
                log.warning("Já existe outro Airline Manager 4 Bot em execução (painel web em http://127.0.0.1:%s/).", port)
            else:
                log.warning("Web: não foi possível abrir a porta %s (%s).", port, exc.strerror or exc)
            return False
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, name="am4web", daemon=True).start()
        shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        self.url = f"http://{shown}:{port}/"
        log.info("Painel web em %s%s", self.url, " (acessível também pela rede local mediante token)" if not _is_loopback(host) else "")
        return True

    def stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    # ------------------------------------------------------------------ data
    def status(self) -> dict:
        data = snapshot(self.bot, self.cfg, load_state(), load_market(), self.restart_in())
        data["profile"] = None if self.cfg.profile.is_main else self.cfg.profile.label
        lines = self.buffer.since(0)
        data["log_last"] = lines[-1]["id"] if lines else 0
        return data

    def routes(self) -> dict:
        """Thread-safe report; this endpoint never operates the Selenium driver."""
        report = RouteRegistry().snapshot(
            allow_duplicates=self.cfg.get_bool("options", "allow_duplicate_routes", False),
        )
        stats_reader = getattr(self.bot, "stats", None)
        if callable(stats_reader):
            report["fleet_counts"] = fleet_summary(stats_reader())
        return report

    def hubs(self) -> dict:
        """Serve the last game-confirmed inventory without opening Selenium."""
        routes = self.routes()
        report = HubRegistry().snapshot(routes)
        report["operations"] = build_hub_operations_view(report, routes)
        report["fleet_counts"] = fleet_summary(self.bot.stats())
        return report

    def hub_expansion(self, *, owned_inventory: dict | None = None,
                      owned_research: dict | None = None) -> dict:
        """Compare candidate hubs against a recently verified balance (TTL-cached 60s when unfiltered)."""
        use_cache = owned_inventory is None and owned_research is None
        profile_key = paths.current().label
        lock = getattr(self, "_hub_expansion_lock", None)
        cache = getattr(self, "_hub_expansion_cache", None)
        if use_cache and lock is not None and cache is not None:
            with lock:
                cached = cache.get(profile_key)
                if cached is not None and 0 <= time.time() - cached[0] <= 60.0:
                    return cached[1]
        if owned_inventory is None:
            owned_inventory = self.hubs()
        capture = snapshot_summary()
        capture_id = capture.get("snapshot_id") if capture.get("status") == "parcial" else None
        captured_inventory = capture.get("owned_inventory") if capture_id else None
        owned = {hub["id"] for hub in owned_inventory["hubs"]}
        live_ownership_verified = owned_inventory.get("hub_catalog_fresh") is True
        ownership_verified = live_ownership_verified
        if captured_inventory is not None:
            captured_owned = {hub["id"] for hub in captured_inventory["hubs"]}
            ownership_verified = not live_ownership_verified or owned == captured_owned
            if not ownership_verified:
                # Exclude any hub currently reported as owned while waiting for
                # a capture that reconciles the two inventories.
                owned |= captured_owned
                captured_inventory = None
            else:
                owned = captured_owned
        cash, observed_at = recent_verified_money(self.bot)
        report = HubExpansionRegistry().snapshot(
            cash=cash,
            reserve=self.cfg.get_int("settings", "cash_reserve", 0),
            owned_hub_ids=owned,
            external_ownership_verified=ownership_verified,
        )
        report["cash_observed_at"] = observed_at
        if owned_research is None:
            recommendations_reader = getattr(self, "hub_recommendations", None)
            owned_research = recommendations_reader() if callable(recommendations_reader) else {}
        report["planning_snapshot_id"] = capture_id
        report["planning_owned_inventory"] = captured_inventory
        report["expansion_decision"] = assess_expansion(
            captured_inventory,
            owned_research,
            owned_research.get("portfolio") if isinstance(owned_research, dict) else None,
            report,
            coverage=owned_research.get("opportunity_coverage")
            if isinstance(owned_research, dict) else None,
            profile_id=paths.current().label,
            snapshot_id=capture_id,
            require_snapshot_scope=True,
            policy=InvestmentPolicy.from_config(self.cfg),
        )
        if use_cache and lock is not None and cache is not None:
            with lock:
                cache[profile_key] = (time.time(), report)
        return report

    def external_hub_ranking(self, *, limit: int = 25) -> dict:
        """Fast SQLite + hub_expansion.json ranking of top candidate new hubs."""
        from external_hub_ranking import rank_external_hubs

        market = load_market()
        goal = (self.cfg.get("settings", "goal_model", "") or "").strip()
        chosen = next((m for m in market if isinstance(m, dict)
                       and str(m.get("name", "")).casefold() == goal.casefold()), None)
        if chosen is None:
            chosen = next((m for m in market if isinstance(m, dict)
                           and str(m.get("name", "")).casefold() == "a380-800"), None)
        if chosen is None and market:
            chosen = max((m for m in market if isinstance(m, dict)),
                         key=lambda m: int(m.get("capacity") or 0), default=None)
        if chosen is None:
            chosen = {"name": "A380-800", "capacity": 600, "range": 14500, "runway": 9680,
                      "speed": 945, "fuel": 21.5, "price": 215_629_503}

        stats = self.bot.stats()
        mode = REALISM if (stats.mode or "").casefold().startswith("real") else EASY
        fuel_price = float(stats.fuel_price or self.cfg.get_int("settings", "fuel_price_good", 650) or 650)
        co2_price = float(stats.co2_price or self.cfg.get_int("settings", "co2_price_good", 125) or 125)
        use_optimal = self.cfg.get_bool("options", "optimal_ticket_pricing", False)
        allow_stop = self.cfg.get_bool("options", "route_stopover", False)
        cache_key = (
            paths.current().label, str(chosen.get("name") or ""), mode.key,
            int(round(fuel_price)), int(round(co2_price)), use_optimal, allow_stop, int(limit),
        )
        lock = getattr(self, "_hub_expansion_lock", None)
        cache = getattr(self, "_external_ranking_cache", None)
        if lock is not None and cache is not None:
            with lock:
                cached = cache.get(cache_key)
                if cached is not None and 0 <= time.time() - cached[0] <= 120.0:
                    return cached[1]
        hubs_snap = HubRegistry().snapshot().get("hubs") or []
        owned_ids = [str(h["id"]) for h in hubs_snap if isinstance(h, dict) and h.get("id")]
        res = rank_external_hubs(
            model=chosen,
            owned_hub_ids=owned_ids,
            mode=mode,
            fuel_price=fuel_price,
            co2_price=co2_price,
            load_factor=max(0.5, min(1.0, float(self.bot.load_factor()))),
            optimal_pricing=use_optimal,
            allow_stopover=allow_stop,
            limit=limit,
        )
        if lock is not None and cache is not None:
            with lock:
                cache[cache_key] = (time.time(), res)
        return res

    def fleet_automation(self) -> dict:
        from dispatch_profitability import load_profitability_report
        from fleet_automation import build_fleet_automation_report
        from route_reprice import RouteRepriceStore

        rep = build_fleet_automation_report()
        rep["route_options"] = {
            "route_stopover": self.cfg.get_bool("options", "route_stopover", True),
            "optimal_ticket_pricing": self.cfg.get_bool("options", "optimal_ticket_pricing", False),
            "auto_reprice_routes": self.cfg.get_bool("options", "auto_reprice_routes", False),
            "skip_unprofitable_departures": self.cfg.get_bool("options", "skip_unprofitable_departures", False),
            "min_dispatch_profit_usd": self.cfg.get_int("settings", "min_dispatch_profit_usd", 0),
        }
        rep["reprice_state"] = RouteRepriceStore().load()
        rep["dispatch_profitability"] = load_profitability_report()
        return rep

    def update_fleet_automation(self, payload: dict) -> tuple[int, dict]:
        from fleet_automation import FleetAutomationStore

        try:
            FleetAutomationStore().save_plan(payload)
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        return HTTPStatus.OK, {
            "ok": True,
            "message": "Configurações de hangar automático e troca de modelo salvas com sucesso.",
            "automation": self.fleet_automation(),
        }

    def external_hub_research(self, *, research_offset: int = 0,
                              research_fingerprint: str | None = None) -> dict:
        """Serve external combinations from the worker's audited capture."""
        return replay_external_research_page(offset=research_offset, expected_fingerprint=research_fingerprint)

    def hub_recommendations(self, *, research_offset: int = 0,
                            research_fingerprint: str | None = None) -> dict:
        """Rank proven research for owned hubs using independent cached reads."""
        routes = self.routes()
        cash, observed_at = recent_verified_money(self.bot)
        inventory = HubRegistry().snapshot(routes)
        verified_scenarios = HubAircraftResearchRegistry().snapshot()
        pending_inputs = OwnedHubResearchInputsRegistry().snapshot(verified=verified_scenarios)
        engines = EngineCatalogRegistry().snapshot()
        # Replace embedded proofs with the independent route-detail registry.
        # A failed subsequent read must revoke any previously cached detail.
        details = RouteDetailRegistry().enrich([
            {"origin_id": row["origin"].get("id") if isinstance(row.get("origin"), dict) else None,
             "destination_id": row["destination"].get("id") if isinstance(row.get("destination"), dict) else None}
            for row in verified_scenarios
        ])
        verified_scenarios = [
            {**{key: value for key, value in row.items() if key != "route_detail"},
             **({"route_detail": sample["route_detail"]} if "route_detail" in sample else {})}
            for row, sample in zip(verified_scenarios, details)
        ]
        report = rank_next_aircraft(
            inventory,
            [*verified_scenarios, *pending_inputs],
            route_report=routes,
            cash=cash,
            cash_observed_at=observed_at,
            reserve=self.cfg.get_int("settings", "cash_reserve", 0),
            engine_catalog=engines,
        )
        report["research_ingestion"] = {
            "saved_verified_scenarios": len(verified_scenarios),
            "saved_pending_inputs": len(pending_inputs),
            "coverage": "partial", "read_only": True,
        }
        report["engine_order_list_coverage"] = engines.get("order_list_coverage")
        report["fleet_commitment_observations"] = inventory.get("fleet_commitment_observations")
        report["fleet_route_reconciliation"] = inventory.get("fleet_route_reconciliation")
        report["finance_observations"] = inventory.get("finance_observations")
        owned_ids = {hub["id"] for hub in inventory.get("hubs", [])
                     if isinstance(hub, dict) and isinstance(hub.get("id"), str)}
        demand_snapshot = HubExpansionRegistry().demand_research_snapshot(owned_ids)
        stats_reader = getattr(self.bot, "stats", None)
        report["research_queue"] = build_owned_hub_research_queue(
            inventory,
            demand_snapshot["samples"],
            load_market_evidence(),
            engines=engines,
            hub_progress=demand_snapshot["hub_progress"],
            offset=research_offset,
            expected_fingerprint=research_fingerprint,
            operating_market_stats=stats_reader() if callable(stats_reader) else None,
            preview_margin=max(0, min(100, self.cfg.get_int("investment", "preview_margin_pct", 10))) / 100,
            configured_prices=configured_price_assumptions(self.cfg),
            route_report=routes,
        )
        investment_policy = InvestmentPolicy.from_config(self.cfg)
        report["investment_policy"] = investment_policy.report()
        report["investment_journal"] = _local_investment_snapshot()
        report["portfolio"] = compare_portfolio(
            report,
            known_local_commitments=report["investment_journal"]["estimated_exposure"],
            local_period_usage=report["investment_journal"].get("period_usage"),
            max_daily_spend=(investment_policy.max_daily_spend
                             if investment_policy.enabled and investment_policy.max_daily_spend > 0 else None),
            max_acquisitions_per_day=(investment_policy.max_acquisitions_per_day
                                      if investment_policy.enabled and investment_policy.max_acquisitions_per_day > 0 else None),
            max_single_investment=(investment_policy.max_single_investment
                                   if investment_policy.enabled and investment_policy.max_single_investment > 0
                                   else None),
            min_daily_profit=investment_policy.min_daily_profit if investment_policy.enabled else 0,
            max_payback_days=(investment_policy.max_payback_days
                              if investment_policy.enabled and investment_policy.max_payback_days > 0
                              else None),
            profit_weight=investment_policy.profit_weight,
            efficiency_weight=investment_policy.efficiency_weight,
            return_weight=investment_policy.return_weight,
            risk_weight=investment_policy.risk_weight,
            confidence_weight=investment_policy.confidence_weight,
            diversification_weight=investment_policy.diversification_weight,
            policy_valid=investment_policy.valid,
        )
        _block_local_investment(report["portfolio"], report["investment_journal"])
        return report

    def investment_metrics(self) -> tuple[int, dict]:
        """Expose local investment history and proven research without game mutations."""
        try:
            journal = InvestmentJournal()
            try:
                research = self.hub_recommendations()
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                research = None
            try:
                audited = self.audited_expansion() if not journal.simulation else None
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError):
                audited = None
            metrics = build_expansion_metrics(
                journal, opportunity_report=research, audited_report=audited,
            )
            if not journal.simulation:
                metrics["worker_planning"] = planning_cycle_summary()
            return HTTPStatus.OK, metrics
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            return HTTPStatus.SERVICE_UNAVAILABLE, {
                "read_only": True,
                "status": "diario_indisponivel",
                "message": "Não foi possível auditar o diário de investimentos.",
            }

    def audited_expansion(self) -> dict:
        """Expose A3/A4 accounting from independently stored game evidence."""
        record = AuditedEconomicsRegistry().snapshot()
        policy = InvestmentPolicy.from_config(self.cfg)
        proof = record["portfolio_evidence"]
        evaluations = record["evaluations"]
        game_snapshot = snapshot_summary()
        snapshot_id = record["snapshot_id"] or game_snapshot.get("snapshot_id") or ""
        matching_capture = (game_snapshot["status"] == "parcial" and bool(snapshot_id)
                            and game_snapshot.get("snapshot_id") == snapshot_id)
        scopes = game_snapshot.get("scopes", {}) if matching_capture else {}
        fleet_verified = scopes.get("fleet") is True
        research_verified = (proof.get("research_coverage_verified") is True
                             and all(scopes.get(scope) is True for scope in
                                     ("hubs", "routes", "models", "engines", "prices")))
        stored_controls = proof.get("controls")
        controls = dict(stored_controls) if isinstance(stored_controls, dict) else {}
        current_reserve = self.cfg.get_int("settings", "cash_reserve", -1)
        if matching_capture and "policy_controls" in game_snapshot:
            # Policy is local configuration, captured with the game snapshot.
            # Never reuse a previous policy control after its value changes.
            current_policy = audited_policy_values(policy, current_reserve)
            for name in AUDITED_POLICY_LIMITS:
                controls.pop(name, None)
                captured = game_snapshot["policy_controls"].get(name)
                if captured is not None and captured["value"] == current_policy.get(name):
                    controls[name] = captured
        controls.pop("unrouted_aircraft_count", None)
        if fleet_verified and game_snapshot.get("unrouted_aircraft_control") is not None:
            controls["unrouted_aircraft_count"] = game_snapshot["unrouted_aircraft_control"]
        passenger_hangar = game_snapshot.get("passenger_hangar_control") if matching_capture else None
        journal = _local_investment_snapshot()
        try:
            live_cash = recent_verified_money(self.bot)
        except (AttributeError, TypeError, ValueError, OverflowError):
            live_cash = (None, None)
        portfolio = compare_audited_portfolio(
            evaluations,
            aircraft_budget_mode=self.cfg.get("investment", "aircraft_budget_mode", "fixed"),
            selected_model_id=_selected_aircraft_id(self.cfg),
            profile_id=paths.current().label,
            snapshot_id=snapshot_id,
            controls=controls,
            passenger_hangar=passenger_hangar,
            confidence_evidence=proof.get("confidence_evidence"),
            diversification_evidence=proof.get("diversification_evidence"),
            coverage_snapshot=proof.get("coverage_snapshot"),
            fleet_coverage_verified=fleet_verified,
            research_coverage_verified=research_verified,
            commitments_verified=proof.get("commitments_verified") is True,
            current_cash_reserve=current_reserve,
            max_daily_spend=policy.max_daily_spend,
            max_cycle_spend=policy.max_cycle_spend,
            max_acquisitions_per_day=policy.max_acquisitions_per_day,
            local_journal=journal,
            historical_investment_spending=(game_snapshot.get("historical_investment_spending")
                                            if matching_capture else None),
            captured_cash=game_snapshot.get("cash_control") if matching_capture else None,
            live_cash=live_cash,
            require_independent_cash=True,
            max_single_investment=(policy.max_single_investment
                                   if policy.enabled and policy.max_single_investment > 0 else None),
            min_daily_profit=policy.min_daily_profit,
            max_payback_days=policy.max_payback_days or None,
            profit_weight=policy.profit_weight,
            efficiency_weight=policy.efficiency_weight,
            return_weight=policy.return_weight,
            risk_weight=policy.risk_weight,
            confidence_weight=policy.confidence_weight,
            diversification_weight=policy.diversification_weight,
            policy_valid=policy.valid and policy.enabled,
        )
        if record["status"] == "registro_invalido":
            portfolio["blocking_reasons"].append("registro_a3_invalido")
            portfolio["status"] = "inconclusivo"
            portfolio["decision"] = "nao_comprar"
        _block_local_investment(portfolio, journal)
        # A fresh capture supersedes the economic proof even when the balance
        # is unchanged. Keep historical evaluations visible for diagnosis.
        if game_snapshot["status"] == "registro_invalido":
            _block_portfolio(portfolio, ["coleta_jogo_invalida"])
        elif game_snapshot["status"] == "expirado":
            _block_portfolio(portfolio, ["coleta_jogo_expirada"])
        elif game_snapshot["status"] == "sem_coleta":
            _block_portfolio(portfolio, ["coleta_jogo_ausente"])
        elif (record["snapshot_id"]
              and game_snapshot.get("snapshot_id") != record["snapshot_id"]):
            _block_portfolio(portfolio, ["snapshot_a3_divergente_coleta"])
        purchase_plan = None
        purchase_plan_blockers = []
        if portfolio.get("decision") == "sugestao_para_analise":
            winner = portfolio.get("best")
            economics_id = winner.get("economics_id") if isinstance(winner, dict) else None
            matches = [
                row for row in evaluations
                if isinstance(row, dict) and isinstance(economics_id, str)
                and row.get("economics_id") == economics_id
            ]
            if len(matches) != 1:
                purchase_plan_blockers.append("economia_a3_vencedora_ausente_ou_ambigua")
            else:
                try:
                    finance_blockers = _current_audited_finance_blockers(
                        self.bot, matches[0], record, journal, controls, passenger_hangar,
                        portfolio.get("cash_limits", {}),
                    )
                except (AttributeError, ValueError, TypeError, KeyError, OverflowError):
                    finance_blockers = ["conciliacao_financeira_a_confirmar"]
                _block_portfolio(portfolio, finance_blockers)
                purchase_plan_blockers.extend(finance_blockers)
                if not finance_blockers:
                    try:
                        purchase_plan = build_aircraft_intent_plan(portfolio, matches[0])
                    except (ValueError, TypeError, KeyError) as exc:
                        purchase_plan_blockers.append(str(exc))
        else:
            purchase_plan_blockers.extend(portfolio.get("blocking_reasons") or [])
            if not purchase_plan_blockers:
                purchase_plan_blockers.append("nenhum_plano_elegivel")
        ranking = rank_expansion_economics(evaluations)
        return {
            "status": record["status"], "snapshot_id": record["snapshot_id"],
            "profile_id": paths.current().label,
            "game_observation_snapshot": game_snapshot,
            "evaluation_count": len(evaluations),
            "evaluations": evaluations,
            "a3_ranking": ranking,
            "portfolio": portfolio,
            "purchase_plan_preview": purchase_plan,
            "purchase_plan_blockers": purchase_plan_blockers,
            "read_only": True, "execution_available": False,
        }

    def game_source_probe(self) -> tuple[int, dict]:
        """Ask the bot worker to read its own game session during an idle wait."""
        return self._admin_probe_result(self.bot.request_game_source_probe)

    def flight_history_probe(self, aircraft_id: str) -> tuple[int, dict]:
        """Inspect one aircraft's history through the existing Selenium owner."""
        return self._admin_probe_result(lambda: self.bot.request_flight_history_probe(aircraft_id))

    def aircraft_order_preview(self, payload: dict) -> tuple[int, dict]:
        """Check a one-unit quote through the authenticated browser owner."""
        try:
            preview = AircraftPreviewRequest.from_payload(payload)
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        return self._admin_probe_result(lambda: self.bot.request_aircraft_order_preview(preview))

    def route_observation(self, payload: dict) -> tuple[int, dict]:
        try:
            routes = RouteObservationRequest.from_payload(payload)
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        return self._admin_probe_result(lambda: self.bot.request_route_observation(routes))

    def staff_training(self) -> dict:
        from staff_training import build_training_report
        return build_training_report()

    def update_staff_training(self, payload: dict) -> tuple[int, dict]:
        from staff_training import StaffTrainingStore, build_training_report
        try:
            StaffTrainingStore().save_plan(payload)
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        return HTTPStatus.OK, {
            "ok": True,
            "message": "Plano de distribuição de pontos de treinamento salvo.",
            "training": build_training_report(),
        }

    def refresh_staff_training(self) -> tuple[int, dict]:
        return self._admin_probe_result(lambda: self.bot.request_staff_training_refresh())

    def boost_temp_reroute(self) -> dict:
        from boost_temp_reroute import BoostTempRerouteStore
        return BoostTempRerouteStore().report()

    def update_boost_temp_reroute(self, payload: dict) -> tuple[int, dict]:
        from boost_temp_reroute import BoostTempRerouteStore
        try:
            store = BoostTempRerouteStore()
            store.save_plan(payload)
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        return HTTPStatus.OK, {
            "ok": True,
            "message": "Configurações de troca temporária de rota (boost 4x) salvas.",
            "boost_reroute": store.report(),
        }

    def request_boost_temp_reroute_restore(self, payload: dict) -> tuple[int, dict]:
        from boost_temp_reroute import BoostTempRerouteStore
        aircraft_id = str(payload.get("aircraft_id") or "").strip() or None
        if aircraft_id is not None and not re.fullmatch(r"[0-9]{1,14}", aircraft_id):
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "ID de aeronave inválido."}
        store = BoostTempRerouteStore()
        marked = store.mark_restore_requested(aircraft_id)
        if marked == 0:
            return HTTPStatus.OK, {
                "ok": True,
                "marked": 0,
                "message": "Nenhuma rota temporária ativa para restaurar.",
                "boost_reroute": store.report(),
            }
        return HTTPStatus.OK, {
            "ok": True,
            "marked": marked,
            "message": f"Restauração agendada para {marked} aeronave(s) assim que pousarem no hub de origem.",
            "boost_reroute": store.report(),
        }

    def maintenance_batch(self) -> dict:
        from maintenance_batch import MaintenanceBatchStore

        fleet = self.bot.recent_fleet(max_age=3600) if hasattr(self.bot, "recent_fleet") else None
        repair_at = self.cfg.get_int("settings", "repair_wear_pct", 50)
        check_at = self.cfg.get_int("settings", "check_hours_min", 10)
        return MaintenanceBatchStore().report(
            fleet=fleet,
            repair_wear_pct=repair_at,
            check_hours_min=check_at,
        )

    def update_maintenance_batch(self, payload: dict) -> tuple[int, dict]:
        from maintenance_batch import MaintenanceBatchStore

        try:
            store = MaintenanceBatchStore()
            store.save_plan(payload)
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        return HTTPStatus.OK, {
            "ok": True,
            "message": "Configurações de manutenção em massa salvas.",
            "maintenance_batch": self.maintenance_batch(),
        }

    def start_maintenance_batch(self, payload: dict) -> tuple[int, dict]:
        from maintenance_batch import MaintenanceBatchStore

        mode = str(payload.get("mode") or "both").strip().lower()
        scope = str(payload.get("scope") or "all").strip().lower()
        hold_departures = bool(payload.get("hold_departures", True))
        max_hold_minutes = payload.get("max_hold_minutes")
        try:
            store = MaintenanceBatchStore()
            wave = store.start_wave(
                mode=mode,
                scope=scope,
                hold_departures=hold_departures,
                max_hold_minutes=max_hold_minutes,
                source="manual",
            )
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        if hasattr(self.bot, "run_now"):
            try:
                self.bot.run_now()
            except Exception:  # noqa: BLE001
                pass
        return HTTPStatus.OK, {
            "ok": True,
            "message": "Onda de manutenção em massa iniciada! O bot já foi acionado para o próximo ciclo.",
            "wave": wave,
            "maintenance_batch": self.maintenance_batch(),
        }

    def cancel_maintenance_batch(self) -> tuple[int, dict]:
        from maintenance_batch import MaintenanceBatchStore

        cancelled = MaintenanceBatchStore().cancel_wave()
        if cancelled is None:
            return HTTPStatus.OK, {
                "ok": True,
                "message": "Nenhuma onda de manutenção ativa para cancelar.",
                "maintenance_batch": self.maintenance_batch(),
            }
        if hasattr(self.bot, "run_now"):
            try:
                self.bot.run_now()
            except Exception:  # noqa: BLE001
                pass
        return HTTPStatus.OK, {
            "ok": True,
            "message": "Onda de manutenção cancelada e decolagens normais liberadas.",
            "maintenance_batch": self.maintenance_batch(),
        }

    def delivery_hub_options(self, payload: dict) -> tuple[int, dict]:
        model_id = payload.get("model_id", "2")
        if (not set(payload) <= {"model_id"} or type(model_id) is not str
                or re.fullmatch(r"[1-9][0-9]{0,11}", model_id) is None):
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Informe um ID de modelo válido."}
        return self._admin_probe_result(lambda: self.bot.request_delivery_hub_options(model_id))

    def assisted_aircraft_order(self, payload: dict) -> tuple[int, dict]:
        """Dispatch one explicitly approved G3 pilot order through the browser owner."""
        try:
            order = AssistedOrderRequest.from_payload(payload)
        except ValueError as exc:
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        return self._admin_probe_result(lambda: self.bot.request_assisted_aircraft_order(order))

    @staticmethod
    def _admin_probe_result(request: Callable[[], tuple[str, Optional[dict]]]) -> tuple[int, dict]:
        try:
            result, report = request()
            if result == "ok" and isinstance(report, dict):
                return HTTPStatus.OK, {"ok": True, "report": report}
            if result == "busy":
                return HTTPStatus.CONFLICT, {
                    "ok": False, "message": "Bot ocupado. Tente novamente entre os ciclos."
                }
            if result == "timeout":
                return HTTPStatus.GATEWAY_TIMEOUT, {
                    "ok": False, "message": "Tempo limite do diagnóstico excedido."
                }
        except Exception:
            # The HTTP boundary never logs exceptions or sensitive driver details.
            pass
        return HTTPStatus.SERVICE_UNAVAILABLE, {
            "ok": False, "message": "Não foi possível consultar a sessão atual."
        }

    def update_routes(self, payload: dict) -> tuple[bool, str]:
        """Manual registry corrections are auditable and never change routes in-game."""
        if payload.get("action") != "register":
            return False, "Ação de controle de rotas desconhecida."
        aircraft_id = str(payload.get("aircraft_id") or "").strip()[:64]
        registration = str(payload.get("registration") or "").strip()[:80]
        model = str(payload.get("model") or "").strip()[:100]
        origin = endpoint(str(payload.get("origin_id") or "")[:20],
                          str(payload.get("origin_code") or "")[:12],
                          str(payload.get("origin_name") or "")[:100])
        destination = endpoint(str(payload.get("destination_id") or "")[:20],
                               str(payload.get("destination_code") or "")[:12],
                               str(payload.get("destination_name") or "")[:100])
        if not aircraft_id or not RouteRegistry().record(
            aircraft_id, registration, model, origin, destination, source="registro_manual"
        ):
            return False, "Informe a identificação da aeronave e ambos os aeroportos."
        return True, "Relação registrada no controle local. A rota no jogo não foi alterada."

    def settings(self) -> dict:
        cfg = self.cfg
        tabs = []
        for name, icon, fields, switches in TABS:
            tabs.append({
                "key": name, "name": t(name), "icon": icon,
                "fields": [{"key": k, "label": t(label), "value": cfg.get_int("settings", k), "help": tip(k) or ""}
                           for k, label in fields],
                "switches": [{"key": k, "label": t(label), "help": tip(k) or "",
                              "value": cfg.get_bool("options", k, OPTION_DEFAULTS.get(k, False))}
                             for k, label in switches],
            })
        goal = cfg.get("settings", "goal_model")
        # Expor todos os modelos encontrados no mercado, inclusive aeronaves
        # pequenas: a seleção de compra não pode ficar limitada a 100 assentos.
        model_names = sorted({m["name"].strip() for m in load_market()
                              if isinstance(m.get("name"), str) and m["name"].strip()},
                             key=str.casefold)
        text = [{"key": k, "label": t(label), "help": tip(k) or "",
                 "value": t(AUTO_GOAL_LABEL) if k == "goal_model" and is_auto_goal(goal) else cfg.get("settings", k)}
                for k, label in TEXT_SETTINGS]
        return {"tabs": tabs, "text": text, "goal_options": [t(AUTO_GOAL_LABEL)] + model_names,
                "aircraft_options": model_names, "auto_goal_label": t(AUTO_GOAL_LABEL),
                "lang": language()}

    def investment_settings(self) -> dict:
        """Per-profile controls for the separate, gated investment workflow."""
        return {
            "policy": InvestmentPolicy.from_config(self.cfg).report(),
            "version": self.cfg.version,
            "cash_reserve": self.cfg.get_int("settings", "cash_reserve", 0),
            "engine_preference": self.cfg.get("settings", "engine_preference", "default"),
        }

    def update_investment_settings(self, payload: dict) -> tuple[bool, str]:
        """Validate the entire policy before an atomic per-profile config save."""
        fields = {"planning_enabled", "mode", "auto_buy_aircraft", "auto_buy_hub",
                  "max_single_investment", "max_hub_investment", "max_hub_points",
                  "max_daily_spend", "max_cycle_spend", "max_acquisitions_per_day",
                  "min_daily_profit", "max_payback_days", "profit_weight", "efficiency_weight",
                  "return_weight", "risk_weight", "confidence_weight", "diversification_weight"}
        values = payload.get("policy")
        version = payload.get("expected_version")
        if (not isinstance(values, dict) or set(values) != fields
                or type(version) is not int):
            return False, "Política incompleta ou versão inválida. Atualize o painel."
        for key in ("planning_enabled", "auto_buy_aircraft", "auto_buy_hub"):
            if type(values[key]) is not bool:
                return False, f"{key} deve ser verdadeiro ou falso."
        if not isinstance(values["mode"], str) or values["mode"] not in MODES:
            return False, "Modo de investimento inválido."
        for key, upper in (("max_single_investment", 10**15), ("max_hub_investment", 10**15),
                           ("max_hub_points", 10**9), ("max_daily_spend", 10**15),
                           ("max_cycle_spend", 10**15),
                           ("max_acquisitions_per_day", 100), ("min_daily_profit", 10**15),
                           ("max_payback_days", 3650), ("profit_weight", 100),
                           ("efficiency_weight", 100), ("return_weight", 100), ("risk_weight", 100),
                           ("confidence_weight", 100), ("diversification_weight", 100)):
            amount = values[key]
            if type(amount) is not int or amount < 0 or amount > upper:
                return False, f"{key} deve ser um inteiro entre 0 e {upper}."
        if not any(values[key] for key in ("profit_weight", "efficiency_weight", "return_weight", "risk_weight",
                                               "confidence_weight", "diversification_weight")):
            return False, "Configure pelo menos um peso positivo para o ranking."
        with self.cfg._lock:
            if version != self.cfg.version:
                return False, "Configurações alteradas em outra sessão. Atualize antes de salvar."
            for key in fields:
                value = values[key]
                self.cfg.set("investment", key, "on" if value is True else "off" if value is False else value)
            self.cfg.save()
        log.info("Política de investimento do perfil salva pelo painel (gate G0).")
        return True, "Política salva. Execução de compras permanece indisponível em G0."

    def stop_investment(self) -> tuple[bool, str]:
        """Disable new investment and the existing automatic aircraft buyer."""
        with self.cfg._lock:
            self.cfg.set("investment", "planning_enabled", "off")
            self.cfg.set("investment", "auto_buy_aircraft", "off")
            self.cfg.set("investment", "auto_buy_hub", "off")
            self.cfg.set("options", "autobuy_aircraft", "off")
            self.cfg.save()
        log.warning("Novas aquisições de aeronaves/hubs suspensas manualmente pelo painel.")
        return True, "Novas compras de aeronaves e hubs suspensas, incluindo a compra automática legada."

    def investment_readiness(self) -> dict:
        """Return the G0 -> G3 readiness semaphore, conservative free cash and worker telemetry."""
        policy = InvestmentPolicy.from_config(self.cfg)
        stats = self.bot.stats()
        state = load_state()
        gross_cash = stats.money
        if gross_cash is None:
            samples = state.get("money_samples") or []
            gross_cash = samples[-1][1] if samples else None
        reserve = self.cfg.get_int("settings", "cash_reserve", 100000)

        # Read last persisted hangar & pending counts so UI shows real data even right after restart.
        hangar_info: dict | None = None
        pending_summary: dict | None = None
        fleet_obs_path = paths.current().data / "fleet_commitment_observations.json"
        try:
            raw_obs = json.loads(fleet_obs_path.read_text(encoding="utf-8"))
            if isinstance(raw_obs, dict):
                if isinstance(raw_obs.get("passenger_hangar"), dict):
                    hangar_info = raw_obs["passenger_hangar"]
                if isinstance(raw_obs.get("pending_fleet"), dict):
                    pending_summary = raw_obs["pending_fleet"]
        except (OSError, ValueError):
            pass

        hangar_free = stats.hangar_free
        if hangar_free is None and isinstance(hangar_info, dict) and type(hangar_info.get("free")) is int:
            hangar_free = hangar_info["free"]

        pending_maint: list[dict] = []
        snap = snapshot_summary()
        obs = snap.get("fleet_commitment_observations") if isinstance(snap, dict) else None
        if isinstance(obs, dict):
            rows = (obs.get("pending") or {}).get("rows")
            if isinstance(rows, list):
                pending_maint = [r for r in rows if isinstance(r, dict) and r.get("status") == "maintenance"]
        free_cash = conservative_cash_summary(
            gross_cash_usd=gross_cash if type(gross_cash) is int else None,
            cash_reserve_usd=reserve,
            pending_maintenance=pending_maint,
            ledger=MaintenanceLedger(),
        )

        # Target aircraft catalog reference cost for informative cash comparison in semaphore.
        market = load_market()
        goal = (self.cfg.get("settings", "goal_model", "") or "").strip()
        fixed = (self.cfg.get("settings", "aircraft_model", "") or "").strip()
        target_model = None
        for name in (goal if not is_auto_goal(goal) else "", fixed, "A380-800"):
            if not name:
                continue
            target_model = next((m for m in market if str(m.get("name", "")).casefold() == name.casefold()), None)
            if target_model:
                break
        ref_cost = int(target_model["price"]) if (target_model and target_model.get("price")) else None

        journal_unresolved = len(InvestmentJournal(profile_id=paths.current().label).unresolved()["intents"])
        semaphore = build_readiness_semaphore(
            policy=policy,
            free_cash_summary=free_cash,
            hangar_free=hangar_free,
            journal_unresolved_count=journal_unresolved,
            required_cost_usd=ref_cost,
        )
        return {
            "profile_id": paths.current().label,
            "semaphore": semaphore,
            "conservative_cash": free_cash,
            "hangar": hangar_info,
            "pending_fleet": pending_summary,
            "target_model": target_model.get("name") if target_model else None,
            "target_model_catalog_price_usd": ref_cost,
            "worker_activity": self.bot.worker_activity() if hasattr(self.bot, "worker_activity") else None,
            "post_delivery_awaiting": PostDeliveryRoutingStore().awaiting(),
        }

    def investment_screening(self, *, top_k: int = 15, optimal_pricing: Optional[bool] = None) -> dict:
        """Run Stage-1 hybrid screening over native_demand.sqlite3 for the configured model."""
        market = load_market()
        goal = (self.cfg.get("settings", "goal_model", "") or "").strip()
        fixed = (self.cfg.get("settings", "aircraft_model", "") or "").strip()
        chosen = None
        for name in (goal if not is_auto_goal(goal) else "", fixed, "A380-800"):
            if not name:
                continue
            chosen = next((m for m in market if str(m.get("name", "")).casefold() == name.casefold()), None)
            if chosen:
                break
        if chosen is None and market:
            chosen = max(market, key=lambda m: int(m.get("capacity") or 0))
        if chosen is None:
            return {"status": "sem_catalogo_mercado", "top_k": [], "revalidation_batches": []}

        stats = self.bot.stats()
        mode = REALISM if (stats.mode or "").casefold().startswith("real") else EASY
        fuel_price = float(stats.fuel_price or self.cfg.get_int("settings", "fuel_price_good", 650) or 650)
        co2_price = float(stats.co2_price or self.cfg.get_int("settings", "co2_price_good", 125) or 125)
        use_optimal = (
            self.cfg.get_bool("options", "optimal_ticket_pricing", False)
            if optimal_pricing is None else bool(optimal_pricing)
        )
        allow_stop = self.cfg.get_bool("options", "route_stopover", False)
        calibrator = FlightHistoryCalibrator()
        co2_coeff = calibrator.calibrated_co2_coeff(chosen.get("name"))
        cache_key = (
            paths.current().label, str(chosen.get("name") or ""), mode.key,
            int(round(fuel_price)), int(round(co2_price)), bool(use_optimal), bool(allow_stop),
            round(co2_coeff, 4),
        )
        lock = getattr(self, "_screening_lock", None)
        cache = getattr(self, "_screening_cache", None)
        now = time.time()
        limit_k = max(1, min(100, int(top_k)))

        def _compute_screening(request_k: int) -> dict:
            registry = RouteRegistry().snapshot()
            relations = registry.get("current_relations") or registry.get("relations") or []
            occupied_ids: list[tuple[str, str]] = []
            occupied_codes: list[tuple[str, str]] = []
            for entry in relations:
                if not isinstance(entry, dict):
                    continue
                orig = entry.get("origin") if isinstance(entry.get("origin"), dict) else {}
                dest = entry.get("destination") if isinstance(entry.get("destination"), dict) else {}
                if orig.get("id") and dest.get("id"):
                    occupied_ids.append((str(orig["id"]), str(dest["id"])))
                if orig.get("code") and dest.get("code"):
                    occupied_codes.append((str(orig["code"]), str(dest["code"])))
            hubs = HubRegistry().snapshot().get("hubs") or []
            owned_hub_ids = [
                str(info["id"]) for info in hubs
                if isinstance(info, dict) and info.get("id")
            ] if isinstance(hubs, list) else [
                str(hid) for hid, info in hubs.items()
                if isinstance(info, dict) and info.get("owned")
            ]
            return screen_native_demand(
                model=chosen,
                mode=mode,
                fuel_price=fuel_price,
                co2_price=co2_price,
                load_factor=max(0.5, min(1.0, float(self.bot.load_factor()))),
                owned_hub_ids=owned_hub_ids or None,
                occupied_id_pairs=occupied_ids,
                occupied_code_pairs=occupied_codes,
                top_k=request_k,
                optimal_pricing=use_optimal,
                allow_stopover=allow_stop,
                co2_kg_per_pax_km=co2_coeff,
            )

        if lock is not None and cache is not None:
            with lock:
                cached = cache.get(cache_key)
                if cached is not None and 0 <= now - cached[0] <= 300.0:
                    base = cached[1]
                    return {**base, "top_k": list(base.get("top_k") or [])[:limit_k]}
                full = _compute_screening(max(25, int(top_k)))
                cache[cache_key] = (time.time(), full)
                return {**full, "top_k": list(full.get("top_k") or [])[:limit_k]}
        return _compute_screening(top_k)

    def approve_investment_token(self, payload: dict) -> tuple[int, dict]:
        """Validate a one-shot signed approval token, strictly enforcing the active release gate."""
        token = payload.get("token")
        if set(payload) != {"token"} or not isinstance(token, str) or not token.strip():
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Informe o token de aprovação."}
        policy = InvestmentPolicy.from_config(self.cfg)
        result = AssistedApprovalStore().consume_and_validate(
            token.strip(), policy=policy, profile_id=paths.current().label,
        )
        status = HTTPStatus.OK if result.get("accepted") else HTTPStatus.CONFLICT
        return status, {"ok": bool(result.get("accepted")), **result}

    def fleet_replacement_analysis(self, *, hangar_slot_cost: int = 181_000_000) -> dict:
        """Compare hangar expansion vs. replacing the lowest-margin aircraft in the fleet."""
        market = load_market()
        market_by_name = {str(m.get("name", "")).casefold(): m for m in market if isinstance(m, dict)}
        goal = (self.cfg.get("settings", "goal_model", "") or "").strip()
        target = market_by_name.get(goal.casefold()) or market_by_name.get("a380-800")
        if target is None and market:
            target = max(market, key=lambda m: int(m.get("price") or 0))
        new_cost = int((target or {}).get("price") or 215_629_503)
        screening = self.investment_screening(top_k=1)
        top_profit = (
            float(screening["top_k"][0]["profit_per_day"])
            if screening.get("top_k") else 4_500_000.0
        )
        snap = RouteRegistry().snapshot()
        relations = snap.get("current_relations") or snap.get("relations") or []
        fleet_rows = []
        for entry in relations:
            if not isinstance(entry, dict):
                continue
            profit = entry.get("profit_per_day")
            if type(profit) not in (int, float):
                last_24h = entry.get("last_24h") if isinstance(entry.get("last_24h"), dict) else {}
                profit = last_24h.get("estimated_operating_margin")
            if type(profit) not in (int, float):
                continue
            model_name = str(entry.get("model") or "")
            mkt = market_by_name.get(model_name.casefold())
            fleet_rows.append({
                "aircraft_id": entry.get("aircraft_id"),
                "registration": entry.get("registration"),
                "model": model_name,
                "route": entry.get("route_key"),
                "daily_profit_usd": float(profit),
                "purchase_price_usd": int(mkt["price"]) if mkt and mkt.get("price") else None,
            })
        stats = self.bot.stats()
        return evaluate_fleet_replacement(
            fleet_entries=fleet_rows,
            new_aircraft_cost_usd=new_cost,
            new_aircraft_daily_profit_usd=top_profit,
            hangar_slot_cost_usd=max(0, int(hangar_slot_cost)),
            hangar_free_slots=int(stats.hangar_free or 0),
        )

    def investment_calibration(self) -> dict:
        """Return A9 empirical fuel/CO2 calibration, staff advisory and 24h observed fleet margin."""
        stats = self.bot.stats()
        snap = RouteRegistry().snapshot()
        relations = snap.get("current_relations") or snap.get("relations") or []
        rev_24h = 0.0
        margin_24h = 0.0
        sampled_24h = 0
        for row in relations:
            if not isinstance(row, dict):
                continue
            l24 = row.get("last_24h")
            if isinstance(l24, dict) and isinstance(l24.get("observed_revenue"), (int, float)):
                sampled_24h += 1
                rev_24h += float(l24["observed_revenue"])
                if isinstance(l24.get("estimated_operating_margin"), (int, float)):
                    margin_24h += float(l24["estimated_operating_margin"])
        fleet_count = stats.fleet_size or len(relations) or None
        daily_rev = stats.income_day or (rev_24h if rev_24h > 0 else None)
        return {
            "profile_id": paths.current().label,
            "calibration": FlightHistoryCalibrator().summary(),
            "staff": analyze_staff(
                fleet_size=fleet_count,
                daily_revenue_usd=daily_rev,
            ),
            "fleet_24h": {
                "total_relations": len(relations),
                "sampled_aircraft": sampled_24h,
                "revenue_24h_usd": round(rev_24h, 2) if sampled_24h else None,
                "margin_24h_usd": round(margin_24h, 2) if sampled_24h else None,
                "avg_margin_per_aircraft_usd": round(margin_24h / sampled_24h, 2) if sampled_24h else None,
            },
        }

    def fleet_cost_index(self) -> dict:
        """Compute advisory Cost Index recommendations for top screened routes."""
        screening = self.investment_screening(top_k=8)
        market = load_market()
        model_name = screening.get("model_name") or ""
        model = next((m for m in market if str(m.get("name", "")).casefold() == model_name.casefold()), None)
        if not model or not screening.get("top_k"):
            return {"status": "sem_rotas_para_ci", "read_only": True, "recommendations": []}
        stats = self.bot.stats()
        mode = REALISM if (stats.mode or "").casefold().startswith("real") else EASY
        fuel_price = float(stats.fuel_price or self.cfg.get_int("settings", "fuel_price_good", 650) or 650)
        recs = []
        for row in screening["top_k"]:
            lay = row["layout_yjf"]
            dem = row["daily_demand"]
            far = row["fares_yjf"]
            ci = recommend_cost_index(
                distance_km=float(row["distance_km"]),
                cruise_speed_kmh=float(model.get("speed") or 900),
                fuel_lbs_per_km=float(model.get("fuel") or 18),
                layout_yjf=(lay["y"], lay["j"], lay["f"]),
                daily_demand_yjf=(dem["y"], dem["j"], dem["f"]),
                fares_yjf=(far["y"], far["j"], far["f"]),
                fuel_price_per_1000=fuel_price,
                mode=mode,
            )
            recs.append({
                "route": f"{row['origin_code']}-{row['destination_code']}",
                "distance_km": row["distance_km"],
                **ci,
            })
        return {"status": "ok", "read_only": True, "model": model_name, "recommendations": recs}

    def investment_orders(self) -> dict:
        """Read-only view of recent G3/investment journal orders, post-delivery plans and model/engine choices."""
        from airport_catalog import game_code
        from autonomous_aircraft_order import is_autonomous_g4_enabled, load_autonomous_status
        from engine_catalog import EngineCatalogRegistry
        from investment_journal import InvestmentJournal
        from post_delivery_routing import PostDeliveryRoutingStore

        profile_id = paths.current().label
        market = load_market()
        model_names = {
            str(m.get("id")): str(m.get("name"))
            for m in market if isinstance(m, dict) and m.get("id") and m.get("name")
        }
        existing = InvestmentJournal.read_existing(since=time.time() - 86400)
        intents_raw = list(existing.get("intents") or [])
        period_usage = existing.get("period_usage") if isinstance(existing.get("period_usage"), dict) else {}
        journal_db = paths.current().data / "investment_journal.sqlite3"
        journal_reader = InvestmentJournal(profile_id=profile_id) if journal_db.is_file() else None
        orders = []
        for item in sorted(intents_raw, key=lambda r: float(r.get("updated_at") or 0), reverse=True)[:15]:
            key = str(item.get("intent_key") or "")
            baseline = journal_reader.submission_baseline(key) if journal_reader and key else None
            origin_id = str(item.get("origin_id") or item.get("hub_id") or "")
            dest_id = str(item.get("destination_id") or "")
            hub_id = str(item.get("hub_id") or origin_id)
            model_id = str(item.get("model_id") or "")
            orders.append({
                "intent_key": key,
                "state": item.get("state"),
                "model_id": model_id,
                "model_name": model_names.get(model_id) or (f"Modelo #{model_id}" if model_id else "—"),
                "engine_id": str(item.get("engine_id") or ""),
                "hub_id": hub_id,
                "hub_code": game_code(hub_id) or hub_id,
                "origin_code": game_code(origin_id) or origin_id,
                "destination_code": game_code(dest_id) or dest_id,
                "configuration_yjf": item.get("configuration_yjf"),
                "checkout_cost": item.get("checkout_cost") or item.get("estimated_cost"),
                "registration": (baseline or {}).get("registration"),
                "observed_aircraft_id": item.get("observed_aircraft_id"),
                "isolated_checkout_debit": "observed_checkout_debit_at" in item,
                "submit_attempts": int(item.get("submit_attempts") or 0),
                "updated_at": item.get("updated_at"),
            })
        awaiting = []
        for plan in PostDeliveryRoutingStore().awaiting():
            hub_id = str(plan.get("hub_id") or "")
            dest_id = str(plan.get("destination_id") or "")
            model_id = str(plan.get("model_id") or "")
            awaiting.append({
                **plan,
                "hub_code": game_code(hub_id) or hub_id,
                "destination_code": game_code(dest_id) or dest_id,
                "model_name": model_names.get(model_id) or f"Modelo #{model_id}",
            })

        eng_snap = EngineCatalogRegistry().snapshot()
        engines_by_model: dict[str, list[dict]] = {}
        for mid, entry in (eng_snap.get("models") or {}).items():
            if not isinstance(entry, dict):
                continue
            variants = []
            for v in entry.get("variants") or ():
                if isinstance(v, dict) and v.get("engine_id") and v.get("available") is not False:
                    variants.append({
                        "engine_id": str(v["engine_id"]),
                        "label": str(v.get("label") or f"Motor #{v['engine_id']}"),
                    })
            if variants:
                engines_by_model[str(mid)] = variants

        catalog_models = []
        for m in sorted(
            [row for row in market if isinstance(row, dict) and row.get("id") and row.get("name")],
            key=lambda row: int(row.get("price") or 0),
            reverse=True,
        ):
            mid = str(m["id"])
            catalog_models.append({
                "id": mid,
                "name": str(m["name"]),
                "price": int(m.get("price") or 0),
                "capacity": int(m.get("capacity") or 0),
                "range": int(m.get("range") or 0),
                "runway": int(m.get("runway") or 0),
                "engines": engines_by_model.get(mid, []),
            })

        company_id = getattr(self.bot, "_observation_company_id", None)
        if not company_id:
            try:
                snap_raw = json.loads((paths.current().data / "game_snapshot.json").read_text(encoding="utf-8"))
                company_id = snap_raw.get("company_id")
            except (OSError, ValueError):
                company_id = None

        return {
            "profile_id": profile_id,
            "company_id": company_id,
            "cash_reserve": self.cfg.get_int("settings", "cash_reserve", 100000),
            "usage_24h": {
                "acquired_count": int(period_usage.get("acquisition_count") or 0),
                "spent_usd": int(period_usage.get("estimated_exposure") or 0),
                "awaiting_delivery_count": len(awaiting),
            },
            "autonomous_g4": {
                "enabled": is_autonomous_g4_enabled(self.cfg),
                "last_status": load_autonomous_status(),
            },
            "orders": orders,
            "awaiting_delivery": awaiting,
            "catalog_models": catalog_models[:60],
        }

    def assisted_order_prepare(self, payload: dict) -> tuple[int, dict]:
        """Pure read-only helper: canonicalize a quoted G3 plan and compute its exact approval_key."""
        from assisted_aircraft_order import AssistedOrderRequest, aircraft_approval_key

        try:
            model_id = str(payload.get("model_id") or "").strip()
            engine_id = str(payload.get("engine_id") or "").strip()
            hub_id = str(payload.get("hub_id") or "").strip()
            destination_id = str(payload.get("destination_id") or "").strip()
            delivery_hub_id = str(payload.get("delivery_hub_id") or "").strip()
            checkout_cost = int(payload["checkout_cost"])
            estimated_cost = int(payload.get("estimated_cost") or checkout_cost)
            cab = payload.get("configuration_yjf") or {}
            config_yjf = {"y": int(cab["y"]), "j": int(cab["j"]), "f": int(cab["f"])}
        except (KeyError, TypeError, ValueError):
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Dados incompletos para preparar o plano G3."}

        company_id = str(payload.get("company_id") or getattr(self.bot, "_observation_company_id", "") or "").strip()
        if not company_id:
            try:
                snap_raw = json.loads((paths.current().data / "game_snapshot.json").read_text(encoding="utf-8"))
                company_id = str(snap_raw.get("company_id") or "").strip()
            except (OSError, ValueError):
                company_id = ""
        if not re.fullmatch(r"[1-9][0-9]{0,13}", company_id):
            return HTTPStatus.CONFLICT, {
                "ok": False,
                "message": "ID da companhia ainda não confirmado. Aguarde a leitura do jogo ou faça a cotação primeiro.",
            }

        import hashlib

        profile_id = paths.current().label
        reserve = max(0, int(payload.get("reserve") if payload.get("reserve") is not None
                             else self.cfg.get_int("settings", "cash_reserve", 100000)))
        snapshot_id = str(payload.get("snapshot_id") or "").strip()
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", snapshot_id):
            try:
                snap_raw = json.loads((paths.current().data / "game_snapshot.json").read_text(encoding="utf-8"))
                cand = str(snap_raw.get("snapshot_id") or "").strip()
                if re.fullmatch(r"sha256:[0-9a-f]{64}", cand):
                    snapshot_id = cand
            except (OSError, ValueError):
                pass
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", snapshot_id):
            digest = hashlib.sha256(
                f"{profile_id}:{company_id}:{model_id}:{hub_id}:{destination_id}:{int(time.time())}".encode("utf-8")
            ).hexdigest()
            snapshot_id = f"sha256:{digest}"
        other_fees = max(0, estimated_cost - checkout_cost)
        total_investment = checkout_cost + other_fees
        plan = {
            "kind": "aircraft",
            "profile_id": profile_id,
            "plan_id": f"ui_g3_{model_id}_{hub_id}_{destination_id}_{int(time.time())}",
            "snapshot_id": snapshot_id,
            "hub_id": hub_id,
            "origin_id": hub_id,
            "destination_id": destination_id,
            "model_id": model_id,
            "engine_id": engine_id,
            "configuration_yjf": config_yjf,
            "checkout_cost": checkout_cost,
            "estimated_cost": total_investment,
            "capital_costs": {
                "aircraft_cost": checkout_cost,
                "engine_delta_cost": 0,
                "hub_cost": 0,
                "route_fee": 0,
                "hangar_cost": 0,
                "other_fees": other_fees,
                "total_investment": total_investment,
            },
        }
        try:
            approval_key = aircraft_approval_key(
                plan,
                profile_id=profile_id,
                company_id=company_id,
                delivery_hub_id=delivery_hub_id,
                reserve=reserve,
            )
            order_payload = {
                "plan": plan,
                "company_id": company_id,
                "delivery_hub_id": delivery_hub_id,
                "approval_key": approval_key,
                "reserve": reserve,
            }
            AssistedOrderRequest.from_payload(order_payload)
        except Exception as exc:  # noqa: BLE001
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": str(exc)}
        return HTTPStatus.OK, {"ok": True, "order_payload": order_payload}

    def update_settings(self, payload: dict) -> tuple[bool, str]:
        known_fields = {k for k, _ in ALL_FIELDS}
        known_switches = {k for k, _ in ALL_SWITCHES}
        numbers: dict[str, int] = {}
        for key, raw in (payload.get("settings") or {}).items():
            value = parse_int(raw)
            if key not in known_fields or value is None:
                return False, t("«{key}» deve ser um número inteiro.", key=key)
            numbers[key] = value
        options = payload.get("options") or {}
        texts = payload.get("text") or {}
        unknown = [k for k in options if k not in known_switches] + [k for k in texts if k not in dict(TEXT_SETTINGS)]
        if unknown:
            return False, t("Configuração desconhecida: «{key}».", key=unknown[0])
        if numbers:
            current = {k: self.cfg.get_int("settings", k) for k in ("cycle_min_minutes", "cycle_max_minutes")}
            numbers = clamp_settings({**current, **numbers})
        for key, value in numbers.items():
            self.cfg.set("settings", key, value)
        for key, value in options.items():
            self.cfg.set("options", key, "on" if value else "off")
            if key in ("auto_marketing", "marketing_eco"):
                self.bot.marketing_next_check = 0.0
        if "engine_preference" in texts:
            try:
                from engine_selection import validate_preference
                texts["engine_preference"] = validate_preference(str(texts["engine_preference"]))
            except ValueError as exc:
                return False, str(exc)
        for key, value in texts.items():
            value = str(value).strip()[:80]
            self.cfg.set("settings", key, "auto" if key == "goal_model" and is_auto_goal(value) else value)
        self.cfg.save()
        log.info("Configurações salvas pelo painel web.")
        return True, t("Salvo.")

    def control(self, action: str) -> tuple[bool, str]:
        if action == "telegram_test":
            from notify import Telegram
            self.cfg.reload_secrets()
            token, chat_id = self.cfg.telegram
            if not token or not chat_id:
                return False, t("Telegram não configurado: informe bot_token e chat_id em config/secrets.ini.")
            ok, detail = Telegram(token, chat_id).send_now("✅ <b>Teste AM/04</b>: notificações conectadas.")
            if not ok:
                log.warning("Teste do Telegram falhou: %s", detail)
            return (True, t("Mensagem de teste enviada ao Telegram.")) if ok else (
                False, t("Não foi possível enviar a mensagem. Consulte os registros do servidor.")
            )
        if action == "start":
            if self.bot.is_alive():
                return False, t("O bot já está em execução.")
            self.start_bot()
            return True, t("Iniciando o bot ...")
        if action == "stop":
            if not self.bot.is_alive():
                return False, t("O bot já está parado.")
            log.info("Interrompendo após a etapa atual (pelo painel web) ...")
            self.bot.stop()
            return True, t("Parando ...")
        if action == "run_now":
            self.bot.run_now()
            return True, t("Verificando agora.")
        if action == "quit" and self.on_quit is not None:
            log.info("Fechando o programa (solicitação pelo painel web) ...")
            self.on_quit()
            return True, t("Fechando ...")
        return False, t("Ação desconhecida.")

    @staticmethod
    def _mask_email(username: str) -> str:
        clean = (username or "").strip()
        if not clean:
            return ""
        if "@" in clean:
            local, domain = clean.split("@", 1)
            head = local[:2] if len(local) > 2 else local[:1]
            return f"{head}***@{domain}"
        return (clean[:2] + "***") if len(clean) > 2 else "***"

    @staticmethod
    def _mask_token(token: str) -> str:
        clean = (token or "").strip()
        if not clean:
            return ""
        if len(clean) <= 10:
            return "***"
        return f"{clean[:6]}***{clean[-4:]}"

    def account_secrets_status(self) -> dict:
        """Return strictly masked status of login & Telegram secrets (never returns raw passwords/tokens)."""
        self.cfg.reload_secrets()
        user, pwd = self.cfg.credentials
        bot_token, chat_id = self.cfg.telegram
        return {
            "login": {
                "has_username": bool(user),
                "username_masked": self._mask_email(user),
                "has_password": bool(pwd),
            },
            "telegram": {
                "has_bot_token": bool(bot_token),
                "bot_token_masked": self._mask_token(bot_token),
                "chat_id": chat_id,
                "enabled": bool(bot_token and chat_id),
            },
            "web_token_configured": bool(self.cfg.web_token),
        }

    def update_account_credentials(self, payload: dict) -> tuple[int, dict]:
        """Securely save game login and/or Telegram credentials to secrets.ini (0600, never logged)."""
        if not isinstance(payload, dict) or not ({"login", "telegram"} & set(payload)):
            return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Informe dados de conta (login) ou Telegram."}

        self.cfg.reload_secrets()
        updated_parts: list[str] = []

        if "login" in payload:
            login = payload["login"]
            if not isinstance(login, dict):
                return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Bloco de login inválido."}
            if login.get("clear") is True:
                self.cfg.forget_credentials()
                updated_parts.append("login do jogo removido")
            else:
                cur_user, cur_pwd = self.cfg.credentials
                raw_user = str(login.get("username") or "").strip()
                raw_pwd = str(login.get("password") or "")
                new_user = raw_user or cur_user
                new_pwd = raw_pwd if raw_pwd else cur_pwd
                if not new_user:
                    return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Informe o e-mail/usuário do jogo."}
                if len(new_user) > 160 or "\n" in new_user or "\r" in new_user:
                    return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "E-mail/usuário inválido."}
                if not new_pwd:
                    return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Informe a senha do jogo."}
                if len(new_pwd) > 256 or "\n" in new_pwd or "\r" in new_pwd:
                    return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Senha inválida."}
                self.cfg.set_credentials(new_user, new_pwd, persist=True)
                updated_parts.append("conta do jogo salva")

        if "telegram" in payload:
            tg = payload["telegram"]
            if not isinstance(tg, dict):
                return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Bloco do Telegram inválido."}
            if tg.get("clear") is True:
                self.cfg.clear_telegram()
                if hasattr(self.bot, "telegram"):
                    self.bot.telegram.token = ""
                    self.bot.telegram.chat_id = ""
                updated_parts.append("Telegram removido")
            else:
                cur_tok, cur_chat = self.cfg.telegram
                raw_tok = str(tg.get("bot_token") or "").strip()
                raw_chat = str(tg.get("chat_id") or "").strip()
                new_tok = raw_tok or cur_tok
                new_chat = raw_chat if "chat_id" in tg else cur_chat
                if new_tok and not re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{20,80}", new_tok):
                    return HTTPStatus.BAD_REQUEST, {
                        "ok": False,
                        "message": "Formato de Bot Token inválido (esperado: 123456789:ABC... do @BotFather).",
                    }
                if new_chat and not re.fullmatch(r"-?[0-9]{4,20}", new_chat):
                    return HTTPStatus.BAD_REQUEST, {
                        "ok": False,
                        "message": "Chat ID inválido (use apenas números, opcionalmente iniciando com '-').",
                    }
                if not new_tok and not new_chat:
                    return HTTPStatus.BAD_REQUEST, {"ok": False, "message": "Informe o Bot Token e/ou Chat ID do Telegram."}
                self.cfg.set_telegram(new_tok, new_chat)
                if hasattr(self.bot, "telegram"):
                    self.bot.telegram.token = new_tok
                    self.bot.telegram.chat_id = new_chat
                updated_parts.append("Telegram salvo")

        log.info("Credenciais atualizadas pelo painel web (%s).", ", ".join(updated_parts))
        msg = "Credenciais atualizadas: " + ", ".join(updated_parts) + "."
        if "conta do jogo salva" in updated_parts and hasattr(self.bot, "is_alive") and not self.bot.is_alive():
            msg += " Clique em Iniciar no topo do painel para conectar."
        return HTTPStatus.OK, {
            "ok": True,
            "message": msg,
            "status": self.account_secrets_status(),
        }

    def detect_telegram_chat(self, payload: dict) -> tuple[int, dict]:
        """Discover Telegram chat IDs via getMe + getUpdates using supplied or saved bot token."""
        from notify import discover_chats

        self.cfg.reload_secrets()
        raw_tok = str((payload or {}).get("bot_token") or "").strip()
        token = raw_tok or self.cfg.telegram[0]
        if not token:
            return HTTPStatus.BAD_REQUEST, {
                "ok": False,
                "message": "Informe o Bot Token do @BotFather antes de detectar o Chat ID.",
                "chats": [],
            }
        if not re.fullmatch(r"[0-9]{5,16}:[A-Za-z0-9_-]{20,80}", token):
            return HTTPStatus.BAD_REQUEST, {
                "ok": False,
                "message": "Formato de Bot Token inválido (esperado: 123456789:ABC... do @BotFather).",
                "chats": [],
            }
        ok, data = discover_chats(token)
        return (HTTPStatus.OK if ok else HTTPStatus.BAD_REQUEST), {"ok": ok, **data}

    # ------------------------------------------------------------------ HTTP
    def _handler(self):
        dashboard = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "AM4Bot"

            def log_message(self, *_args) -> None:  # keep HTTP noise out of the bot log
                pass

            # -- access control
            def _allowed(self, *, require_token: bool = False,
                         allow_query_token: bool = True) -> bool:
                token = dashboard.cfg.web_token
                if token:
                    query = (parse_qs(urlparse(self.path).query).get("token", [""])[0]
                             if allow_query_token else "")
                    cookies = dict(part.strip().split("=", 1) for part in (self.headers.get("Cookie") or "").split(";")
                                   if "=" in part)
                    given = query or cookies.get(COOKIE, "") or self.headers.get("X-Token", "")
                    return hmac.compare_digest(given.encode(), token.encode())
                if require_token:
                    return False
                host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
                return _is_loopback(host)

            def _send(self, status: int, body: bytes, content_type: str, extra: Optional[dict] = None) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                for key, value in (extra or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

            def _json(self, data, status: int = 200) -> None:
                self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

            def _deny(self) -> None:
                self._send(HTTPStatus.FORBIDDEN, "Acesso negado: abra a página com ?token=...".encode("utf-8"),
                           "text/plain; charset=utf-8")

            def _native_demand(self, *, queue: bool = False, pair: tuple[str, str] | None = None) -> None:
                try:
                    store = DemandStore()
                    if queue:
                        report = {"queued": store.request()}
                    elif pair is not None:
                        report = {"observation": store.lookup(*pair)}
                    else:
                        report = store.status()
                except (OSError, sqlite3.Error):
                    return self._json({"ok": False, "message": "Varredura de demanda indisponível."},
                                      HTTPStatus.SERVICE_UNAVAILABLE)
                return self._json(report)

            def _historical_routes(self, query: str) -> None:
                params = parse_qs(query, keep_blank_values=True)
                fields = {"origin_id", "max_km", "min_runway_ft", "min_y", "min_j", "min_f"}
                try:
                    if (params.keys() - fields
                            or any(len(values) != 1 or not re.fullmatch(r"[0-9]{1,5}", values[0])
                                   for values in params.values())):
                        raise ValueError("Informe filtros numéricos válidos.")
                    filters = {key: int(values[0]) for key, values in params.items()}
                    if filters.get("origin_id", 1) == 0 or filters.get("max_km", 1) == 0:
                        raise ValueError("Informe um hub e um alcance válidos.")
                    return self._json(HistoricalRoutes().report(**filters))
                except ValueError as error:
                    return self._json({"ok": False, "message": str(error)}, HTTPStatus.BAD_REQUEST)
                except (OSError, sqlite3.Error):
                    return self._json({"ok": False, "message": "Pesquisa histórica indisponível."},
                                      HTTPStatus.SERVICE_UNAVAILABLE)

            def do_GET(self) -> None:  # noqa: N802 - http.server API
                if not self._allowed():
                    return self._deny()
                url = urlparse(self.path)
                if url.path in ("/", "/index.html"):
                    extra = {}
                    token = dashboard.cfg.web_token
                    if token:
                        extra["Set-Cookie"] = f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"
                    try:
                        body = PAGE.read_bytes()
                    except OSError:
                        return self._send(HTTPStatus.NOT_FOUND, b"assets/web/index.html not found", "text/plain")
                    return self._send(200, body, "text/html; charset=utf-8", extra)
                if url.path in STATIC_ASSETS:
                    asset_path, content_type = STATIC_ASSETS[url.path]
                    try:
                        body = asset_path.read_bytes()
                    except OSError:
                        return self._send(HTTPStatus.NOT_FOUND, b"Asset not found", "text/plain")
                    return self._send(200, body, content_type)
                if url.path == "/api/status":
                    return self._json(dashboard.status())
                if url.path == "/api/log":
                    since = parse_int(parse_qs(url.query).get("since", ["0"])[0]) or 0
                    return self._json({"lines": dashboard.buffer.since(since)})
                if url.path == "/api/settings":
                    return self._json(dashboard.settings())
                if url.path == "/api/account/secrets-status":
                    return self._json(dashboard.account_secrets_status())
                if url.path == "/api/investment/policy":
                    return self._json(dashboard.investment_settings())
                if url.path == "/api/research/historical":
                    return self._historical_routes(url.query)
                if url.path == "/api/research/demand":
                    params = parse_qs(url.query, keep_blank_values=True)
                    origin = params.get("origin_id", [])
                    destination = params.get("destination_id", [])
                    if not origin and not destination:
                        return self._native_demand()
                    if (not all(len(ids) == 1 and re.fullmatch(r"[1-9][0-9]{0,11}", ids[0])
                                for ids in (origin, destination)) or origin == destination):
                        return self._json({"ok": False, "message": "Informe IDs válidos de origem e destino distintos."},
                                          HTTPStatus.BAD_REQUEST)
                    return self._native_demand(pair=(origin[0], destination[0]))
                if url.path == "/api/investment/metrics":
                    status, report = dashboard.investment_metrics()
                    return self._json(report, status)
                if url.path == "/api/investment/readiness":
                    return self._json(dashboard.investment_readiness())
                if url.path == "/api/investment/screening":
                    params = parse_qs(url.query)
                    raw_k = params.get("top_k", ["15"])[0]
                    top_k = int(raw_k) if raw_k.isdecimal() and 1 <= int(raw_k) <= 100 else 15
                    raw_opt = params.get("optimal_pricing", [None])[0]
                    opt_flag = None if raw_opt is None else raw_opt in ("1", "true", "on")
                    return self._json(dashboard.investment_screening(top_k=top_k, optimal_pricing=opt_flag))
                if url.path == "/api/investment/calibration":
                    return self._json(dashboard.investment_calibration())
                if url.path == "/api/investment/orders":
                    return self._json(dashboard.investment_orders())
                if url.path == "/api/staff/training":
                    return self._json(dashboard.staff_training())
                if url.path == "/api/fleet/automation":
                    return self._json(dashboard.fleet_automation())
                if url.path == "/api/fleet/boost-reroute":
                    return self._json(dashboard.boost_temp_reroute())
                if url.path == "/api/fleet/maintenance-batch":
                    return self._json(dashboard.maintenance_batch())
                if url.path == "/api/hubs/external-ranking":
                    params = parse_qs(url.query)
                    raw_lim = params.get("limit", ["25"])[0]
                    lim = int(raw_lim) if raw_lim.isdecimal() and 1 <= int(raw_lim) <= 100 else 25
                    return self._json(dashboard.external_hub_ranking(limit=lim))
                if url.path == "/api/fleet/replacement-analysis":
                    params = parse_qs(url.query)
                    raw_cost = params.get("hangar_slot_cost", ["181000000"])[0]
                    slot_cost = int(raw_cost) if raw_cost.isdecimal() and len(raw_cost) <= 12 else 181_000_000
                    return self._json(dashboard.fleet_replacement_analysis(hangar_slot_cost=slot_cost))
                if url.path == "/api/fleet/cost-index":
                    return self._json(dashboard.fleet_cost_index())
                if url.path == "/api/investment/audited-expansion":
                    return self._json(dashboard.audited_expansion())
                if url.path == "/api/investment/audited-expansion/research":
                    params = parse_qs(url.query)
                    raw_offset = params.get("research_offset", ["0"])[0]
                    offset = int(raw_offset) if raw_offset.isdecimal() and len(raw_offset) <= 9 else 0
                    return self._json(replay_research_page(
                        offset=offset, expected_snapshot=params.get("snapshot_id", [None])[0],
                        expected_fingerprint=params.get("research_snapshot", [None])[0],
                    ))
                if url.path == "/api/routes":
                    return self._json(dashboard.routes())
                if url.path == "/api/hubs":
                    return self._json(dashboard.hubs())
                if url.path == "/api/hubs/expansion":
                    return self._json(dashboard.hub_expansion())
                if url.path == "/api/hubs/expansion/research":
                    params = parse_qs(url.query)
                    raw_offset = params.get("research_offset", ["0"])[0]
                    research_offset = (int(raw_offset) if raw_offset.isdecimal()
                                       and len(raw_offset) <= 9 else 0)
                    return self._json(dashboard.external_hub_research(
                        research_offset=research_offset,
                        research_fingerprint=params.get("research_snapshot", [None])[0],
                    ))
                if url.path == "/api/hubs/recommendations":
                    params = parse_qs(url.query)
                    raw_offset = params.get("research_offset", ["0"])[0]
                    research_offset = (int(raw_offset) if raw_offset.isdecimal()
                                       and len(raw_offset) <= 9 else 0)
                    if research_offset:
                        return self._json(dashboard.hub_recommendations(
                            research_offset=research_offset,
                            research_fingerprint=params.get("research_snapshot", [None])[0],
                        ))
                    return self._json(dashboard.hub_recommendations())
                self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")

            def do_POST(self) -> None:  # noqa: N802 - http.server API
                path = urlparse(self.path).path
                admin_probe = path in (
                    "/api/admin/game-source-probe", "/api/admin/flight-history-probe",
                    "/api/admin/aircraft-order-preview", "/api/admin/route-observation",
                    "/api/admin/delivery-hub-options", "/api/admin/assisted-aircraft-order",
                    "/api/admin/assisted-order-prepare",
                )
                protected_action = path in (
                    "/api/investment/policy", "/api/investment/stop", "/api/investment/approve",
                    "/api/research/demand/request",
                    "/api/account/credentials", "/api/account/telegram-detect-chat",
                    "/api/staff/training", "/api/staff/training/refresh",
                    "/api/fleet/automation",
                    "/api/fleet/boost-reroute", "/api/fleet/boost-reroute/restore",
                    "/api/fleet/maintenance-batch",
                    "/api/fleet/maintenance-batch/start",
                    "/api/fleet/maintenance-batch/cancel",
                )
                if (not self._allowed(require_token=admin_probe,
                                      allow_query_token=not (admin_probe or protected_action))
                        or self.headers.get("X-AM4") != "1"):
                    return self._deny()
                length = parse_int(self.headers.get("Content-Length", "0")) or 0
                if length > MAX_BODY:
                    return self._json({"ok": False, "message": "Solicitação muito grande."}, 413)
                try:
                    payload = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    return self._json({"ok": False, "message": "JSON inválido."}, 400)
                if not isinstance(payload, dict):
                    return self._json({"ok": False, "message": "JSON inválido."}, 400)
                if path == "/api/research/demand/request":
                    if set(payload) != {"confirm"} or payload["confirm"] is not True:
                        return self._json({"ok": False, "message": "Confirme a varredura de demanda."}, 400)
                    return self._native_demand(queue=True)
                if admin_probe:
                    if path == "/api/admin/game-source-probe":
                        if payload:
                            return self._json({"ok": False, "message": "Envie um objeto JSON vazio."}, 400)
                        status, report = dashboard.game_source_probe()
                    elif path == "/api/admin/flight-history-probe":
                        aircraft_id = payload.get("aircraft_id")
                        if (set(payload) != {"aircraft_id"} or type(aircraft_id) is not str
                                or re.fullmatch(r"[1-9][0-9]{0,13}", aircraft_id) is None):
                            return self._json({"ok": False, "message": "Informe um ID de aeronave válido."}, 400)
                        status, report = dashboard.flight_history_probe(aircraft_id)
                    elif path == "/api/admin/route-observation":
                        status, report = dashboard.route_observation(payload)
                    elif path == "/api/admin/delivery-hub-options":
                        status, report = dashboard.delivery_hub_options(payload)
                    elif path == "/api/admin/assisted-aircraft-order":
                        status, report = dashboard.assisted_aircraft_order(payload)
                    elif path == "/api/admin/assisted-order-prepare":
                        status, report = dashboard.assisted_order_prepare(payload)
                    else:
                        status, report = dashboard.aircraft_order_preview(payload)
                    return self._json(report, status)
                if path == "/api/settings":
                    ok, message = dashboard.update_settings(payload)
                elif path == "/api/investment/policy":
                    ok, message = dashboard.update_investment_settings(payload)
                elif path == "/api/investment/stop":
                    if payload:
                        return self._json({"ok": False, "message": "Envie um objeto JSON vazio."}, 400)
                    ok, message = dashboard.stop_investment()
                elif path == "/api/investment/approve":
                    status, report = dashboard.approve_investment_token(payload)
                    return self._json(report, status)
                elif path == "/api/account/credentials":
                    status, report = dashboard.update_account_credentials(payload)
                    return self._json(report, status)
                elif path == "/api/account/telegram-detect-chat":
                    status, report = dashboard.detect_telegram_chat(payload)
                    return self._json(report, status)
                elif path == "/api/staff/training":
                    status, report = dashboard.update_staff_training(payload)
                    return self._json(report, status)
                elif path == "/api/staff/training/refresh":
                    status, report = dashboard.refresh_staff_training()
                    return self._json(report, status)
                elif path == "/api/fleet/automation":
                    status, report = dashboard.update_fleet_automation(payload)
                    return self._json(report, status)
                elif path == "/api/fleet/boost-reroute":
                    status, report = dashboard.update_boost_temp_reroute(payload)
                    return self._json(report, status)
                elif path == "/api/fleet/boost-reroute/restore":
                    status, report = dashboard.request_boost_temp_reroute_restore(payload)
                    return self._json(report, status)
                elif path == "/api/fleet/maintenance-batch":
                    status, report = dashboard.update_maintenance_batch(payload)
                    return self._json(report, status)
                elif path == "/api/fleet/maintenance-batch/start":
                    status, report = dashboard.start_maintenance_batch(payload)
                    return self._json(report, status)
                elif path == "/api/fleet/maintenance-batch/cancel":
                    status, report = dashboard.cancel_maintenance_batch()
                    return self._json(report, status)
                elif path == "/api/routes":
                    ok, message = dashboard.update_routes(payload)
                elif path == "/api/control":
                    ok, message = dashboard.control(str(payload.get("action", "")))
                else:
                    return self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
                self._json({"ok": ok, "message": message}, 200 if ok else 400)

        return Handler
