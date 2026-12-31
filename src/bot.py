"""Airline Manager 4 automation: log in, depart, buy fuel / CO2, maintain and grow the fleet.

The bot runs in its own daemon thread. The GUI only reads ``state``, ``stats()``
and ``next_cycle_at``; it never touches the WebDriver. The maintenance and fleet
features live in ``maintenance.py`` and ``fleet.py`` and use the public helpers
of this class (``ajax``, ``js``, ``open_popup`` ...). User-facing messages are localized for Brazilian Portuguese; code and comments stay in English.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import socket
import threading
import time
from concurrent.futures import Future, TimeoutError as FutureTimeout
from contextlib import ExitStack
from dataclasses import dataclass, replace
from enum import Enum
from typing import Callable, Optional
from urllib.parse import urlsplit

from selenium.common.exceptions import (
    JavascriptException,
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from aircraft_order_preview import AircraftPreviewRequest, probe_aircraft_order
from assisted_aircraft_order import AssistedOrderRequest, execute_assisted_g3_on_worker
from browser_health import driver_pid, evaluate_browser_health, read_process_rss_mb
from checklist import check_checklist
from config import AppConfig
from driver import chrome_session_path, create_driver
from fleet import manage_fleet
from finance_observations import read_aircraft_cash_observation
from fleet_commitment_observations import read_pilot_pending
from gamemode import EASY, GameMode, from_difficulty
from helpers import clean_response, first_int, fmt, fmt_duration, game_whole_number, timer_seconds, to_int
from economy import (add_money_sample, fmt_days, fmt_money, goal_progress, income_per_day, revenue_per_day, state_file,
                     usage_per_day)
from maintenance import run_maintenance
from market import (
    MarketQuote,
    PriceHistory,
    buy_thresholds,
    chart_prices,
    effective_market_price,
    market_affordable_quantity,
    market_purchase_cost,
    observed_market_quote,
    parse_discount_pct,
)
from marketing import run_marketing
from notify import Telegram, esc
from paths import current, worker_lock, write_atomic
from reroute import has_pending_reroute
from game_audit import audit_active
from native_demand_scan import prepare_requested_scan, requested_work, run_demand_slice
from native_demand_store import DemandStore
from route_observation import RouteObservationRequest, observe_routes
from route_registry import RouteRegistry
from routes_list_depart import find_next_routes_page
from selective_depart import selective_dispatch
from seats import optimize_seats

# One logger per topic: the GUI colours and tags the log lines by the logger suffix (see helpers.LOG_TAGS).
log = logging.getLogger("am4bot.bot")
log_login = logging.getLogger("am4bot.login")
log_money = logging.getLogger("am4bot.dinero")
log_flights = logging.getLogger("am4bot.vuelos")
log_telegram = logging.getLogger("am4bot.telegram")

# Fuel and CO2 prices change every 30 minutes: buy at most once per price window.
PRICE_WINDOW_SECONDS = 1800
PROBE_MIN_IDLE_SECONDS = 5.0
FLIGHT_HISTORY_MIN_IDLE_SECONDS = 8.0
AIRCRAFT_PREVIEW_MIN_IDLE_SECONDS = 40.0
ROUTE_OBSERVATION_MIN_IDLE_SECONDS = 30.0
DELIVERY_HUBS_MIN_IDLE_SECONDS = 15.0
ASSISTED_ORDER_MIN_IDLE_SECONDS = 45.0

COUNTER_KEYS = ("fuel_bought", "fuel_spent", "co2_bought", "co2_spent", "departures", "routes", "aircraft", "repairs", "checks",
                "hangar", "campaigns", "campaign_spent", "seats", "seats_spent", "mods", "mods_spent")

# A game fragment has finished loading when its container has content and no loader image.
_LOADED_JS = ("var e = document.getElementById(arguments[0]);"
              "return !!e && e.innerHTML.trim().length > 0 && !e.querySelector(\"img[src*='loader']\");")

# Text fallbacks for the market popup: "HOLDING 2,672,750 Lbs", "CAPACITY 3,327,250 / 6,000,000 Lbs"
# (the first capacity number is the free space, the second the total).
_HOLDING_RE = re.compile(r"holding\D{0,20}([\d.,]+)", re.I)
_CAPACITY_RE = re.compile(r"capacity\D{0,20}([\d.,]+)\s*/\s*([\d.,]+)", re.I)
_PRICE_RE = re.compile(r"\$\s*([\d.,]+)")

# Recoverable Selenium errors: log them and carry on with the next step.
_SOFT_ERRORS = (TimeoutException, NoSuchElementException, StaleElementReferenceException, JavascriptException)

# The game's answer to an order, by alert class (works in any game language): red = refused, green = done.
_ANSWER_JS = ("var e = document.getElementById(arguments[0]); if (!e) { return null; }"
              "var shown = function (s) { var a = e.querySelector(s); return a && a.offsetParent !== null ? a : null; };"
              "var bad = shown('.alert-danger'); return {refused: bad ? bad.textContent : null, ok: !!shown('.alert-success')};")


def _read_bulk_depart_state(bot) -> Optional[dict]:
    """Read live landed/inflight counts from the game DOM, or None when unavailable."""
    js_fn = getattr(bot, "js", None)
    if not callable(js_fn):
        return None
    try:
        raw = js_fn(
            "const landed = document.querySelectorAll(\"#landedList > div[id^='flightStatus']\").length;"
            "const inflight = document.querySelectorAll('#inflightList .countdown_amount').length;"
            "const parse = el => { if (!el) return null; const m = String(el.textContent || '').match(/\\d+/); return m ? Number(m[0]) : null; };"
            "return {landed, inflight, popup_count: parse(document.getElementById('maxDepartFleetList')), "
            "sidebar_count: parse(document.getElementById('listDepartAmount'))};"
        )
    except WebDriverException:
        return None
    if not isinstance(raw, dict):
        return None
    landed = raw.get("landed")
    inflight = raw.get("inflight")
    if not isinstance(landed, int) or not isinstance(inflight, int):
        return None
    return {
        "landed": max(0, landed),
        "inflight": max(0, inflight),
        "popup_count": raw.get("popup_count") if isinstance(raw.get("popup_count"), int) else None,
        "sidebar_count": raw.get("sidebar_count") if isinstance(raw.get("sidebar_count"), int) else None,
    }


def _is_depart_button_ready(button, *, allow_hidden: bool = False) -> bool:
    if button is None:
        return False
    try:
        displayed = True if allow_hidden else bool(button.is_displayed())
        return (
            displayed
            and bool(button.is_enabled())
            and "not-active" not in (button.get_attribute("class") or "")
        )
    except WebDriverException:
        return False


def _find_sidebar_depart_button(bot, *, activate_tab: bool = False):
    """Locate the global sidebar Depart-all button (#listDepartAll, route_depart.php?mode=all&ids=x).

    When *activate_tab* is True, closes any modal popup, restores #flightInfo if hidden by
    AM4's hideAllWhenClick(), and selects the sidebar 'Landed' tab so #listDepartAll is ready.
    """
    if activate_tab:
        close_fn = getattr(bot, "close_popup", None)
        if callable(close_fn):
            try:
                close_fn(quiet=True)
            except TypeError:
                close_fn()
            except WebDriverException:
                pass
        js_fn = getattr(bot, "js", None)
        if callable(js_fn):
            try:
                js_fn(
                    "const info = document.getElementById('flightInfo');"
                    "if (info) { info.style.display = 'block'; }"
                    "const sec = document.getElementById('flightInfoSecContainer');"
                    "if (sec) { sec.style.display = 'block'; }"
                    "const tab = document.querySelector(\"[onclick*='showFlightStatusList'][onclick*='landed']\");"
                    "if (tab) { tab.click(); }"
                    "const box = document.getElementById('listDepartAll');"
                    "if (box && box.style.display === 'none') { box.style.display = ''; }"
                    "return !!tab;"
                )
                bot._stop.wait(0.4)
            except WebDriverException:
                pass
    try:
        xpath = bot._sel("depart_all_sidebar")
    except KeyError:
        xpath = "//*[@id='listDepartAll']//button"
    btn = bot._find(xpath, timeout=2 if activate_tab else 1)
    if _is_depart_button_ready(btn, allow_hidden=False):
        return btn
    # On narrow/headless layouts #flightInfo can remain offscreen or CSS-hidden after
    # hideAllWhenClick(), while the native #listDepartAll button still carries the exact
    # onclick="depAllAirc = true;Ajax('route_depart.php?mode=all&ids=x','runme',this);"
    # and click_element() safely invokes it.
    if _is_depart_button_ready(btn, allow_hidden=True):
        try:
            onclick = str(btn.get_attribute("onclick") or "")
        except WebDriverException:
            onclick = ""
        if "route_depart.php" in onclick and "mode=all" in onclick:
            return btn
    return None


def _find_routes_depart_all_button(bot, *, max_pages: int = 10) -> tuple[Optional[WebElement], str, int]:
    """Locate an active #departAll in Routes, advancing past empty pages via native 'Next'.

    When 20+ Pending aircraft exist, AM4's SQL OFFSET 0 leaves page 1 of routes_main.php
    empty ('THERE ARE NO ACTIVE ROUTES', with no #departAll button) while page 2+
    exposes the active 'Depart N' (#departAll) button.
    """
    visited: set[str] = set()
    current_url = "routes.php"
    pages_checked = 0
    ajax_fn = getattr(bot, "ajax", None)
    for page_idx in range(max(1, int(max_pages))):
        if getattr(bot, "stopping", False):
            break
        pages_checked += 1
        cand = bot._find(bot._sel("depart_all"), timeout=3 if page_idx == 0 else 2)
        if _is_depart_button_ready(cand):
            return cand, current_url, pages_checked
        if not callable(ajax_fn):
            break
        next_url = find_next_routes_page(bot)
        if not next_url or next_url in visited:
            break
        visited.add(next_url)
        try:
            ajax_fn(next_url, "routeAction", timeout=12)
        except (TimeoutException, WebDriverException):
            break
        current_url = next_url
    return None, current_url, pages_checked


def _diagnose_depart_controls(bot) -> str:
    """Return a concise metadata-only summary of sidebar/popup depart controls for diagnostics."""
    js_fn = getattr(bot, "js", None)
    if not callable(js_fn):
        return ""
    try:
        info = js_fn(
            "const sb = document.querySelector('#listDepartAll button');"
            "const da = document.getElementById('departAll');"
            "return {"
            "  sb_exists: !!sb,"
            "  sb_vis: !!(sb && sb.getClientRects && sb.getClientRects().length),"
            "  sb_dis: !!(sb && (sb.disabled || (sb.className || '').includes('not-active'))),"
            "  sb_has_all: !!(sb && String(sb.getAttribute('onclick') || '').includes('mode=all')),"
            "  da_exists: !!da,"
            "  da_vis: !!(da && da.getClientRects && da.getClientRects().length),"
            "  da_dis: !!(da && (da.disabled || (da.className || '').includes('not-active'))),"
            "  rows: document.querySelectorAll(\"#popContent [id^='routeMainList']\").length"
            "};"
        )
    except WebDriverException:
        return ""
    if not isinstance(info, dict):
        return ""
    sb = "ausente" if not info.get("sb_exists") else (
        f"vis={int(bool(info.get('sb_vis')))}/dis={int(bool(info.get('sb_dis')))}/all={int(bool(info.get('sb_has_all')))}"
    )
    da = "ausente" if not info.get("da_exists") else (
        f"vis={int(bool(info.get('da_vis')))}/dis={int(bool(info.get('da_dis')))}"
    )
    return f"sidebar={sb}, routes_depart={da}, rotas_pag={int(info.get('rows') or 0)}"


def _click_bulk_depart_batch(bot, button, state_before: Optional[dict]) -> tuple[Optional[dict], int]:
    """Click a native bulk depart button and wait until the departure wave settles."""
    bot.click_element(button)
    if state_before is None:
        bot._stop.wait(2)
        return None, 0
    before_landed = state_before["landed"]
    before_inflight = state_before["inflight"]
    started = time.time()
    deadline = started + 12.0
    no_progress_deadline = started + 5.0
    progressed = False
    last_change_at = started
    latest = state_before
    while time.time() < deadline and not getattr(bot, "stopping", False):
        bot._stop.wait(0.5)
        cur = _read_bulk_depart_state(bot)
        if cur is None:
            continue
        changed = cur["landed"] != latest["landed"] or cur["inflight"] != latest["inflight"]
        latest = cur
        if cur["landed"] < before_landed or cur["inflight"] > before_inflight:
            progressed = True
        if changed:
            last_change_at = time.time()
        if cur["landed"] <= 0:
            break
        if progressed and (time.time() - last_change_at) >= 1.5:
            break
        if not progressed and time.time() >= no_progress_deadline:
            break
    departed = max(
        0,
        before_landed - latest["landed"],
        latest["inflight"] - before_inflight,
    )
    return latest, departed


def _mask_email(email: str) -> str:
    """'pilot@example.com' -> 'pi***@example.com' so the log file never holds the full account name."""
    name, _, domain = email.partition("@")
    return f"{name[:2]}***@{domain}" if domain else f"{name[:2]}***"


class BotState(str, Enum):
    IDLE = "Parado"
    STARTING = "Abrindo navegador"
    LOGGING_IN = "Fazendo login"
    RUNNING = "Em execução"
    STOPPING = "Parando"
    ERROR = "Erro"


@dataclass
class Stats:
    money: Optional[int] = None
    money_read_at: Optional[float] = None  # last authoritative read from the game, not a spending estimate
    points: Optional[int] = None
    fuel: Optional[int] = None
    fuel_capacity: Optional[int] = None
    fuel_price: Optional[int] = None
    fuel_raw_price: Optional[int] = None
    fuel_discount_pct: int = 0
    co2: Optional[int] = None
    co2_capacity: Optional[int] = None
    co2_price: Optional[int] = None
    co2_raw_price: Optional[int] = None
    co2_discount_pct: int = 0
    fuel_quote: Optional[MarketQuote] = None
    co2_quote: Optional[MarketQuote] = None
    fuel_buy_at: Optional[int] = None
    co2_buy_at: Optional[int] = None
    fleet_size: Optional[int] = None
    route_count: Optional[int] = None
    fleet_count_read_at: Optional[float] = None
    parked: Optional[int] = None
    pending: Optional[int] = None
    inflight: Optional[int] = None
    hangar_free: Optional[int] = None
    hangar_capacity: Optional[int] = None
    income_day: Optional[int] = None
    goal_price: Optional[int] = None
    reputation: Optional[int] = None
    campaign_ends: Optional[int] = None   # epoch of the first running campaign's end, 0 = none running
    mode: Optional[str] = None            # game mode label: "fácil" / "realista"
    mode_read_at: Optional[float] = None
    updated_at: Optional[float] = None


class Bot:
    _observation_only = False
    _wait_for_login = False
    _awaiting_credentials = False
    _RESEARCH_INTERVAL_SECONDS = 600.0

    def __init__(self, config: AppConfig, *, observation_only: bool = False, wait_for_login: bool = False):
        if wait_for_login and not observation_only:
            raise ValueError("A espera pelo login manual exige o modo de observação.")
        self.config = config
        self._observation_only = observation_only
        self._wait_for_login = wait_for_login
        self._observation_company_id: Optional[str] = None
        self.driver: Optional[WebDriver] = None
        self.state = BotState.IDLE
        self.last_error: Optional[str] = None
        self.next_cycle_at: Optional[float] = None
        self._last_research_at: float = 0.0

        self._stats = Stats()
        self._stats_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._probe_condition = threading.Condition()
        self._probe_request: Optional[Future] = None
        self._probe_target: str | AircraftPreviewRequest | RouteObservationRequest | None = None
        self._probe_ready = False
        self._current_step: Optional[str] = None
        self._step_started_at: Optional[float] = None
        self._browser_started_at: Optional[float] = None
        self._consecutive_soft_errors = 0
        self._awaiting_credentials = False
        self._thread: Optional[threading.Thread] = None
        self.history = PriceHistory()
        self._dry_windows: dict[str, int] = {}
        self.telegram = Telegram()
        # Earliest event worth waking up for before the regular interval: (seconds, description)
        self._next_event: Optional[tuple[int, str]] = None
        # Persistent counters for the daily summary and the date it was last sent.
        self._state: dict = self._load_state()
        self._state_save_failed = False
        # Maintenance fleet list of this cycle (who is at the base), reused by the seat step.
        self._fleet_cache: Optional[tuple[float, list]] = None
        # While every enabled campaign runs, the marketing page is only checked again when the first one ends.
        self.marketing_next_check = 0.0
        # Easy or realism: flight speed and ticket formulas used by the profit estimates (read every cycle).
        self.mode: GameMode = EASY
        # The game account follows the interface language: checked once per run and after every change.
        self._language_checked = False

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        with self._lifecycle_lock:
            if self.is_alive():
                return
            self._stop.clear()
            self._wake.clear()
            self.last_error = None
            self.marketing_next_check = 0.0
            self._language_checked = False
            self._thread = threading.Thread(target=self._run, name="am4bot", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lifecycle_lock:
            if self.is_alive():
                self.state = BotState.STOPPING
            self._stop.set()
            self._wake.set()
        with self._probe_condition:
            self._probe_condition.notify_all()

    def run_now(self) -> None:
        """Skip the remaining wait and start the next cycle immediately."""
        self._wake.set()
        with self._probe_condition:
            self._probe_condition.notify_all()

    def request_game_source_probe(self, timeout: float = 3.0) -> tuple[str, Optional[dict]]:
        """Queue one read-only diagnostic exclusively for the idle bot worker.

        HTTP threads never read Selenium. A busy cycle, unavailable session,
        concurrent request or expired wait returns a generic status immediately.
        """
        return self._request_diagnostic_probe(None, timeout)

    def request_flight_history_probe(self, aircraft_id: str, timeout: float = 9.0) -> tuple[str, Optional[dict]]:
        """Read structural flight-history evidence for one explicit aircraft ID."""
        if type(aircraft_id) is not str or re.fullmatch(r"[1-9][0-9]{0,13}", aircraft_id) is None:
            raise ValueError("Invalid aircraft ID")
        return self._request_diagnostic_probe(aircraft_id, timeout)

    def request_aircraft_order_preview(
        self, preview: AircraftPreviewRequest, timeout: float = 70.0,
    ) -> tuple[str, Optional[dict]]:
        """Recheck a configured quote without starting another Chromium."""
        if not self._aircraft_preview_available():
            return "unavailable", None
        return self._request_diagnostic_probe(preview, timeout)

    def _aircraft_preview_available(self) -> bool:
        if self._observation_only:
            return True
        enabled = getattr(self.config, "get_bool", None)
        return (callable(enabled) and not enabled("options", "autobuy_aircraft", True)
                and not enabled("investment", "auto_buy_aircraft", True))

    def request_route_observation(
        self, routes: RouteObservationRequest, timeout: float = 55.0,
    ) -> tuple[str, Optional[dict]]:
        return self._request_diagnostic_probe(routes, timeout)

    def request_delivery_hub_options(
        self, model_id: str = "2", timeout: float = 35.0,
    ) -> tuple[str, Optional[dict]]:
        if type(model_id) is not str or re.fullmatch(r"[1-9][0-9]{0,11}", model_id) is None:
            raise ValueError("Invalid model ID")
        return self._request_diagnostic_probe(("delivery_hubs", model_id), timeout)

    def request_assisted_aircraft_order(
        self, order: AssistedOrderRequest, timeout: float = 110.0,
    ) -> tuple[str, Optional[dict]]:
        return self._request_diagnostic_probe(order, timeout)

    def request_staff_training_refresh(
        self, timeout: float = 35.0,
    ) -> tuple[str, Optional[dict]]:
        return self._request_diagnostic_probe(("staff_training_refresh", None), timeout)

    def _request_diagnostic_probe(
        self, target: str | AircraftPreviewRequest | RouteObservationRequest | None, timeout: float,
    ) -> tuple[str, Optional[dict]]:
        if threading.current_thread() is self._thread:
            return "busy", None
        with self._probe_condition:
            if (not self._probe_ready or self._probe_request is not None
                    or not self.is_alive() or self.driver is None
                    or self.state != BotState.RUNNING or self._stop.is_set()
                    or self._wake.is_set()):
                return "busy", None
            request = Future()
            self._probe_request = request
            self._probe_target = target
            self._probe_condition.notify_all()
        try:
            return request.result(timeout=timeout)
        except FutureTimeout:
            request.cancel()
            return "timeout", None

    def _execute_game_source_probe(
        self, request: Future, target: str | AircraftPreviewRequest | RouteObservationRequest | None = None,
    ) -> None:
        """Run the diagnostic on the Selenium-owning worker thread only."""
        outcome: tuple[str, Optional[dict]] = ("unavailable", None)
        try:
            if (threading.current_thread() is self._thread and not self._stop.is_set()
                    and not self._wake.is_set() and self.driver is not None
                    and self.state == BotState.RUNNING and self._is_logged_in(timeout=0)):
                if isinstance(target, AircraftPreviewRequest):
                    if not self._aircraft_preview_available():
                        return
                    self._require_observation_session()
                    self._verify_observation_company()
                    report = probe_aircraft_order(self, target)
                    if report["status"] == "matched":
                        baseline = read_pilot_pending(self, baseline=True)
                        report["fleet_baseline"] = ({
                            "status": "verified", "fleet_total": baseline["fleet_total"],
                            "pending_total": baseline["pending"]["total"],
                            "observed_at": baseline["observed_at"],
                        } if baseline is not None else {"status": "unverified"})
                        pending = baseline if baseline is not None else read_pilot_pending(self)
                        report["order_and_debit_observation"] = read_aircraft_cash_observation(
                            self, pending, target.expected_checkout_cost,
                        )
                    self._require_observation_session()
                    self._verify_observation_company()
                elif isinstance(target, RouteObservationRequest):
                    self._require_observation_session()
                    self._verify_observation_company()
                    report = observe_routes(self, target)
                    self._require_observation_session()
                    self._verify_observation_company()
                elif isinstance(target, tuple) and len(target) == 2 and target[0] == "delivery_hubs":
                    from owned_delivery_coverage import read_order_hub_options

                    self._require_observation_session()
                    self._verify_observation_company()
                    report = read_order_hub_options(self, model_id=target[1])
                    self._require_observation_session()
                    self._verify_observation_company()
                elif isinstance(target, tuple) and len(target) == 2 and target[0] == "staff_training_refresh":
                    from staff_training import build_training_report, run_staff_training_cycle

                    run_staff_training_cycle(self, force_read=True, read_only=True)
                    report = build_training_report()
                elif isinstance(target, AssistedOrderRequest):
                    self._require_observation_session()
                    self._verify_observation_company()
                    report = execute_assisted_g3_on_worker(self, target)
                elif isinstance(target, str):
                    from game_source_probe import probe_flight_history_structure

                    report = probe_flight_history_structure(self, target)
                else:
                    from game_source_probe import probe_game_sources

                    report = probe_game_sources(self)
                    sources = report.get("sources", {})
                    if (getattr(self.config, "get_bool", lambda *_args: False)(
                            "options", "collect_market_observations")
                            and sources.get("purchase_hub_cost", {}).get("count")
                            and sources.get("purchase_hub_airport_info", {}).get("count")
                            and sources.get("purchase_hub_selector", {}).get("count")):
                        from game_observations import collect_visible_hub_price

                        try:
                            collect_visible_hub_price(self)
                        except Exception:  # noqa: BLE001 - keep the sanitized diagnostic available
                            log.debug("Preço de compra não confirmado durante diagnóstico.")
                outcome = ("ok", report)
        except Exception:
            # Driver exceptions sometimes embed the page URL, cookie or session ID.
            outcome = ("unavailable", None)
        finally:
            request.set_result(outcome)

    def worker_activity(self) -> dict:
        """Read-only telemetry of the active cycle step and diagnostic slot availability."""
        step = getattr(self, "_current_step", None)
        started = getattr(self, "_step_started_at", None)
        now = time.time()
        elapsed = round(max(0.0, now - started), 1) if isinstance(started, (int, float)) else None
        probe_ready = bool(getattr(self, "_probe_ready", False))
        probe_pending = getattr(self, "_probe_request", None) is not None
        browser_started = getattr(self, "_browser_started_at", None)
        uptime = int(max(0.0, now - browser_started)) if isinstance(browser_started, (int, float)) else None
        soft_errors = int(getattr(self, "_consecutive_soft_errors", 0))
        rss_mb = read_process_rss_mb(driver_pid(getattr(self, "driver", None)))
        health = evaluate_browser_health(
            uptime_seconds=uptime,
            consecutive_soft_errors=soft_errors,
            rss_mb=rss_mb,
        )
        return {
            "current_step": step,
            "step_elapsed_seconds": elapsed,
            "probe_ready": probe_ready,
            "probe_pending": probe_pending,
            "consecutive_soft_errors": soft_errors,
            "browser_uptime_seconds": uptime,
            "browser_health": health,
        }

    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def join(self, timeout: Optional[float] = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def kill_browser(self) -> None:
        """Last resort on shutdown when the bot thread does not finish in time."""
        if not self._observation_only:
            self._quit_driver()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    @property
    def dry_run(self) -> bool:
        return self.config.get_bool("options", "dry_run")

    # ------------------------------------------------------------------ stats and money
    def stats(self) -> Stats:
        with self._stats_lock:
            return replace(self._stats)

    def update_stats(self, **values: Optional[int]) -> None:
        with self._stats_lock:
            if "money" in values or "money_read_at" in values:
                self._stats.money_read_at = values.get("money_read_at")
            for key, value in values.items():
                if value is not None:
                    setattr(self._stats, key, value)
            self._stats.updated_at = time.time()

    def can_spend(self, cost: Optional[int], what: str, essential: bool = False) -> bool:
        """True when *cost* fits the balance minus the configured cash reserve.

        The reserve is the cushion for what keeps the fleet flying: *essential* spending (repairs, A-checks,
        the route of an aircraft already bought) may use it, everything else stays above it.
        """
        if type(cost) is not int or cost < 0:
            log_money.warning("Não consegui ler o custo de %s; operação ignorada.", what)
            return False
        money = self.stats().money
        if type(money) is not int or money < 0:
            log_money.warning("Saldo desconhecido; ignorando %s.", what)
            return False
        reserve = 0 if essential else self.config.get_int("settings", "cash_reserve", 0)
        if money - cost < reserve:
            if essential:
                log_money.info("Ignorando %s: custa $%s e o saldo é $%s.", what, fmt(cost), fmt(money))
            else:
                log_money.info("Ignorando %s: $%s deixaria o saldo abaixo da reserva de $%s (saldo $%s).",
                               what, fmt(cost), fmt(reserve), fmt(money))
            return False
        return True

    def spent(self, cost: Optional[int], invest: bool = False) -> None:
        """Lower the cached balance until the header is read again.

        *invest* marks aircraft, route fees and hangar slots: they are added back when the
        income rate is estimated, so buying an aircraft does not look like a bad day.
        """
        money = self.stats().money
        if cost and money is not None:
            self.update_stats(money=max(0, money - cost))
        if cost:
            # Every expense also goes into a running total: money change + spending = gross income (marketing.py).
            self._state["spent_total"] = int(self._state.get("spent_total", 0)) + int(cost)
            if invest:
                self._state["invested"] = int(self._state.get("invested", 0)) + int(cost)
            self._save_state()

    def read_money(self) -> Optional[int]:
        """The balance the game header shows right now (None when it cannot be read)."""
        try:
            return game_whole_number(self._text(self._sel("money"), timeout=2), currency=True)
        except WebDriverException:
            return None

    def record_route_expense(self, intent_id: str, fee: int) -> None:
        """Persist the route fee and counter together, once per outstanding intent."""
        if self._state.get("last_route_creation_intent") != intent_id:
            counters = dict(self._state.get("counters", {}))
            counters["routes"] = int(counters.get("routes", 0)) + 1
            state = {**self._state, "counters": counters, "last_route_creation_intent": intent_id,
                     "spent_total": int(self._state.get("spent_total", 0)) + fee,
                     "invested": int(self._state.get("invested", 0)) + fee}
            write_atomic(state_file(), json.dumps(state, indent=1))
            self._state = state
        # A restart may already have observed the debited balance. Refresh it
        # instead of subtracting the quoted fee from a possibly newer balance.
        balance = self.read_money()
        if balance is None:
            with self._stats_lock:
                self._stats.money = None
        self.update_stats(money=balance, money_read_at=time.time() if balance is not None else None)

    def confirm_purchase(self, before: Optional[int], cost: Optional[int], what: str, container: Optional[str] = None,
                         check: Optional[Callable[[], bool]] = None, timeout: float = 8) -> bool:
        """After a buy click: did the game really take it? Counters, totals and notifications only follow a
        confirmed purchase, so a refused order never shows up as spending, stock or investment.

        Refused: a red alert in the game's answer (#*container*). Confirmed: a green alert there, the header
        balance below *before*, or *check* (e.g. the tank went up). Without a balance or a cost to compare
        (unknown balance, free action) only a refusal counts against it.
        """
        answer = (self.js(_ANSWER_JS, container) or {}) if container else {}
        if answer.get("refused"):
            log_money.warning("O jogo recusou %s: %s", what, clean_response(answer["refused"]) or "sem detalhes")
            return False
        if answer.get("ok") or before is None or not cost:
            return True
        deadline = time.time() + timeout
        while True:
            after = self.read_money()
            if (after is not None and after < before) or (check is not None and check()):
                return True
            if time.time() >= deadline or self._stop.is_set():
                break
            self._stop.wait(0.5)
        log_money.warning("Não identifiquei a cobrança de %s no saldo (ainda $%s): não vou contabilizar e verificarei na "
                          "próxima verificação.", what, fmt(before))
        return False

    def fuel_cost_basis(self) -> int:
        """Fuel price used to rank aircraft: what the bot actually pays (its buy threshold), not today's spike."""
        stats = self.stats()
        return stats.fuel_buy_at or stats.fuel_price or self.config.get_int("settings", "fuel_price_good", 800) or 800

    def co2_cost_basis(self) -> int:
        """CO2 price used in the estimates: the bot's buy threshold."""
        return self.stats().co2_buy_at or self.config.get_int("settings", "co2_price_good", 120) or 120

    def stock_price(self, kind: str) -> float:
        """Average price paid for the fuel / CO2 in the tank ($ per 1,000), the buy threshold until the first purchase."""
        paid = self._state.get("stock_price", {}).get(kind)
        return float(paid) if paid else float(self.fuel_cost_basis() if kind == "fuel" else self.co2_cost_basis())

    def income_per_day(self) -> Optional[int]:
        """Net income per day, with fuel and CO2 counted when burnt (at the average price paid for them)."""
        stats = self.stats()
        return income_per_day(self._state, self.stock_price("fuel") if stats.fuel is not None else None,
                              self.stock_price("co2") if stats.co2 is not None else None)

    def revenue_per_day(self, min_hours: float = 1) -> Optional[int]:
        """Gross income per day (ticket sales): what a campaign multiplies. None until *min_hours* are measured."""
        return revenue_per_day(self._state, int(min_hours * 3600))

    def usage_per_day(self, kind: str) -> Optional[int]:
        """Fuel or CO2 the fleet burns per day, measured from the tank readings."""
        return usage_per_day(self._state, kind)

    def _stock_limit(self, use: Optional[int], excellent: bool) -> Optional[int]:
        """Most fuel / CO2 worth holding: stock_days of the measured use, twice that at an exceptional price.
        None = no limit (stock_days 0, or the use is not measured yet)."""
        days = self.config.get_int("settings", "stock_days", 3)
        if days <= 0 or not use:
            return None
        return use * days * (2 if excellent else 1)

    def load_factor(self) -> float:
        """Average seat occupancy measured on the airline's own flights (default 55 % until measured)."""
        value = self._state.get("load_factor")
        return float(value) if isinstance(value, (int, float)) and 0.1 <= value <= 1 else 0.55

    def record_load(self, measured: float) -> None:
        """Smooth the measured occupancy (it changes slowly, with the airline reputation)."""
        current = self._state.get("load_factor")
        value = measured if not isinstance(current, (int, float)) else 0.8 * current + 0.2 * measured
        self._state["load_factor"] = round(max(0.1, min(1.0, value)), 3)
        self._save_state()
        log_flights.debug("Ocupação medida %.0f %% (média %.0f %%).", measured * 100, value * 100)

    # ------------------------------------------------------------------ notifications and counters
    def notify(self, text: str, silent: bool = False, *, category: str | None = None) -> bool:
        """Queue Telegram messages according to independently configurable event filters.

        Legacy calls without an event category remain supported.
        """
        if self._observation_only or not self.config.get_bool("options", "telegram") or not self.telegram.enabled:
            return False
        if category and not self.config.get_bool("options", f"telegram_{category}", True):
            return False
        profile = self.config.profile
        if category in ("status", "errors"):
            origin = (
                f"host={socket.gethostname()} perfil={profile.label} pid={os.getpid()} "
                f"utc={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}"
            )
            text = f"<code>{esc(origin)}</code>\n{text}"
        elif not profile.is_main:
            text = f"[{esc(profile.label)}] {text}"
        self.telegram.send(text, silent)
        return True

    def count(self, key: str, amount: int = 1) -> None:
        counters = self._state.setdefault("counters", {})
        counters[key] = int(counters.get(key, 0)) + amount
        self._save_state()

    def recall(self, key: str, default=None):
        """A value the feature modules keep in data/state.json between runs."""
        return self._state.get(key, default)

    def remember(self, key: str, value) -> None:
        self._state[key] = value
        self._save_state()

    def cache_fleet(self, fleet: list) -> None:
        self._fleet_cache = (time.time(), fleet)

    def recent_fleet(self, max_age: float = 300) -> Optional[list]:
        """The maintenance fleet list read in the last few minutes, if any."""
        if self._fleet_cache and time.time() - self._fleet_cache[0] <= max_age:
            return self._fleet_cache[1]
        return None

    def _update_price_record(self, kind: str, tlog: logging.Logger) -> None:
        """Keep the lowest price ever seen and when (the price history itself only keeps 14 days)."""
        series = self.history.series(kind)
        if not series:
            return
        t, price = min(series, key=lambda item: (item[1], -item[0]))
        records = self._state.setdefault("price_records", {})
        best = records.get(kind)
        if best is None or price < best[0]:
            records[kind] = [int(price), int(t)]
            self._save_state()
            if best is not None:
                tlog.info("Novo menor preço de %s: $%s (anterior $%s)!", "CO2" if kind == "co2" else "fuel", fmt(price), fmt(best[0]))

    def _bought_in_window(self, kind: str, window: int) -> bool:
        # Persisted so that a restart inside the same 30-minute price window does not buy twice.
        if self._dry_windows.get(kind) == window:
            return True
        return int(self._state.get("last_buy_window", {}).get(kind, -1)) == window

    def _mark_bought(self, kind: str, window: int) -> None:
        if self.dry_run:  # a simulated purchase must not block a real one after switching the simulation off
            self._dry_windows[kind] = window
            return
        self._state.setdefault("last_buy_window", {})[kind] = window
        self._save_state()

    def _load_state(self) -> dict:
        try:
            state = json.loads(state_file().read_text(encoding="utf-8"))
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self) -> None:
        try:
            write_atomic(state_file(), json.dumps(self._state, indent=1))
        except OSError as exc:  # full disk, permissions ...: say it once, the bot keeps the state in memory
            if not self._state_save_failed:
                log.warning("Não foi possível salvar %s: %s", state_file(), exc)
            self._state_save_failed = True
        else:
            self._state_save_failed = False

    def _maybe_daily_summary(self) -> None:
        """Once a day, after `summary_hour`, send the balance, stocks, fleet and the day's actions."""
        hour = max(0, min(23, self.config.get_int("settings", "summary_hour", 9)))
        now = time.localtime()
        today = time.strftime("%Y-%m-%d", now)
        if now.tm_hour < hour or self._state.get("last_summary_date") == today:
            return
        stats = self.stats()
        counters = {key: int(self._state.get("counters", {}).get(key, 0)) for key in COUNTER_KEYS}
        fleet_total = stats.fleet_size
        if (stats.fleet_count_read_at and all(
                type(value) is int for value in (stats.route_count, stats.parked, stats.pending))):
            fleet_total = stats.route_count + stats.parked + stats.pending
        start = self._state.get("money_day_start")
        delta = ""
        if stats.money is not None and isinstance(start, int):
            diff = stats.money - start
            delta = f" ({'+' if diff >= 0 else '-'}${fmt(abs(diff))} desde o último resumo)"
        fuel_disc = f" (-{stats.fuel_discount_pct}%)" if stats.fuel_discount_pct else ""
        lines = [
            f"📊 <b>Resumo diário</b> {time.strftime('%d/%m/%Y', now)}",
            f"💰 Saldo: ${fmt(stats.money)}{esc(delta)}",
            f"⛽ Combustível: {fmt(stats.fuel)} / {fmt(stats.fuel_capacity)} a ${fmt(stats.fuel_price)}{fuel_disc} | comprado {fmt(counters['fuel_bought'])} libras (${fmt(counters['fuel_spent'])})",
            f"🌿 CO₂: {fmt(stats.co2)} / {fmt(stats.co2_capacity)} a ${fmt(stats.co2_price)} | comprado {fmt(counters['co2_bought'])} cotas (${fmt(counters['co2_spent'])})",
            f"✈️ Frota: {fmt(fleet_total)} aeronaves, {fmt(stats.inflight)} em voo, {fmt(stats.parked)} estacionadas, {fmt(stats.pending)} pendentes | decolagens: {counters['departures']}",
            f"🛫 Rotas criadas: {counters['routes']} | 🛒 Aeronaves encomendadas: {counters['aircraft']} | 🔧 Reparos: {counters['repairs']}, A-checks: {counters['checks']}",
        ]
        if stats.reputation is not None or counters["campaigns"] or counters["seats"]:
            lines.append(f"📣 Reputação: {fmt(stats.reputation)} % | campanhas: {counters['campaigns']} (${fmt(counters['campaign_spent'])})"
                         f" | 💺 ajustes de assentos: {counters['seats']} (${fmt(counters['seats_spent'])})"
                         f" | 🛠️ melhorias: {counters['mods']} (${fmt(counters['mods_spent'])})")
        if stats.income_day is not None:
            lines.append(f"📈 Receita líquida estimada: ~${fmt(stats.income_day)}/dia")
        goal = self.config.get("settings", "goal_model")
        if self.config.get_bool("options", "save_for_goal") and goal and stats.goal_price:
            progress = goal_progress(stats.goal_price, stats.money, self.config.get_int("settings", "cash_reserve", 0), stats.income_day)
            if progress:
                lines.append(f"🎯 Meta {esc(goal)}: {progress['pct']:.0f}% ({fmt_money(progress['have'])} de "
                             f"{fmt_money(stats.goal_price)}); previsão {fmt_days(progress['eta_days'])}")
        if self.dry_run:
            lines.append("🧪 Simulação ativa: nenhuma compra ou programação foi realizada.")
        if self.notify("\n".join(lines), category="daily"):
            log_telegram.info("Resumo diário enfileirado para envio.")
        else:
            log_telegram.debug("Resumo diário não enviado: filtro ou Telegram desativado.")
        self._state["last_summary_date"] = today
        self._state["money_day_start"] = stats.money
        self._state["counters"] = {}
        self._save_state()

    # ------------------------------------------------------------------ main loop
    @staticmethod
    def _has_saved_session() -> bool:
        """Return True when the persistent Chrome profile directory already has session files."""
        session_dir = chrome_session_path()
        try:
            return session_dir.is_dir() and any(session_dir.iterdir())
        except OSError:
            return False

    def _run(self) -> None:
        locks = ExitStack()
        self._awaiting_credentials = False
        try:
            self.state = BotState.STARTING
            url = self.config.get("app", "url", "https://www.airlinemanager.com/")
            keep_session = self.config.get_bool("options", "keep_session")
            headless = not self._wait_for_login and self.config.get_bool("options", "headless")
            if self._observation_only:
                if not keep_session:
                    raise RuntimeError("A observação exige o perfil Chrome persistente do worker.")
                self._require_game_origin(url)
            else:
                self.config.reload_secrets()
                self.telegram = Telegram(*self.config.telegram)
                username, password = self.config.credentials
                if headless and not (username and password) and not (keep_session and self._has_saved_session()):
                    self._awaiting_credentials = True
                    log_login.warning(
                        "Aguardando credenciais do jogo: configure e-mail e senha em Parâmetros → Conta & Acesso "
                        "(ou config/secrets.ini) e clique em Iniciar — ou desative o modo invisível para login manual."
                    )
                    return
                if self.config.get_bool("options", "telegram") and not self.telegram.enabled:
                    log_telegram.info("As notificações estão ativadas, mas faltam bot_token / chat_id em config/secrets.ini.")
                self.notify(f"🟢 <b>Bot iniciado</b>{' (simulação)' if self.dry_run else ''}",
                            silent=True, category="status")
            directories = {current().data.resolve()}
            if keep_session:
                directories.add(chrome_session_path())
            for directory in sorted(directories):
                locks.enter_context(worker_lock(directory))
            log.info("Abrindo Chrome ...")
            self.driver = create_driver(
                url=url,
                keep_session=keep_session,
                headless=headless,
            )
            self._browser_started_at = time.time()
            self._consecutive_soft_errors = 0
            self.state = BotState.LOGGING_IN
            if self._observation_only:
                if self._wait_for_login and not self._wait_for_observation_login():
                    return
                self._require_observation_session()
            elif not self._login():
                if self._awaiting_credentials:
                    return
                raise RuntimeError("O login falhou ou excedeu o tempo limite")
            self.state = BotState.RUNNING
            while not self._stop.is_set():
                self._cycle()
                if self._awaiting_credentials:
                    return
                if self._stop.is_set():
                    break
                if not self._observation_only:
                    self._guard(lambda: prepare_requested_scan(self), "preparar pesquisa de demanda")
                health = self.worker_activity().get("browser_health") or {}
                if health.get("recycle_recommended") and not self._observation_only and not self._stop.is_set():
                    log.warning(
                        "Watchdog do Chromium solicitou reciclagem preventiva entre ciclos (%s).",
                        ", ".join(health.get("reasons") or ()),
                    )
                    self._quit_driver()
                    self.driver = create_driver(
                        url=url,
                        keep_session=keep_session,
                        headless=self.config.get_bool("options", "headless"),
                    )
                    self._browser_started_at = time.time()
                    self._consecutive_soft_errors = 0
                    if not self._login():
                        if self._awaiting_credentials:
                            return
                        raise RuntimeError("Falha ao reautenticar após reciclagem preventiva do navegador.")
                self._sleep_until_next_cycle()
        except Exception as exc:  # noqa: BLE001 - every failure must reach the GUI log
            if self._stop.is_set():
                log.info("Bot parado.")
                self.notify("⏹ Bot parado.", silent=True, category="status")
            else:
                self.state = BotState.ERROR
                self.last_error = (str(exc).splitlines() or [exc.__class__.__name__])[0]
                log.error("O bot foi interrompido por um erro: %s", self.last_error)
                if ("HTTPConnectionPool" in self.last_error or "chromedriver" in self.last_error.lower()
                        or "Connection refused" in self.last_error):
                    log.warning(
                        "Falha na comunicação com Chrome/ChromeDriver. Verifique "
                        "data/logs/chromedriver.log, os recursos do servidor e "
                        "sudo journalctl -k -n 100 --no-pager (possível OOM)."
                    )
                log.debug("Traceback:", exc_info=True)
                self.notify(f"🔴 <b>Bot interrompido por erro</b>: {esc(self.last_error)}", category="errors")
        else:
            log.info("Bot parado.")
            self.notify("⏹ Bot parado.", silent=True, category="status")
        finally:
            try:
                self._quit_driver()
            finally:
                locks.close()
            self.next_cycle_at = None
            if self.state is not BotState.ERROR:
                self.state = BotState.IDLE

    def _cycle(self) -> None:
        if self._observation_only:
            self._require_observation_session()
            self._verify_observation_company()
            self._observation_cycle()
            return
        self._ensure_session()
        if self._awaiting_credentials is True:
            return
        if not self.dry_run:
            from assisted_aircraft_order import reconcile_submitted_aircraft

            self._guard(lambda: reconcile_submitted_aircraft(self), "conciliar pedidos de aeronave enviados")
        opt = lambda key: self.config.get_bool("options", key)  # noqa: E731
        log.info("Verificando a companhia aérea ...%s", " [SIMULAÇÃO: nenhuma compra ou planejamento é executado]" if self.dry_run else "")
        self._next_event = None
        self._guard(self._check_tutorial, "verificar o tutorial")
        self._guard(self._read_mode, "ler o modo de jogo")
        # The game account only follows a language the user picked in the sidebar ([app] language), never the default.
        if (not self._language_checked and self.config.get("app", "language")
                and self.config.get_bool("options", "sync_game_language", True)):
            self._guard(self._sync_game_language, "alterar o idioma do jogo")
        self._guard(self._read_header, "consultar saldo e pontos")
        self._guard(self._read_flights, "consultar a lista de voos")
        # Campaigns go before departures: the passengers of a flight are counted when it departs.
        if opt("auto_marketing") or opt("marketing_eco"):
            self._guard(lambda: run_marketing(self), "verificar campanhas de marketing")
        # Maintenance and seat changes go before departures: a landed aircraft can only be repaired,
        # checked or modified while it sits at the base, so plan it before "Depart all" sends it away again.
        from maintenance_batch import MaintenanceBatchStore

        batch_maint_store = MaintenanceBatchStore()
        batch_maint_active = batch_maint_store.has_active_wave() or batch_maint_store.plan().get("auto_wave_enabled", False)
        if not has_pending_reroute() and (opt("auto_repair") or opt("auto_check") or batch_maint_active):
            self._guard(lambda: run_maintenance(self), "programar a manutenção")
        if not has_pending_reroute() and (opt("auto_seats") or self.config.get_bool("options", "auto_mods", True)):
            self._guard(lambda: optimize_seats(self), "verificar a oficina (assentos e melhorias)")
        # Reconcile persisted aircraft-route assignments before departing again:
        # duplicates can be addressed only while an aircraft is at a base.
        # The registry is also updated when automatic buying and routing are off.
        self._guard(lambda: manage_fleet(self), "auditar rotas e gerenciar a frota")
        # Operational core (departures + fuel/CO2) always runs BEFORE background expansion research
        # so landed aircraft depart immediately and fuel/CO2 windows are never missed.
        if opt("auto_depart"):
            self._guard(self._depart_all, "decolar aeronaves")
        else:
            log_flights.info(
                "Diagnóstico de decolagem: automático DESATIVADO nas configurações; "
                "nenhum comando de decolagem será enviado neste ciclo."
            )
            self._guard(lambda: RouteRegistry().record_dispatch_summary({
                "status": "decolagem_automatica_desativada",
                "mode": "desativado",
                "simulation": self.dry_run,
            }), "registrar status de decolagem")
        counters_before_market = dict(getattr(self, "_state", {}).get("counters", {})) if isinstance(getattr(self, "_state", None), dict) else {}
        if (opt("autobuy_fuel") or opt("autobuy_co2")
                or (opt("collect_market_observations")
                    and self.config.get_bool("investment", "planning_enabled"))):
            self._guard(self._check_market, "verificar o mercado de combustível / CO₂")
        counters_after_market = dict(getattr(self, "_state", {}).get("counters", {})) if isinstance(getattr(self, "_state", None), dict) else {}
        refueled = (
            int(counters_after_market.get("fuel_bought", 0)) > int(counters_before_market.get("fuel_bought", 0))
            or int(counters_after_market.get("co2_bought", 0)) > int(counters_before_market.get("co2_bought", 0))
        )
        if opt("auto_depart") and not self.dry_run and refueled and getattr(self, "_last_depart_remaining_landed", 0) > 0:
            log_flights.info(
                "Estoque reabastecido com %d aeronave(s) ainda pousadas; enviando nova rodada de decolagem.",
                int(self._last_depart_remaining_landed),
            )
            self._guard(self._depart_all, "decolar aeronaves após reabastecimento")
        from boost_temp_reroute import run_boost_temp_reroute_cycle

        self._guard(
            lambda: run_boost_temp_reroute_cycle(self, RouteRegistry()),
            "avaliar troca temporária de rota durante boost 4x",
        )
        if opt("auto_checklist"):
            self._guard(lambda: check_checklist(self), "verificar a lista de tarefas")
        # Throttle heavy Selenium background research collectors to at most once every 10 min
        # (well inside the 15-min MAX_AGE freshness window), keeping frequent landing cycles fast.
        now_monotonic = time.monotonic()
        raw_last = getattr(self, "_last_research_at", 0.0)
        last_research = float(raw_last) if isinstance(raw_last, (int, float)) else 0.0
        raw_interval = getattr(self, "_RESEARCH_INTERVAL_SECONDS", 600.0)
        research_interval = float(raw_interval) if isinstance(raw_interval, (int, float)) else 600.0
        research_due = last_research <= 0.0 or (now_monotonic - last_research) >= research_interval
        if research_due and (opt("collect_market_observations") or opt("collect_engine_catalog")):
            self._last_research_at = now_monotonic
            if opt("collect_market_observations"):
                from game_observations import (collect_external_hub_demand, collect_external_route_details,
                                               collect_hub_market_prices, collect_owned_hub_demand,
                                               collect_owned_route_details)

                self._guard(lambda: collect_hub_market_prices(
                    self, per_cycle=max(1, min(10, self.config.get_int("settings", "hub_prices_per_cycle", 3)))),
                    "coletar preços de compra de hubs")
                self._guard(lambda: collect_owned_hub_demand(self), "coletar demanda dos hubs")
                if self.config.get_bool("investment", "planning_enabled"):
                    from owned_delivery_coverage import collect_owned_delivery_coverage

                    self._guard(lambda: collect_owned_delivery_coverage(self), "conferir cobertura dos hubs de entrega")
                    self._guard(lambda: collect_owned_route_details(self), "coletar detalhes das rotas")
                    self._guard(lambda: collect_external_hub_demand(self), "coletar demanda de hubs externos")
                    self._guard(lambda: collect_external_route_details(self), "coletar detalhes de rotas externas")
            if opt("collect_engine_catalog"):
                from game_observations import collect_aircraft_engine_catalog

                self._guard(lambda: collect_aircraft_engine_catalog(
                    self, per_cycle=max(1, min(10, self.config.get_int("settings", "engine_models_per_cycle", 2)))),
                    "pesquisar motores de aeronaves")
            if opt("collect_market_observations") and self.config.get_bool("investment", "planning_enabled"):
                from game_observations import collect_hub_stopovers

                self._guard(lambda: collect_hub_stopovers(self), "pesquisar escalas e pistas por trecho")
            from owned_hub_research_ingestion import ingest_owned_hub_research_inputs

            self._guard(ingest_owned_hub_research_inputs,
                        "consolidar pesquisas pendentes de hubs e aeronaves")
        if self.config.get_bool("investment", "planning_enabled"):
            from planning_cycle import capture_and_plan
            from finance_observations import collect_finance_observations
            from staff_observations import collect_staff_observations

            self._guard(lambda: collect_finance_observations(self),
                        "conferir resumo financeiro das últimas 24 horas")
            self._guard(lambda: collect_staff_observations(self),
                        "conferir quadro de pessoal e salários diários")
            self._guard(self._read_header, "atualizar saldo para o planejamento")
            self._guard(lambda: capture_and_plan(self), "consolidar evidências e replanejar expansão")
            from fleet_automation import run_fleet_automation_cycle

            fleet_auto_outcome: dict = {}
            self._guard(
                lambda: fleet_auto_outcome.update(run_fleet_automation_cycle(self) or {}),
                "avaliar compra automática de hangar e troca de modelo",
            )
            from autonomous_aircraft_order import (
                evaluate_and_execute_autonomous_aircraft,
                is_autonomous_g4_enabled,
            )

            swap_sold_now = (
                isinstance(fleet_auto_outcome.get("swap"), dict)
                and fleet_auto_outcome["swap"].get("state") == "sold"
            )
            if is_autonomous_g4_enabled(self.config):
                self._guard(
                    lambda: evaluate_and_execute_autonomous_aircraft(
                        self,
                        min_interval_seconds=0.0 if swap_sold_now else 300.0,
                    ),
                    "avaliar compra autônoma de aeronave (G4)",
                )
        if opt("auto_reprice_routes"):
            from route_reprice import run_route_reprice_cycle

            self._guard(lambda: run_route_reprice_cycle(self), "reajustar tarifas de rotas existentes")
        from staff_training import run_staff_training_cycle

        self._guard(lambda: run_staff_training_cycle(self), "conferir e distribuir pontos de treinamento")
        if (self.config.get_bool("investment", "planning_enabled")
                and opt("telegram_expansion")):
            from expansion_alerts import publish_expansion_alert

            self._guard(lambda: publish_expansion_alert(self), "enviar recomendações de expansão")
        if opt("telegram_investment_daily"):
            from investment_daily import publish_investment_daily

            self._guard(lambda: publish_investment_daily(self), "enviar resumo diário de investimentos")
        if opt("telegram_investment_events"):
            from investment_events import publish_investment_event

            self._guard(lambda: publish_investment_event(self), "notificar evento de investimento")
        self._guard(self._maybe_daily_summary, "enviar o resumo diário")

    def _observation_cycle(self) -> None:
        """Read the native evidence on the browser-owning thread, independent of automation settings."""
        from audited_game_snapshot import capture_game_snapshot
        from demand_events import collect_demand_events
        from finance_observations import collect_finance_observations
        from game_observations import (collect_aircraft_engine_catalog, collect_external_hub_demand,
                                       collect_external_route_details, collect_hub_market_prices,
                                       collect_owned_hub_demand, collect_owned_route_details,
                                       collect_owned_route_search_universe)
        from hub_operations import collect_hub_operations
        from owned_delivery_coverage import collect_owned_delivery_coverage
        from staff_observations import collect_staff_observations

        log.info("Consultando a companhia aérea [SOMENTE LEITURA].")
        started_at = time.time()
        country_windows = []
        delivery_hubs = {}
        operational_evidence = {"country_search_windows": country_windows, "delivery_hubs": delivery_hubs}
        self._next_event = None
        for action, label in (
            (self._read_mode, "ler o modo de jogo"),
            (lambda: self._check_market(observation_only=True), "consultar combustível / CO₂"),
            (lambda: operational_evidence.update(pending=manage_fleet(self, observation_only=True)),
             "conferir frota e prévia de rota"),
            (lambda: operational_evidence.update(demand_events=collect_demand_events(self)),
             "consultar eventos de demanda"),
            (lambda: operational_evidence.update(route_search_universe=collect_owned_route_search_universe(self)),
             "enumerar países pesquisáveis por hub próprio"),
            (lambda: collect_owned_hub_demand(self, country_windows=country_windows), "coletar demanda dos hubs"),
            (lambda: operational_evidence.update(hubs=collect_hub_operations(self)),
             "conferir operações dos hubs"),
            (lambda: collect_owned_route_details(self), "coletar detalhes das rotas"),
            (lambda: collect_hub_market_prices(self), "consultar preços de novos hubs"),
            (lambda: collect_external_hub_demand(self, observation_only=True), "pesquisar demanda externa"),
            (lambda: collect_external_route_details(self, observation_only=True), "conferir detalhe de rota externa"),
            (lambda: collect_aircraft_engine_catalog(self), "pesquisar catálogo de aeronaves e motores"),
            (lambda: collect_owned_delivery_coverage(self, observation=delivery_hubs),
             "conferir cobertura dos hubs de entrega"),
            (lambda: collect_finance_observations(self), "conferir resumo financeiro"),
            (lambda: collect_staff_observations(self), "conferir quadro de pessoal"),
            (self._read_header, "consultar saldo e pontos"),
        ):
            if self.stopping:
                break
            self._guard(action, label)
        if self.stopping:
            return
        self._require_observation_session()
        self._verify_observation_company()
        confirmed_at = time.time()
        if not self.stopping:
            self._guard(lambda: capture_game_snapshot(self, read_only_window=(started_at, confirmed_at),
                                                      operational_evidence=operational_evidence),
                        "gravar captura auditada")
            self._guard(lambda: prepare_requested_scan(self, operational_evidence.get("route_search_universe")),
                        "preparar pesquisa de demanda")

    def _guard(self, action: Callable[[], None], what: str) -> None:
        """Run one step of the cycle; a failing step is logged and the next ones still run.

        Only a dead browser (closed window, lost session) ends the run: _run() then closes Chrome and the
        automatic restart opens it again.
        """
        self._current_step = what
        self._step_started_at = time.time()
        try:
            action()
            self._consecutive_soft_errors = 0
        except _SOFT_ERRORS as exc:
            self._consecutive_soft_errors = int(getattr(self, "_consecutive_soft_errors", 0)) + 1
            log.warning("Problema ao %s: %s. Será retomado no próximo ciclo.", what, exc.__class__.__name__)
            log.debug("Detalhes:", exc_info=True)
            self.close_popup(quiet=True)
        except Exception as exc:  # noqa: BLE001 - an optional step (marketing, checklist ...) must not stop departures
            if self._stop.is_set() or not self._browser_alive():
                raise
            self._consecutive_soft_errors = int(getattr(self, "_consecutive_soft_errors", 0)) + 1
            detail = (str(exc).splitlines() or [""])[0][:160]
            log.error("Erro inesperado ao %s: %s%s. Continuando as demais etapas do ciclo.", what, exc.__class__.__name__,
                      f" ({detail})" if detail else "")
            log.debug("Traceback:", exc_info=True)
            self.close_popup(quiet=True)
        finally:
            self._current_step = None
            self._step_started_at = None

    def _browser_alive(self) -> bool:
        try:
            self.driver.current_url  # noqa: B018 - raises when the window or the session is gone
            return True
        except Exception:  # noqa: BLE001
            return False

    def _sync_cash_from_game(self) -> bool:
        """Reload the game's own page and read its authoritative balance.

        Runs exclusively on the bot thread while it is between cycles.
        Web requests NEVER touch Selenium, so remote changes (e.g. in the
        mobile app) can be reflected without risking a concurrent click.
        """
        if self._stop.is_set() or self.driver is None:
            return False
        self.update_stats(money_read_at=None)
        self.driver.refresh()
        if self._stop.is_set():
            return False
        if not self._is_logged_in(timeout=5):
            log_money.warning("Não consegui validar a sessão durante a sincronização do caixa; novo ciclo solicitado.")
            self.run_now()
            return False
        balance = self.read_money()
        if balance is None:
            log_money.warning("Não consegui ler o caixa após atualizar a página; mantendo o último saldo confirmado.")
            return False
        previous = self.stats().money
        self.update_stats(money=balance, money_read_at=time.time())
        if previous != balance:
            log_money.info("Saldo sincronizado com o jogo: $%s (anterior $%s).", fmt(balance), fmt(previous))
        else:
            log_money.debug("Saldo sincronizado sem alteração: $%s.", fmt(balance))
        return True

    def _sleep_until_next_cycle(self) -> None:
        low = max(1, self.config.get_int("settings", "cycle_min_minutes", 5))
        high = max(low, self.config.get_int("settings", "cycle_max_minutes", 10))
        seconds = random.uniform(low * 60, high * 60)
        reason = ""
        if self._next_event is not None and self._next_event[0] + 20 < seconds:
            seconds = max(60.0, self._next_event[0] + 20)
            reason = f" (verificação antecipada: {self._next_event[1]})"
        self.next_cycle_at = time.time() + seconds
        log.info("Próxima verificação em %d min %02d s%s.", seconds // 60, seconds % 60, reason)
        deadline = time.monotonic() + seconds
        demand_store = DemandStore()
        next_cash_check = deadline
        if not self._observation_only:
            interval = max(30, min(600, self.config.get_int("settings", "cash_sync_seconds", 60)))
            next_cash_check = time.monotonic() + interval
        next_demand_poll = 0.0
        try:
            with self._probe_condition:
                self._probe_ready = True
            while not self._stop.is_set():
                if self._wake.is_set() or time.monotonic() >= deadline:
                    break
                request = None
                target = None
                now = time.monotonic()
                work = None
                if (now >= next_demand_poll
                        and min(deadline, next_cash_check) - now >= (40 if self._observation_only else 20)):
                    work = requested_work(demand_store)
                demand_ready = work == "batch" or (self._observation_only and work == "catalog")
                demand_reserved = False
                with self._probe_condition:
                    if self._probe_request is None and not self._wake.is_set() and not self._stop.is_set():
                        if demand_ready:
                            self._probe_ready = False
                            demand_reserved = True
                        else:
                            remaining = max(0.0, min(deadline, next_cash_check) - time.monotonic())
                            if self._observation_only:
                                remaining = min(remaining, 5.0)
                            self._probe_condition.wait(remaining)
                    if self._wake.is_set() or self._stop.is_set():
                        break
                    if self._probe_request is not None:
                        queued = self._probe_request
                        self._probe_request = None
                        queued_target = getattr(self, "_probe_target", None)
                        self._probe_target = None
                        if queued.set_running_or_notify_cancel():
                            # Leave the scheduled cycle and cash sync their time window.
                            minimum_idle = PROBE_MIN_IDLE_SECONDS
                            if isinstance(queued_target, str):
                                minimum_idle = FLIGHT_HISTORY_MIN_IDLE_SECONDS
                            elif isinstance(queued_target, AircraftPreviewRequest):
                                minimum_idle = AIRCRAFT_PREVIEW_MIN_IDLE_SECONDS
                            elif isinstance(queued_target, RouteObservationRequest):
                                minimum_idle = ROUTE_OBSERVATION_MIN_IDLE_SECONDS
                            elif isinstance(queued_target, tuple) and queued_target[:1] == ("delivery_hubs",):
                                minimum_idle = DELIVERY_HUBS_MIN_IDLE_SECONDS
                            elif isinstance(queued_target, tuple) and queued_target[:1] == ("staff_training_refresh",):
                                minimum_idle = 15.0
                            elif isinstance(queued_target, AssistedOrderRequest):
                                minimum_idle = ASSISTED_ORDER_MIN_IDLE_SECONDS
                            if deadline - time.monotonic() < minimum_idle:
                                queued.set_result(("busy", None))
                            else:
                                self._probe_ready = False
                                request = queued
                                target = queued_target
                if request is not None or demand_reserved:
                    try:
                        if request is not None:
                            self._current_step = "consulta administrativa autenticada"
                            self._step_started_at = time.time()
                            self._execute_game_source_probe(request, target)
                            # Defer cooperative cash sync cleanly instead of rejecting probes with HTTP 409.
                            if not self._observation_only and time.monotonic() >= next_cash_check:
                                interval = max(30, min(600, self.config.get_int("settings", "cash_sync_seconds", 60)))
                                next_cash_check = time.monotonic() + interval
                        elif work == "catalog":
                            self._guard(lambda: prepare_requested_scan(self), "preparar pesquisa de demanda")
                            next_demand_poll = time.monotonic() + 5
                        else:
                            self._guard(lambda: run_demand_slice(self, demand_store), "coletar lote de demanda")
                    finally:
                        self._current_step = None
                        self._step_started_at = None
                        with self._probe_condition:
                            self._probe_ready = True
                    continue
                if time.monotonic() >= deadline:
                    break
                if not self._observation_only and time.monotonic() >= next_cash_check:
                    with self._probe_condition:
                        self._probe_ready = False
                    try:
                        self._sync_cash_from_game()
                    except _SOFT_ERRORS as exc:
                        log_money.warning("Não consegui sincronizar o caixa (%s); tentarei novamente.", exc.__class__.__name__)
                    finally:
                        with self._probe_condition:
                            self._probe_ready = True
                    # Cash reads and probes stay on the same worker thread.
                    interval = max(30, min(600, self.config.get_int("settings", "cash_sync_seconds", 60)))
                    next_cash_check = time.monotonic() + interval
        finally:
            with self._probe_condition:
                self._probe_ready = False
                pending = self._probe_request
                self._probe_request = None
                self._probe_target = None
                if pending is not None and pending.set_running_or_notify_cancel():
                    pending.set_result(("busy", None))
            self._wake.clear()
            self.next_cycle_at = None

    def note_event(self, seconds: Optional[int], what: str) -> None:
        """Remember the earliest upcoming event (landing, price change) to shorten the next wait."""
        if seconds is None or seconds < 0:
            return
        if self._next_event is None or seconds < self._next_event[0]:
            self._next_event = (int(seconds), what)

    @staticmethod
    def _require_game_origin(url: str) -> None:
        origin = urlsplit(url)
        if origin.scheme != "https" or origin.netloc.lower() not in {"www.airlinemanager.com", "airlinemanager.com"}:
            raise RuntimeError("Origem do AM4 não reconhecida no modo de observação.")

    def _require_observation_session(self) -> None:
        self._require_game_origin(self.driver.current_url)
        if not self._is_logged_in(timeout=5):
            self.update_stats(money_read_at=None)
            raise RuntimeError("Sessão do worker indisponível. Autentique o perfil Chrome antes da observação.")

    def _wait_for_observation_login(self) -> bool:
        timeout_seconds = 300
        deadline = time.monotonic() + timeout_seconds
        log_login.info("Aguardando login manual no Chrome do worker por até %d s.", timeout_seconds)
        while not self._stop.is_set():
            self._require_game_origin(self.driver.current_url)
            if self._is_logged_in(timeout=0):
                return not self._stop.is_set()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.update_stats(money_read_at=None)
                raise RuntimeError("Tempo limite para login manual no Chrome do worker.")
            self._stop.wait(min(1, remaining))
        return False

    def _verify_observation_company(self) -> None:
        selector = (By.CSS_SELECTOR, "#popup #companyAction .font-weight-bold")
        previous_fields = self.driver.find_elements(*selector)

        def read_company_id(driver):
            matches = []
            for field in driver.find_elements(*selector):
                if field not in previous_fields and field.is_displayed():
                    match = re.fullmatch(
                        r"(?:User\s+ID|ID\s+do\s+usuário)\s*:\s*([1-9][0-9]{0,13})",
                        field.text.strip(),
                        re.IGNORECASE,
                    )
                    if match:
                        matches.append(match[1])
            return matches[0] if len(matches) == 1 else None

        wait = WebDriverWait(self.driver, 15, ignored_exceptions=(StaleElementReferenceException,))
        try:
            try:
                button = wait.until(
                    EC.element_to_be_clickable((By.CSS_SELECTOR, "#smallMainMenu #mapAcList"))
                )
                # Dispatch on the menu control itself, independent of pointer hit-testing.
                self.js("arguments[0].click();", button)
                company_id = wait.until(read_company_id)
            except TimeoutException as exc:
                raise RuntimeError("Identidade da companhia sem confirmação no modo de observação.") from exc
            if self._observation_company_id not in (None, company_id):
                raise RuntimeError("Identidade da companhia mudou durante o ciclo de observação.")
            self._observation_company_id = company_id
        finally:
            self.close_popup(quiet=True)

    def _ensure_session(self) -> None:
        # Raises WebDriverException (fatal) when the user closed the browser.
        self.driver.current_url  # noqa: B018
        if self._is_logged_in(timeout=5):
            return
        self.update_stats(money_read_at=None)
        log_login.warning("Sessão perdida; tentando entrar novamente ...")
        self.state = BotState.LOGGING_IN
        self.driver.get(self.config.get("app", "url", "https://www.airlinemanager.com/"))
        if not self._login():
            if self._awaiting_credentials:
                return
            raise RuntimeError("Não foi possível realizar login novamente")
        self.state = BotState.RUNNING

    # ------------------------------------------------------------------ login
    def _login(self) -> bool:
        if self._is_logged_in(timeout=5):
            log_login.info("Sessão já iniciada (restaurada).")
            return True

        self.config.reload_secrets()
        username, password = self.config.credentials
        timeout = max(30, self.config.get_int("settings", "login_timeout", 300))

        if username and password:
            log_login.info("Fazendo login como %s ...", _mask_email(username))
            self._open_login_form()
            self._type(self._sel("login_email"), username)
            self._type(self._sel("login_password"), password)
            remember = self._find(self._sel("login_remember"), timeout=5)
            if remember is not None and not remember.is_selected():
                self.pause()
                self.click_element(remember)  # styled checkbox: the input itself is not clickable
            self._click(self._sel("login_submit"))
        elif not self._wait_for_login and self.config.get_bool("options", "headless"):
            self._awaiting_credentials = True
            log_login.warning(
                "Sem sessão ativa e sem credenciais em modo invisível (headless): configure e-mail e senha "
                "em Parâmetros → Conta & Acesso e clique em Iniciar (ou desative o modo invisível para login manual)."
            )
            return False
        else:
            log_login.warning("Sem credenciais: faça login manualmente na janela do Chrome.")

        started = time.time()
        warned = False
        while not self._stop.is_set() and time.time() - started < timeout:
            if self._is_logged_in(timeout=3):
                log_login.info("Login realizado.")
                return True
            if not warned and time.time() - started > 20:
                log_login.warning(
                    "Ainda sem sessão. Se o site apresentar um CAPTCHA ou erro, conclua o login manualmente "
                    "(aguardarei até %d s).",
                    timeout,
                )
                warned = True
            self._stop.wait(2)
        return False

    def _is_logged_in(self, timeout: float) -> bool:
        if self._find(self._sel("money"), timeout=timeout) is None:
            return False
        # The landing page keeps a hidden login form in the DOM; the game page has none.
        return not self.driver.find_elements(By.XPATH, self._sel("login_form"))

    def _open_login_form(self) -> None:
        try:
            # Same call the site's own "Log in" button makes.
            self.js("login('show');")
        except JavascriptException:
            self._click("//button[contains(@onclick, \"signup('show')\")]")
            self._click("//button[contains(@onclick, \"login('show')\")]")
        WebDriverWait(self.driver, 10).until(
            EC.visibility_of_element_located((By.XPATH, self._sel("login_email")))
        )

    # ------------------------------------------------------------------ actions
    def _check_tutorial(self) -> None:
        # While the in-game tutorial is active (global `intro` > 0) the site's Ajax()
        # helper silently drops most actions, so departures and purchases would be no-ops.
        intro = self.js("return (typeof intro === 'undefined') ? null : Number(intro);")
        if intro:
            log.warning(
                "O tutorial do jogo está ativo (intro=%s): o site bloqueia decolagens e compras até "
                "a conclusão. Finalize ou feche o tutorial na janela do navegador.",
                intro,
            )

    def request_game_language(self) -> None:
        """The interface language changed: put the game account in the same language at the next check."""
        self._language_checked = False

    def _sync_game_language(self) -> None:
        # Game settings popup: #langSelection (es, en, fr ...) and #btnSave send every setting with the language.
        wanted = self.config.get("app", "language")
        self._language_checked = True  # one attempt per run / change, whatever happens
        if not wanted:
            return
        self.open_popup("user_settings.php", "Settings", "nav_settings")
        current = self.js("var s = document.getElementById('langSelection'); return s ? s.value : null;")
        if current is None:
            log.warning("Não encontrei o seletor de idioma nas configurações do jogo.")
            self.close_popup()
            return
        if wanted in ("pt_BR", "pt-BR", "pt"):
            # Only select Brazilian Portuguese if the game actually offers it.
            # Never send an unsupported language code to the game's settings form.
            wanted = self.js("""
                var s = document.getElementById('langSelection');
                if (!s) return null;
                var accepted = ['pt-BR', 'pt_BR', 'pt', 'br'];
                var options = Array.from(s.options).map(o => o.value);
                return accepted.find(v => options.includes(v)) || null;
            """)
            if not wanted:
                log.info("O jogo não oferece português (Brasil) nas opções de idioma; o idioma atual será mantido.")
                self.close_popup()
                return
        if current == wanted:
            log.debug("O jogo já está no idioma da interface (%s).", wanted)
            self.close_popup()
            return
        if self.dry_run:
            log.info("[SIMULAÇÃO] Alteraria o idioma do jogo de «%s» para «%s».", current, wanted)
            self.close_popup()
            return
        self.js("$('#langSelection').val(arguments[0]).trigger('change'); $('#btnSave').click();", wanted)
        self._stop.wait(3)
        self.driver.get(self.config.get("app", "url", "https://www.airlinemanager.com/"))  # the page reloads in the new language
        if self._is_logged_in(timeout=20):
            log.info("Idioma do jogo alterado de «%s» para «%s».", current, wanted)
        else:
            self._language_checked = False
            log.warning("Alterei o idioma do jogo, mas a página não recarregou; verificarei na "
                        "próxima verificação.")

    def _read_mode(self) -> None:
        # The page's `difficulty` is the flight speed multiplier: 1.5 in easy mode, 1 in realism (gamemode.py).
        with self._stats_lock:
            self._stats.mode_read_at = None
        difficulty = self.js("return typeof difficulty === 'undefined' ? null : difficulty;")
        mode = from_difficulty(difficulty)
        if mode is None:
            return
        if mode is not self.mode or self.stats().mode is None:
            log.info("Modo de jogo: %s (voos com velocidade x%s da aeronave).", mode.label, f"{mode.speed:g}")
        self.mode = mode
        self.update_stats(mode=mode.label, mode_read_at=time.time() if str(difficulty) in ("1", "1.0", "1.5") else None)

    def _read_header(self) -> None:
        self.update_stats(money_read_at=None)
        money = game_whole_number(self._text(self._sel("money"), timeout=5), currency=True)
        points = to_int(self._text(self._sel("points"), timeout=3))
        self.update_stats(money=money, points=points,
                          money_read_at=time.time() if money is not None else None)
        stats = self.stats()
        if money is not None and add_money_sample(self._state, money, fuel=stats.fuel, co2=stats.co2):
            self._save_state()
        rate = self.income_per_day()
        self.update_stats(income_day=rate)
        rate_note = f" | receita líquida ~${fmt(rate)}/dia" if rate is not None else ""
        log_money.info("Dinheiro: $%s | Pontos: %s%s", fmt(money), fmt(points), rate_note)

    def _read_flights(self) -> None:
        # The status list keeps a live countdown per in-flight aircraft even while hidden.
        texts = self.js(
            "return Array.from(document.querySelectorAll('#inflightList .countdown_amount')).map(e => e.textContent);"
        ) or []
        remaining = [seconds for seconds in (timer_seconds(t) for t in texts) if seconds is not None]
        self.update_stats(inflight=len(texts))
        if remaining:
            self.note_event(min(remaining), "o próximo pouso")
            log_flights.info("%d aeronaves em voo; próximo pouso em %s.", len(texts), fmt_duration(min(remaining)))

    def _depart_all(self) -> None:
        self._last_depart_remaining_landed = 0
        registry = RouteRegistry()
        if audit_active(self):
            log_flights.warning(
                "AUDITORIA ATIVA: o próprio jogo bloqueia a operação da frota. "
                "Abra 'Go to audit' no jogo e conclua as exigências. "
                "Nenhuma decolagem será enviada enquanto a auditoria estiver ativa."
            )
            registry.record_dispatch_summary({
                "status": "auditoria_ativa",
                "mode": "bloqueado_pelo_jogo",
                "simulation": self.dry_run,
            })
            return
        if has_pending_reroute():
            log_flights.warning("Decolagem automática aguardando a confirmação de uma troca de rota.")
            registry.record_dispatch_summary({
                "status": "troca_de_rota_pendente", "mode": "bloqueado", "simulation": self.dry_run,
            })
            return
        from maintenance_batch import MaintenanceBatchStore

        maint_hold_wave = MaintenanceBatchStore().active_departure_hold()
        if maint_hold_wave is not None:
            pending_away = set(str(x) for x in (maint_hold_wave.get("pending_away_ids") or ()))
            landed_rows = []
            try:
                from selective_depart import _LANDED_JS
                landed_rows = self.js(_LANDED_JS) or []
            except Exception:  # noqa: BLE001
                landed_rows = []
            landed_ids = [str(r.get("id") or "") for r in landed_rows if isinstance(r, dict) and r.get("id")]
            returning_landed = [aid for aid in landed_ids if aid in pending_away]
            if not returning_landed:
                log_flights.info(
                    "Parada geral de manutenção ativa: decolagens retidas aguardando %d aeronave(s) "
                    "fora da base retornarem para entrar em manutenção juntas.",
                    len(pending_away),
                )
                registry.record_dispatch_summary({
                    "status": "parada_geral_manutencao",
                    "mode": "bloqueado_manutencao",
                    "pending_away": len(pending_away),
                    "simulation": self.dry_run,
                })
                return
            hold_blocked = {aid: "parada_geral_manutencao" for aid in landed_ids if aid not in pending_away}
            log_flights.info(
                "Parada geral de manutenção: liberando retorno à base de %d aeronave(s) pousadas fora do hub "
                "(retendo %d demais pousadas).",
                len(returning_landed), len(hold_blocked),
            )
            self.open_popup("routes_main.php", "Routes", "nav_routes")
            try:
                selective_dispatch(self, registry, extra_blocked=hold_blocked)
            finally:
                self.close_popup()
            return
        allow_duplicates = self.config.get_bool("options", "allow_duplicate_routes", False)
        auto_route = self.config.get_bool("options", "auto_route", False)
        # Creation/optimization policy must NOT silently control departure.
        # Existing identical routes remain eligible for Depart All unless the
        # operator independently enables the departure interlock.
        block_duplicate_departures = self.config.get_bool(
            "options", "block_duplicate_departures", False
        )
        selective = self.config.get_bool("options", "selective_depart", True)
        report = registry.snapshot(allow_duplicates=allow_duplicates)
        duplicates = report["duplicate_routes"]
        must_hold = block_duplicate_departures and duplicates > 0
        mode = "seletivo" if must_hold and selective else (
            "bloqueado" if must_hold else "geral"
        )
        log_flights.info(
            "Diagnóstico de decolagem: automático ATIVADO | simulação=%s | "
            "rotas automáticas=%s | permitir novas duplicidades=%s | "
            "bloquear decolagens duplicadas=%s | despacho individual=%s | "
            "duplicidades conhecidas=%d (%d aeronaves) | modo=%s. "
            "O histórico de rotas pode estar incompleto.",
            "SIM" if self.dry_run else "NÃO",
            "SIM" if auto_route else "NÃO",
            "SIM" if allow_duplicates else "NÃO",
            "SIM" if block_duplicate_departures else "NÃO",
            "SIM" if selective else "NÃO",
            duplicates, report["affected_aircraft"], mode,
        )
        if duplicates and not block_duplicate_departures:
            log_flights.warning(
                "Diagnóstico de decolagem: %d rota(s) duplicada(s) conhecidas. "
                "Decolagem geral PERMITIDA pela política de DESPACHO independente "
                "da criação de rotas; poderá decolar aeronaves dessas rotas. "
                "Para impedir isso, ative Bloquear decolagens com rotas duplicadas.",
                duplicates,
            )
        skip_unprofitable = self.config.get_bool("options", "skip_unprofitable_departures", False)
        initial_state = _read_bulk_depart_state(self)
        popup_still_open = False
        if must_hold or skip_unprofitable or initial_state is None:
            self.open_popup("routes_main.php", "Routes", "nav_routes")
            popup_still_open = True
        profit_blocked: dict[str, str] = {}
        if skip_unprofitable:
            from dispatch_profitability import evaluate_ready_departures

            prof = evaluate_ready_departures(self, registry)
            profit_blocked = dict(prof.get("blocked_ids") or {})
            if profit_blocked and prof.get("approved_count", 0) == 0:
                log_flights.warning(
                    "Decolagem retida: todas as %d aeronaves prontas estão com demanda "
                    "insuficiente para cobrir os custos do voo.",
                    len(profit_blocked),
                )
                registry.record_dispatch_summary({
                    "status": "todas_rotas_sem_lucro",
                    "mode": "bloqueado_demanda",
                    "duplicates_known": duplicates,
                    "blocked": len(profit_blocked),
                    "simulation": self.dry_run,
                    "blocked_aircraft": [
                        {"id": r["aircraft_id"], "registration": r["registration"], "reason": r["reason"]}
                        for r in (prof.get("blocked_aircraft") or [])[:40]
                    ],
                })
                self.close_popup()
                return
        if must_hold or profit_blocked:
            if selective or profit_blocked:
                if profit_blocked:
                    log_flights.info(
                        "Análise de demanda pré-despacho reteve %d aeronave(s) sem lucro; "
                        "despachando individualmente apenas as lucrativas.",
                        len(profit_blocked),
                    )
                else:
                    log_flights.warning(
                        "Decolagem geral desativada por %d rota(s) duplicada(s). "
                        "Verificando controles individuais do jogo para liberar "
                        "apenas as aeronaves aprovadas.",
                        duplicates,
                    )
                try:
                    if profit_blocked:
                        selective_dispatch(self, registry, extra_blocked=profit_blocked)
                    else:
                        selective_dispatch(self, registry)
                finally:
                    self.close_popup()
            else:
                log_flights.warning(
                    "Decolagem geral bloqueada pela política de rotas: "
                    "%d rotas duplicadas (%d aeronaves envolvidas). "
                    "Ative Despacho individual seguro para tentar decolar "
                    "apenas os aviões aprovados.",
                    duplicates, report["affected_aircraft"],
                )
                registry.record_dispatch_summary({
                    "status": "duplicidades_sem_despacho_seletivo",
                    "mode": "bloqueado",
                    "duplicates_known": duplicates,
                    "simulation": self.dry_run,
                })
                self.close_popup()
            return

        # AM4's popup #departAll only dispatches the currently rendered page of routes.php
        # (often just 1-2 planes when page 1 is mostly in-flight), whereas the sidebar
        # #listDepartAll button (Landed tab) triggers route_depart.php?mode=all&ids=x
        # across the entire fleet. Prefer #listDepartAll when landed aircraft exist in the
        # live DOM, falling back to #departAll if unavailable, and loop until all batches depart.
        max_batches = 25
        last_state = initial_state
        using_sidebar = False
        active_btn = None
        current_routes_url = "routes.php"
        routes_pages_checked = 0

        if initial_state is not None and initial_state["landed"] > 0:
            if not self.dry_run:
                sidebar_btn = _find_sidebar_depart_button(self, activate_tab=True)
                popup_still_open = False
                if sidebar_btn is not None:
                    active_btn = sidebar_btn
                    using_sidebar = True
                else:
                    self.open_popup("routes_main.php", "Routes", "nav_routes")
                    popup_still_open = True
                    active_btn, current_routes_url, routes_pages_checked = _find_routes_depart_all_button(self)
            else:
                active_btn = _find_sidebar_depart_button(self, activate_tab=False)
                if active_btn is None:
                    if not popup_still_open:
                        self.open_popup("routes_main.php", "Routes", "nav_routes")
                        popup_still_open = True
                    active_btn, current_routes_url, routes_pages_checked = _find_routes_depart_all_button(self)
        elif initial_state is None:
            active_btn, current_routes_url, routes_pages_checked = _find_routes_depart_all_button(self, max_pages=1)

        dispatch_status = "sem_aeronaves_prontas"
        batches_sent = 0
        total_departed = 0
        tried_fallback = False

        if active_btn is None:
            if initial_state is not None and initial_state["landed"] > 0:
                diag = _diagnose_depart_controls(self)
                suffix = f" | {diag}, paginas_routes={routes_pages_checked}" if diag else ""
                log_flights.info(
                    "Diagnóstico de decolagem: nenhuma decolagem disponível (%d pousadas, botão geral inativo%s).",
                    initial_state["landed"], suffix,
                )
                self._last_depart_remaining_landed = initial_state["landed"]
            else:
                log_flights.info("Diagnóstico de decolagem: nenhuma decolagem disponível (botão geral inativo).")
        elif self.dry_run:
            dispatch_status = "simulacao_geral"
            log_flights.info("Diagnóstico de decolagem: [SIMULAÇÃO] botão geral disponível; nenhuma ordem enviada.")
        else:
            while active_btn is not None and batches_sent < max_batches and not getattr(self, "stopping", False):
                self.pause()
                # Re-read the flag immediately before triggering the irreversible action.
                if self.dry_run:
                    log_flights.info("[SIMULAÇÃO] Decolagem cancelada; o modo simulação está ativo.")
                    if popup_still_open:
                        self.close_popup()
                    return
                state_after, batch_departed = _click_bulk_depart_batch(self, active_btn, last_state)
                batches_sent += 1
                total_departed += batch_departed
                self.count("departures")
                last_state = state_after
                if state_after is None:
                    # No live DOM state available (e.g. unit-test stubs): single legacy click.
                    break
                remaining = state_after["landed"]
                self._last_depart_remaining_landed = remaining
                if remaining <= 0:
                    break
                if batch_departed <= 0:
                    if not tried_fallback:
                        tried_fallback = True
                        if using_sidebar:
                            self.open_popup("routes_main.php", "Routes", "nav_routes")
                            popup_still_open = True
                            alt, current_routes_url, _ = _find_routes_depart_all_button(self)
                            if alt is not None:
                                using_sidebar = False
                                active_btn = alt
                                log_flights.info(
                                    "Diagnóstico de decolagem: %d aeronave(s) ainda pousadas após barra lateral; "
                                    "tentando #departAll em Routes.",
                                    remaining,
                                )
                                continue
                        else:
                            alt = _find_sidebar_depart_button(self, activate_tab=True)
                            popup_still_open = False
                            if alt is not None:
                                using_sidebar = True
                                active_btn = alt
                                log_flights.info(
                                    "Diagnóstico de decolagem: %d aeronave(s) ainda pousadas após #departAll; "
                                    "tentando botão geral da barra lateral.",
                                    remaining,
                                )
                                continue
                    log_flights.warning(
                        "Diagnóstico de decolagem: %d aeronave(s) permanecem pousadas sem avanço após "
                        "%d lote(s) (possível falta de combustível, CO₂, manutenção ou retenção do jogo).",
                        remaining, batches_sent,
                    )
                    break
                log_flights.info(
                    "Diagnóstico de decolagem: lote %d enviado via %s (%d decolaram; %d ainda pousadas) — "
                    "enviando próximo lote.",
                    batches_sent, "barra lateral" if using_sidebar else "Routes",
                    batch_departed, remaining,
                )
                next_btn = None
                if using_sidebar:
                    next_btn = _find_sidebar_depart_button(self, activate_tab=False)
                    if next_btn is None:
                        next_btn = _find_sidebar_depart_button(self, activate_tab=True)
                else:
                    ajax_fn = getattr(self, "ajax", None)
                    if callable(ajax_fn):
                        try:
                            ajax_fn(current_routes_url or "routes.php", "routeAction", timeout=10)
                        except (TimeoutException, WebDriverException):
                            pass
                    cand, current_routes_url, _ = _find_routes_depart_all_button(self)
                    if cand is not None:
                        next_btn = cand
                    if next_btn is None:
                        alt = _find_sidebar_depart_button(self, activate_tab=True)
                        popup_still_open = False
                        if alt is not None:
                            using_sidebar = True
                            next_btn = alt
                active_btn = next_btn

            remaining_final = last_state["landed"] if last_state is not None else None
            if last_state is None:
                dispatch_status = "comando_geral_enviado_sem_confirmacao_individual"
                log_flights.info(
                    "Diagnóstico de decolagem: comando geral enviado; "
                    "quantidade e confirmação individual de voos ainda não verificadas."
                )
            else:
                self._last_depart_remaining_landed = remaining_final or 0
                dispatch_status = (
                    "decolagem_geral_concluida" if remaining_final == 0
                    else "decolagem_geral_parcial"
                )
                log_flights.info(
                    "Diagnóstico de decolagem: comando geral enviado em %d lote(s) "
                    "(%d aeronaves decolaram; %d permanecem pousadas).",
                    batches_sent, total_departed, remaining_final,
                )
            if self.config.get_bool("options", "telegram_departures"):
                if last_state is None:
                    self.notify("✈️ Comando geral de decolagem enviado. Confirmação individual pendente.", silent=True, category="departures")
                else:
                    self.notify(
                        f"✈️ Decolagem geral concluída em {batches_sent} lote(s): {total_departed} aeronave(s) decolaram"
                        + (f" ({remaining_final} ainda pousadas)." if remaining_final else "."),
                        silent=True, category="departures",
                    )
        summary_payload = {
            "status": dispatch_status,
            "mode": "geral",
            "duplicates_known": duplicates,
            "simulation": self.dry_run,
        }
        if last_state is not None:
            summary_payload["departed"] = total_departed
            summary_payload["batches"] = batches_sent
            summary_payload["remaining_landed"] = last_state["landed"]
        registry.record_dispatch_summary(summary_payload)
        if popup_still_open:
            self.close_popup()

    def _check_market(self, *, observation_only: bool = False) -> None:
        planning = observation_only or (self.config.get_bool("investment", "planning_enabled")
                                        and self.config.get_bool("options", "collect_market_observations"))
        buy_fuel = not observation_only and self.config.get_bool("options", "autobuy_fuel")
        buy_co2 = not observation_only and self.config.get_bool("options", "autobuy_co2")
        with self._stats_lock:
            if planning or buy_fuel:
                self._stats.fuel_quote = None
            if planning or buy_co2:
                self._stats.co2_quote = None
        self.open_popup("fuel.php", "Fuel", "nav_fuel")
        try:
            if planning or buy_fuel:
                self._trade("fuel", allow_purchase=buy_fuel)
            if planning or buy_co2:
                selector = self._sel("co2_tab")
                if observation_only:
                    selector = ('//*[@id="popup"]//*[@id="popBtn2"'
                                ' and contains(@onclick, "Ajax(\'co2.php\',\'fuelMain\'")]')
                self._click(selector)
                WebDriverWait(self.driver, 10).until(
                    EC.visibility_of_element_located((By.XPATH, self._sel("co2_main")))
                )
                self._trade("co2", allow_purchase=buy_co2)
        finally:
            self.close_popup()

    def _read_market_discount(self, kind: str, panel_text: str) -> tuple[Optional[int], Optional[int], Optional[int]]:
        """Read any active discount coupon badge (e.g. '-25%') and #sumCost from the market popup."""
        badge_text = None
        try:
            discount_sel = self._sel(f"{kind}_discount")
        except KeyError:
            discount_sel = ""
        if discount_sel:
            badge_text = self._text(discount_sel, timeout=0)
        badge_pct = parse_discount_pct(badge_text, strict_minus=False)
        if badge_pct is None:
            badge_pct = parse_discount_pct(panel_text, strict_minus=True)

        sum_cost = None
        amount_val = None
        try:
            sum_sel = self._sel(f"{kind}_sum_cost")
        except KeyError:
            sum_sel = ""
        if sum_sel:
            sum_cost = to_int(self._text(sum_sel, timeout=0))
        if sum_cost is not None and badge_pct is None:
            try:
                amount_sel = self._sel(f"{kind}_amount")
            except KeyError:
                amount_sel = ""
            if amount_sel:
                amount_el = self._find(amount_sel, timeout=0)
                get_attr = getattr(amount_el, "get_attribute", None)
                if callable(get_attr):
                    amount_val = to_int(get_attr("value"))
            if not amount_val:
                amount_val = 1000
        return badge_pct, sum_cost, amount_val

    def _trade(self, kind: str, *, allow_purchase: bool = True) -> None:
        with self._stats_lock:
            setattr(self._stats, f"{kind}_quote", None)
        label = "CO₂" if kind == "co2" else "combustível"
        tlog = logging.getLogger(f"am4bot.{kind}")
        panel = self._find(self._sel(f"{kind}_main"), timeout=10)
        if panel is None:
            tlog.warning("Não encontrei o painel de %s.", label)
            return
        panel_text = panel.text

        started = time.time()
        timer_before = self._text(self._sel(f"{kind}_timer"), timeout=2)
        price_text = self._text(self._sel(f"{kind}_price"), timeout=5)
        timer_after = self._text(self._sel(f"{kind}_timer"), timeout=2)
        finished = time.time()
        quote = observed_market_quote(price_text, timer_before, timer_after, started, finished)
        with self._stats_lock:
            setattr(self._stats, f"{kind}_quote", quote)
        raw_price = to_int(price_text)
        if raw_price is None:
            raw_price = first_int(_PRICE_RE, panel_text)
        badge_pct, sum_cost, amount_val = self._read_market_discount(kind, panel_text)
        price, discount_pct = effective_market_price(
            raw_price, badge_pct, sum_cost=sum_cost, amount=amount_val
        )
        holding = to_int(self._text(self._sel(f"{kind}_holding"), timeout=2))
        free = to_int(self._text(self._sel(f"{kind}_free"), timeout=2))
        if holding is None:
            holding = first_int(_HOLDING_RE, panel_text)
        if holding is not None and free is not None:
            capacity: Optional[int] = holding + free
        else:
            capacity = first_int(_CAPACITY_RE, panel_text, group=2)
            if free is None and holding is not None and capacity is not None:
                free = capacity - holding
        change_in = timer_seconds(self._text(self._sel(f"{kind}_timer"), timeout=2))
        self.update_stats(**{
            f"{kind}_price": price,
            f"{kind}_raw_price": raw_price,
            f"{kind}_discount_pct": discount_pct,
            kind: holding,
            f"{kind}_capacity": capacity,
        })
        self.note_event(change_in, f"a mudança do preço de {label}")

        if not allow_purchase:
            return

        if raw_price is None or price is None:
            tlog.warning("Não consegui consultar o preço de %s.", label)
            return

        # --- price history: the popup embeds the last 10 prices (one per 30-minute window)
        # Keep regular (undiscounted) market prices in PriceHistory so temporary coupons never skew percentiles.
        raw_start = time.time() - (PRICE_WINDOW_SECONDS - change_in) if change_in is not None else time.time()
        window_start = round(raw_start / PRICE_WINDOW_SECONDS) * PRICE_WINDOW_SECONDS if change_in is not None else raw_start
        series = chart_prices(self.driver.find_element(By.XPATH, self._sel("popup_content")).get_attribute("innerHTML"), kind)
        if series:
            self.history.add_series(kind, series, window_start)
        else:
            self.history.add(kind, raw_price, window_start)
        self.history.save()
        self._update_price_record(kind, tlog)

        # --- buy threshold: the fixed "good price", raised by the history percentile when smart buy is on
        buy_at, excellent_at = buy_thresholds(self.config.get_int("settings", f"{kind}_price_good"))
        history_note = ""
        if self.config.get_bool("options", "smart_buy"):
            days = max(1, self.config.get_int("settings", "history_days", 3))
            pct = self.config.get_int("settings", "buy_percentile", 25)
            summary = self.history.summary(kind, days, pct)
            if summary:
                top_pct = self.config.get_int("settings", "excellent_percentile", 10)
                top = self.history.summary(kind, days, min(top_pct, pct))["threshold"] if top_pct > 0 else None
                buy_at, excellent_at = buy_thresholds(self.config.get_int("settings", f"{kind}_price_good"),
                                                      summary["threshold"], top)
                history_note = (f" | histórico {days}d: mínimo {fmt(summary['min'])}, p{pct} {fmt(summary['threshold'])}, "
                                f"mediana {fmt(summary['median'])} ({summary['samples']} amostras)")
                if excellent_at is not None:
                    history_note += f", excepcional <= ${fmt(excellent_at)}"
            else:
                history_note = f" | histórico curto ({len(self.history.recent(kind, days))} amostras); usando o preço fixo"
        self.update_stats(**{f"{kind}_buy_at": buy_at})

        quantity = self.config.get_int("settings", f"{kind}_quantity_buy")
        use = self.usage_per_day(kind)
        storage = f" | tanque {fmt(holding)} / {fmt(capacity)}" if holding is not None and capacity is not None else ""
        if storage and use:
            storage += f", para ~{holding / use:.1f} dias"
        timer = f" | preço muda em {change_in // 60:02d}:{change_in % 60:02d}" if change_in is not None else ""
        discount_note = f" (cupom -{discount_pct}% sobre ${fmt(raw_price)})" if discount_pct else ""
        tlog.info("Preço de %s: $%s%s (comprar a ≤ $%s)%s%s%s", label, fmt(price), discount_note, fmt(buy_at), storage, timer, history_note)

        # --- how much: fill up at a good price, otherwise only top up a dangerously low stock.
        # An exceptional price (lowest percentile of the history) buys everything the tank and the
        # cash above the reserve allow, and may buy again in the same window as income comes in.
        # Either way never more than stock_days of what the fleet burns (twice that at an exceptional
        # price): money sitting in a tank for weeks earns less than another aircraft.
        reason = ""
        excellent = excellent_at is not None and price <= excellent_at
        topping_up = False
        if price <= buy_at and quantity > 0:
            target = quantity if free is None else min(quantity, free)
            reason = "preço excepcional" if excellent else "bom preço"
            limit = self._stock_limit(use, excellent)
            if limit is not None and holding is not None:
                if holding >= limit:
                    tlog.info("Não comprarei %s (%s): estoque para ~%.1f dias e limite de %.0f dias de consumo.",
                              label, reason, holding / use, limit / use)
                    return
                target = min(target, limit - holding)
        else:
            min_stock_pct = self.config.get_int("settings", "min_stock_pct", 0)
            if holding is None or capacity is None or min_stock_pct <= 0 or holding * 100 >= capacity * min_stock_pct:
                return
            target = capacity * min_stock_pct // 100 - holding
            reason = f"estoque abaixo de {min_stock_pct}%"
            topping_up = True
        if discount_pct:
            reason = f"{reason}, cupom -{discount_pct}%"
        if target <= 0:
            tlog.info("O tanque de %s está cheio; nada a comprar.", label)
            return
        window = int(time.time() // PRICE_WINDOW_SECONDS)
        # A user-configured CO2 price is an explicit standing buy instruction:
        # allow more than one purchase in a price window when stock and funds permit.
        # Keep the once-per-window safeguard for fuel and for CO2 bought only
        # through the adaptive history threshold or emergency stock replenishment.
        fixed_co2_limit = self.config.get_int("settings", "co2_price_good", 0)
        repeat_co2_at_fixed_price = kind == "co2" and fixed_co2_limit > 0 and price <= fixed_co2_limit
        if self._bought_in_window(kind, window) and not (excellent or repeat_co2_at_fixed_price):
            tlog.info("%s já adquirido nesta janela de preço.", label.capitalize())
            return
        if repeat_co2_at_fixed_price and self._bought_in_window(kind, window):
            tlog.info("CO₂ continua dentro do limite configurado ($%s ≤ $%s); nova compra permitida se houver saldo e espaço.", fmt(price), fmt(fixed_co2_limit))
        money = self.stats().money
        if money is not None:
            # Topping up a nearly empty tank keeps the aircraft flying: it may use the reserve.
            reserve = 0 if topping_up else self.config.get_int("settings", "cash_reserve", 0)
            spend_pct = 100 if excellent or topping_up else self.config.get_int("settings", "market_max_spend_pct", 100)
            spendable = max(0, money - reserve) * max(1, min(spend_pct, 100)) // 100
            affordable = market_affordable_quantity(spendable, raw_price, discount_pct)
            if affordable < 1000:
                if not self._bought_in_window(kind, window):
                    tlog.info("Não comprarei %s: os $%s disponíveis acima da reserva são insuficientes (%s).", label, fmt(max(0, money - reserve)), reason)
                return
            target = min(target, affordable)
        quantity = target
        cost = market_purchase_cost(raw_price, quantity, discount_pct)
        icon = "🌿" if kind == "co2" else "⛽"
        if self.dry_run:
            tlog.info("[SIMULAÇÃO] Compraria %s %s a $%s (cerca de $%s, %s).", fmt(quantity), label, fmt(price), fmt(cost), reason)
            self.notify(f"🧪 SIMULAÇÃO: compraria {fmt(quantity)} {label} a ${fmt(price)} (cerca de ${fmt(cost)}, {esc(reason)}).", silent=True, category="simulation")
            self._mark_bought(kind, window)
            return

        amount = WebDriverWait(self.driver, 10).until(
            EC.visibility_of_element_located((By.XPATH, self._sel(f"{kind}_amount")))
        )
        before = self.read_money()
        self.pause()
        amount.clear()
        amount.send_keys(str(quantity))
        self._click(self._sel(f"{kind}_buy"))
        self._mark_bought(kind, window)  # the order went out: it counts for the once-per-window rule, confirmed or not

        def tank_rose() -> bool:
            return holding is not None and (to_int(self._text(self._sel(f"{kind}_holding"), timeout=1)) or 0) > holding

        if not self.confirm_purchase(before, cost, f"a compra de {label}", check=tank_rose):
            return
        bought = self._state.setdefault("bought", {})  # running total, for the measured use per day
        bought[kind] = int(bought.get(kind, 0)) + quantity
        paid = self._state.setdefault("stock_price", {})  # average price of what is in the tank
        unit_paid = round(cost * 1000 / quantity, 1) if quantity > 0 and cost > 0 else float(price)
        if holding:
            paid[kind] = round((holding * self.stock_price(kind) + quantity * unit_paid) / (holding + quantity), 1)
            self.update_stats(**{kind: holding + quantity})
        else:
            paid[kind] = unit_paid
            if holding is not None:
                self.update_stats(**{kind: quantity})
        self.spent(cost)
        self.count(f"{kind}_bought", quantity)
        self.count(f"{kind}_spent", cost)
        tlog.info("Comprado: %s %s a $%s (cerca de $%s, %s).", fmt(quantity), label, fmt(price), fmt(cost), reason)
        self.notify(f"{icon} <b>Comprado: {fmt(quantity)} {label}</b> a ${fmt(price)} (cerca de ${fmt(cost)}, {esc(reason)}).", category=kind)
        self._stop.wait(1.5)

    # ------------------------------------------------------------------ page helpers (used by fleet.py / maintenance.py)
    def open_popup(self, url: str, title: str, nav_selector: str) -> None:
        """Open one of the game's modal popups, preferably by clicking its nav button."""
        nav_xpath = self.config.get("selectors", nav_selector)
        button = self._find(nav_xpath, timeout=3) if nav_xpath else None
        if button is not None:
            self.pause()
            try:
                button.click()
            except WebDriverException:
                self.js("arguments[0].click();", button)
        else:
            log.debug("Não encontrei o botão '%s'; abrindo %s com o auxiliar popup() da web.", nav_selector, url)
            self.js("popup(arguments[0], arguments[1], false, true);", url, title)

        content = self._sel("popup_content")
        wait = WebDriverWait(self.driver, 20)
        wait.until(EC.visibility_of_element_located((By.XPATH, content)))
        wait.until(lambda d: not d.find_elements(By.XPATH, content + "//img[contains(@src, 'loader')]"))
        self._stop.wait(0.5)

    def close_popup(self, quiet: bool = False) -> None:
        try:
            self.js(
                "if (window.jQuery) { if ($('#popup').length) { $('#popup').modal('hide'); } "
                "if ($('#newRouteInfo').length) { $('#newRouteInfo').hide(); } }"
            )
            self._stop.wait(0.7)
        except WebDriverException:
            if not quiet:
                raise

    def ajax(self, url: str, target: str, timeout: float = 20) -> WebElement:
        """Load a game fragment through the site's own Ajax() helper into #target and return that container.

        The container is emptied first so that the wait below sees the NEW content, never the old one.
        """
        self.js("var e = document.getElementById(arguments[1]); if (e) { e.innerHTML = ''; } Ajax(arguments[0], arguments[1]);",
                url, target)
        xpath = f"//*[@id='{target}']"
        wait = WebDriverWait(self.driver, timeout)
        wait.until(EC.presence_of_element_located((By.XPATH, xpath)))
        wait.until(lambda d: d.execute_script(_LOADED_JS, target))
        self._stop.wait(0.6)
        return self.driver.find_element(By.XPATH, xpath)

    def wait_loaded(self, target: str, timeout: float = 20, stale: Optional[WebElement] = None) -> str:
        """Wait for the game's answer in #target after a click and return its text ('' on timeout).

        *stale* is an element of the old content (usually the clicked button): the wait first lets it
        disappear, so the old content is never mistaken for the answer.
        """
        wait = WebDriverWait(self.driver, timeout)
        try:
            if stale is not None:
                wait.until(EC.staleness_of(stale))
            wait.until(lambda d: d.execute_script(_LOADED_JS, target))
        except TimeoutException:
            return ""
        self._stop.wait(0.5)
        text = self.js("var e = document.getElementById(arguments[0]); return e ? e.textContent : '';", target) or ""
        return " ".join(text.split())

    def wait_text(self, xpath: str, timeout: float = 10) -> str:
        """Wait until the element has some text (a server response) and return it."""
        try:
            WebDriverWait(self.driver, timeout).until(
                lambda d: (d.find_element(By.XPATH, xpath).get_attribute("textContent") or "").strip()
            )
        except TimeoutException:
            return ""
        text = self.driver.find_element(By.XPATH, xpath).get_attribute("textContent") or ""
        return " ".join(text.split())

    def js(self, script: str, *args):
        return self.driver.execute_script(script, *args)

    def click_element(self, element: WebElement) -> None:
        try:
            element.click()
        except WebDriverException:  # hidden or overlapped element: click through JS
            self.js("arguments[0].click();", element)

    def pause(self, low: float = 0.6, high: float = 1.6) -> None:
        # Interruptible human-like pause: returns at once when the bot is being stopped.
        self._stop.wait(random.uniform(low, high))

    # ------------------------------------------------------------------ private helpers
    def _sel(self, name: str) -> str:
        xpath = self.config.get("selectors", name)
        if not xpath:
            raise KeyError(f"Falta o seletor '{name}' em config/defaults.ini")
        return xpath

    def _find(self, xpath: str, timeout: float = 10) -> Optional[WebElement]:
        try:
            return WebDriverWait(self.driver, timeout).until(
                EC.presence_of_element_located((By.XPATH, xpath))
            )
        except TimeoutException:
            return None

    def _text(self, xpath: str, timeout: float = 10) -> Optional[str]:
        element = self._find(xpath, timeout)
        return element.text.strip() if element is not None else None

    def _click(self, xpath: str, timeout: float = 10) -> None:
        element = WebDriverWait(self.driver, timeout).until(
            EC.element_to_be_clickable((By.XPATH, xpath))
        )
        self.pause()
        self.click_element(element)

    def _type(self, xpath: str, text: str, timeout: float = 10) -> None:
        element = WebDriverWait(self.driver, timeout).until(
            EC.visibility_of_element_located((By.XPATH, xpath))
        )
        self.pause()
        element.clear()
        element.send_keys(text)

    def _quit_driver(self) -> None:
        self.update_stats(money_read_at=None)
        driver, self.driver = self.driver, None
        if driver is None:
            return
        try:
            driver.quit()
        except WebDriverException:
            pass
