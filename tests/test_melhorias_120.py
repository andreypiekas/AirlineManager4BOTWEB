"""Comprehensive tests for Sprints 1-3 of docs/PLANO_MELHORIAS_120.md."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

import paths
from assisted_approval_bridge import AssistedApprovalStore, build_readiness_semaphore
from bot import Bot, BotState
from browser_health import evaluate_browser_health
from config import AppConfig
from cost_index_optimizer import recommend_cost_index
from fleet_replacement import evaluate_fleet_replacement
from flight_history_calibration import FlightHistoryCalibrator
from gamemode import EASY, REALISM
from investment_policy import InvestmentPolicy
from logsetup import LogBuffer
from maintenance_ledger import MaintenanceLedger, conservative_cash_summary
from marketing import departure_wave_ready
from post_delivery_routing import PostDeliveryRoutingStore
from route_observation import RouteObservationRequest
from route_optimizer import estimate_route
from staff_advisor import analyze_staff
from ticket_pricing import fare_uplift_summary, mode_fares, optimal_fares
from two_stage_screening import evaluate_virgin_route_eligibility, screen_native_demand
from web import WebDashboard


@pytest.fixture
def isolated_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(paths, "PROFILES_DIR", tmp_path / "profiles")
    profile = paths.Profile("melhorias120")
    profile.root.mkdir(parents=True, exist_ok=True)
    profile.data.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(paths, "current", lambda: profile)
    return profile


# ------------------------------------------------------------------ Sprint 1.1
def test_cooperative_probe_defers_cash_sync_instead_of_returning_busy(monkeypatch):
    """Route observation (30s) must succeed even when cash_sync_seconds=30."""
    bot = Bot.__new__(Bot)
    bot.driver = object()
    bot.state = BotState.RUNNING
    bot._stop = threading.Event()
    bot._wake = threading.Event()
    bot._lifecycle_lock = threading.Lock()
    bot._probe_condition = threading.Condition()
    bot._probe_ready = False
    bot._probe_request = None
    bot._probe_target = None
    bot._current_step = None
    bot._step_started_at = None
    bot._browser_started_at = time.time()
    bot._consecutive_soft_errors = 0
    bot._thread = None
    bot._next_event = None
    bot.next_cycle_at = None
    bot._observation_only = False
    bot._is_logged_in = lambda timeout: True
    bot._require_observation_session = lambda: None
    bot._verify_observation_company = lambda: None
    bot._sync_cash_from_game = lambda: True

    def get_int(_section, key, _default=0):
        return {"cycle_min_minutes": 5, "cycle_max_minutes": 5, "cash_sync_seconds": 30}[key]

    bot.config = type("Cfg", (), {"get_int": staticmethod(get_int)})()
    monkeypatch.setattr("bot.requested_work", lambda _store: None)
    monkeypatch.setattr("bot.observe_routes", lambda _w, _req: {"read_only": True, "routes": []})

    thread = threading.Thread(target=bot._sleep_until_next_cycle, daemon=True)
    bot._thread = thread
    thread.start()
    try:
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if bot.worker_activity()["probe_ready"]:
                break
            time.sleep(0.01)
        assert bot.worker_activity()["probe_ready"] is True
        req = RouteObservationRequest((("3207", "1004", 5838),))
        status, report = bot.request_route_observation(req, timeout=2)
        assert status == "ok"
        assert report == {"read_only": True, "routes": []}
        activity = bot.worker_activity()
        assert activity["browser_health"]["healthy"] is True
    finally:
        bot.stop()
        thread.join(timeout=3)


# ------------------------------------------------------------------ Sprint 1.2
def test_maintenance_ledger_and_conservative_free_cash(isolated_profile):
    ledger = MaintenanceLedger()
    assert ledger.record_scheduled(aircraft_id="101", registration="PP-148", kind="check", cost_usd=14_098_890)
    assert ledger.record_scheduled(aircraft_id="102", registration="PP-177", kind="check", cost_usd=8_766_663)
    assert ledger.record_scheduled(aircraft_id="103", registration="PP-221", kind="check", cost_usd=8_352_815)

    # PP-221 already has a matching debit; PP-148 and PP-177 remain open in worst case.
    summary = conservative_cash_summary(
        gross_cash_usd=821_823_351,
        cash_reserve_usd=100_000,
        pending_maintenance=[
            {"id": "101", "registration": "PP-148"},
            {"id": "102", "registration": "PP-177"},
            {"id": "103", "registration": "PP-221"},
        ],
        recent_debits=[("PP-221 A-Check", 8_352_815)],
        ledger=ledger,
    )
    assert summary["status"] == "conciliado_pior_caso"
    assert summary["commitments_fully_priced"] is True
    assert summary["settled_count"] == 1
    assert summary["priced_open_count"] == 2
    assert summary["worst_case_commitments_usd"] == 14_098_890 + 8_766_663
    assert summary["conservative_free_cash_usd"] == 821_823_351 - 14_098_890 - 8_766_663 - 100_000

    # An unpriced pending item keeps conservative_free_cash_usd None unless fallback ceiling is given.
    partial = conservative_cash_summary(
        gross_cash_usd=821_823_351,
        cash_reserve_usd=100_000,
        pending_maintenance=[{"id": "101", "registration": "PP-148"}, {"id": "999", "registration": "PP-999"}],
        ledger=ledger,
    )
    assert partial["commitments_fully_priced"] is False
    assert partial["unpriced_pending_count"] == 1
    assert partial["conservative_free_cash_usd"] is None


# ------------------------------------------------------------------ Sprint 1.3
def test_two_stage_screening_and_virgin_route_eligibility(isolated_profile):
    db_path = isolated_profile.data / "native_demand.sqlite3"
    now = time.time()
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("""
            CREATE TABLE demand (
                origin_id TEXT NOT NULL, destination_id TEXT NOT NULL,
                y INTEGER NOT NULL, j INTEGER NOT NULL, f INTEGER NOT NULL,
                distance_km REAL, runway_ft INTEGER,
                event_demand_boosted INTEGER, observed_at REAL NOT NULL,
                PRIMARY KEY (origin_id, destination_id)
            )
        """)
        db.executemany(
            "INSERT INTO demand VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("3207", "1004", 1102, 489, 431, 5838.0, 10826, 0, now),  # CCS-CKY
                ("1440", "432", 1341, 514, 112, 10515.0, 10499, 0, now),  # LAX-TUN (will mark occupied)
                ("3207", "999", 500, 100, 50, 350.0, 10000, 0, now),      # Too short (<400 km)
                ("3207", "888", 900, 300, 200, 5500.0, 5000, 0, now),     # Runway too short for A380
            ],
        )

    a380 = {"name": "A380-800", "capacity": 600, "speed": 1020, "fuel": 19.62, "range": 14500, "runway": 9680}
    base = screen_native_demand(
        model=a380,
        mode=EASY,
        fuel_price=650.0,
        co2_price=125.0,
        occupied_id_pairs=[("1440", "432")],
        demand_db_path=db_path,
        optimal_pricing=False,
    )
    opt = screen_native_demand(
        model=a380,
        mode=EASY,
        fuel_price=650.0,
        co2_price=125.0,
        occupied_id_pairs=[("1440", "432")],
        demand_db_path=db_path,
        optimal_pricing=True,
    )
    assert base["status"] == "ok"
    assert len(base["top_k"]) == 1
    assert base["top_k"][0]["origin_id"] == "3207"
    assert base["top_k"][0]["destination_id"] == "1004"
    assert len(base["revalidation_batches"]) == 1
    assert opt["top_k"][0]["profit_per_day"] > base["top_k"][0]["profit_per_day"]

    virgin = evaluate_virgin_route_eligibility(
        {
            "status": "observed",
            "observed_at": now,
            "detail": {
                "observed_aircraft_on_route": 0,
                "event_demand_boosted": False,
                "daily_demand": {"y": 1102, "j": 489, "f": 431},
                "distance_km": 5838,
                "destination_runway_ft": 10826,
            },
        },
        model=a380,
        mode=EASY,
        now=now + 5,
    )
    assert virgin["eligible_for_g3_review"] is True
    assert virgin["effective_remaining_demand"] == {"y": 1102, "j": 489, "f": 431}
    assert virgin["demand_source"] == "virgin_route_daily_equals_today"

    boosted = evaluate_virgin_route_eligibility(
        {
            "status": "observed",
            "observed_at": now,
            "detail": {
                "observed_aircraft_on_route": 0,
                "event_demand_boosted": True,
                "daily_demand": {"y": 1102, "j": 489, "f": 431},
                "distance_km": 5838,
                "destination_runway_ft": 10826,
            },
        },
        model=a380,
        mode=EASY,
        now=now + 5,
    )
    assert boosted["eligible_for_g3_review"] is False
    assert "evento_de_demanda_ativo_ou_incerto" in boosted["reasons"]


# ------------------------------------------------------------------ Sprint 1.4
def test_readiness_semaphore_approval_bridge_and_post_delivery(isolated_profile):
    policy = InvestmentPolicy(enabled=True, mode="approval", max_single_investment=300_000_000,
                              max_daily_spend=300_000_000, max_cycle_spend=300_000_000, max_acquisitions_per_day=1)
    sem = build_readiness_semaphore(
        policy=policy,
        free_cash_summary={"conservative_free_cash_usd": 500_000_000},
        hangar_free=2,
        best_route={"eligible_for_g3_review": True, "reasons": []},
        checkout_quote={"status": "matched", "displayed_cost_usd": 216_964_503},
        journal_unresolved_count=0,
    )
    assert sem["ready_for_g3_pilot"] is True
    assert sem["release_gate"] == "G0"
    assert sem["execution_available"] is False

    store = AssistedApprovalStore()
    plan = {
        "plan_id": "plan-v1-" + "b" * 32,
        "kind": "aircraft",
        "snapshot_id": "sha256:" + "a" * 64,
        "hub_id": "3207",
        "origin_id": "3207",
        "destination_id": "1004",
        "model_id": "2",
        "engine_id": "7",
        "estimated_cost": 216_964_503,
        "checkout_cost": 216_964_503,
        "capital_costs": {
            "aircraft_cost": 216_964_503,
            "engine_delta_cost": 0,
            "hub_cost": 0,
            "route_fee": 0,
            "hangar_cost": 0,
            "other_fees": 0,
            "total_investment": 216_964_503,
        },
        "configuration_yjf": {"y": 151, "j": 97, "f": 85},
    }
    issued = store.issue(plan, profile_id=isolated_profile.label, company_id="12345",
                         delivery_hub_id="24303743", reserve=100_000, now=1000.0)
    # First consume is blocked by Gate G0 (fail-closed)
    first = store.consume_and_validate(issued["token"], policy=policy, profile_id=isolated_profile.label, now=1010.0)
    assert first["accepted"] is False
    assert first["status"] == "bloqueado_pelo_gate"
    # Second consume is blocked by anti-replay
    replay = store.consume_and_validate(issued["token"], policy=policy, profile_id=isolated_profile.label, now=1011.0)
    assert replay["accepted"] is False
    assert replay["status"] == "replay_bloqueado"

    # Post-delivery handoff
    delivery = PostDeliveryRoutingStore()
    delivery.register_plan(
        intent_key="intent-abc",
        hub_id="3207",
        destination_id="1004",
        model_id="2",
        engine_id="7",
        configuration_yjf={"y": 151, "j": 97, "f": 85},
        registration="PP-300",
    )
    found = delivery.lookup_for_aircraft(registration="pp-300")
    assert found is not None and found["destination_id"] == "1004"
    assert delivery.mark_state("intent-abc", "routed") is True
    assert delivery.lookup_for_aircraft(registration="PP-300") is None


# ------------------------------------------------------------------ Sprint 2.1 - 2.5
def test_ticket_pricing_and_route_optimizer_uplift():
    assert optimal_fares((1000, 2000, 3000), EASY, enabled=False) == (1000, 2000, 3000)
    assert optimal_fares((1000, 2000, 3000), EASY, enabled=True) == (1099, 2159, 3179)
    assert optimal_fares((1000, 2000, 3000), REALISM, enabled=True) == (1079, 2119, 3119)
    summary = fare_uplift_summary((1000, 2000, 3000), EASY)
    assert summary["classes"]["y"]["delta_usd"] == 99
    assert mode_fares(EASY, 5000, optimal=True)[0] > mode_fares(EASY, 5000, optimal=False)[0]

    cand = SimpleNamespace(distance=5838, y=1102, j=489, f=431)
    model = {"capacity": 600, "speed": 1020, "fuel": 19.62}
    r_auto = estimate_route(cand, seats=600, model=model, mode=EASY, load_factor=0.85,
                            fuel_price=650, co2_price=125, premium=True, optimal_pricing=False)
    r_opt = estimate_route(cand, seats=600, model=model, mode=EASY, load_factor=0.85,
                           fuel_price=650, co2_price=125, premium=True, optimal_pricing=True)
    assert r_auto and r_opt and r_opt.profit_per_day > r_auto.profit_per_day


def test_fleet_replacement_vs_hangar_expansion():
    # When hangar is full and slot costs $181M, replacing a tiny low-margin plane beats buying a slot.
    res = evaluate_fleet_replacement(
        fleet_entries=[
            {"aircraft_id": "1", "registration": "PP-OLD", "model": "DC-9-10", "route": "GRU-SDU",
             "daily_profit_usd": 120_000, "purchase_price_usd": 1_200_000},
            {"aircraft_id": "2", "registration": "PP-BIG", "model": "A380-800", "route": "LAX-TUN",
             "daily_profit_usd": 4_200_000, "purchase_price_usd": 215_000_000},
        ],
        new_aircraft_cost_usd=216_000_000,
        new_aircraft_daily_profit_usd=5_000_000,
        hangar_slot_cost_usd=181_000_000,
        hangar_free_slots=0,
    )
    assert res["recommendation"] == "substituir_aeronave"
    assert res["replacement_candidates"][0]["registration"] == "PP-OLD"
    assert res["replacement_candidates"][0]["capex_saved_vs_hangar_usd"] > 180_000_000

    # With a free hangar slot, use the free slot instead of retiring aircraft.
    free = evaluate_fleet_replacement(
        fleet_entries=[],
        new_aircraft_cost_usd=216_000_000,
        new_aircraft_daily_profit_usd=5_000_000,
        hangar_slot_cost_usd=181_000_000,
        hangar_free_slots=2,
    )
    assert free["recommendation"] == "usar_vaga_livre"


def test_cost_index_staff_calibration_and_marketing_waves(isolated_profile):
    # Saturated low-demand route should recommend CI < 200 to save fuel.
    ci_sat = recommend_cost_index(
        distance_km=2000,
        cruise_speed_kmh=900,
        fuel_lbs_per_km=18.0,
        layout_yjf=(300, 50, 20),
        daily_demand_yjf=(600, 100, 40),
        fares_yjf=(1000, 2000, 3000),
        fuel_price_per_1000=1200,
        mode=EASY,
    )
    assert ci_sat["status"] == "ok"
    assert ci_sat["recommended_ci"] < 200
    assert ci_sat["daily_fuel_saved_lbs"] > 0

    # Staff advisor
    staff = analyze_staff(
        staff_data={
            "status": "observed",
            "observed_at": time.time(),
            "staff": {
                "pilots": {"count": 200, "daily_rate": 400, "daily_total": 80_000},
                "cabin_crew": {"count": 400, "daily_rate": 200, "daily_total": 80_000},
                "engineers": {"count": 100, "daily_rate": 300, "daily_total": 30_000},
                "technicians": {"count": 100, "daily_rate": 250, "daily_total": 25_000},
            },
        },
        fleet_size=100,
        daily_revenue_usd=10_000_000,
    )
    assert staff["status"] == "ok"
    assert staff["daily_payroll_usd"] == 215_000
    assert staff["payroll_per_aircraft_usd"] == 2150.0

    # Stale staff fallback (>15 min old) preserves dashboard visibility with stale=True
    (isolated_profile.data / "staff_observations.json").write_text(json.dumps({
        "source": "game_staff_salary",
        "observed_at": time.time() - 1800,
        "staff": {
            "pilots": {"count": 100, "daily_rate": 400, "daily_total": 40_000},
            "cabin_crew": {"count": 200, "daily_rate": 200, "daily_total": 40_000},
            "engineers": {"count": 50, "daily_rate": 300, "daily_total": 15_000},
            "technicians": {"count": 50, "daily_rate": 250, "daily_total": 12_500},
        },
    }), encoding="utf-8")
    stale_staff = analyze_staff(fleet_size=100, daily_revenue_usd=10_000_000)
    assert stale_staff["status"] == "ok"
    assert stale_staff["stale"] is True
    assert stale_staff["daily_payroll_usd"] == 107_500
    assert stale_staff["age_minutes"] is not None and stale_staff["age_minutes"] >= 29.0

    # A9 Empirical calibration (+12% CO2 like PP-254)
    cal = FlightHistoryCalibrator()
    for _ in range(3):
        assert cal.record_flight_sample(
            model="A380-800",
            engine_id="7",
            route_key="LAX-TUN",
            predicted_fuel_lbs=227_064,
            observed_fuel_lbs=227_063,
            predicted_co2_quotas=726_866,
            observed_co2_quotas=814_085,
        )
    report = cal.summary()
    assert report["status"] == "calibrado"
    assert abs(report["by_model"]["A380-800"]["co2_factor"] - 1.12) < 0.01
    assert cal.calibrated_co2_coeff("A380-800", base=0.16) > 0.17

    # Marketing wave readiness
    ready, _ = departure_wave_ready(fleet_size=200, inflight=180, pending=5)
    assert ready is True
    not_ready, _ = departure_wave_ready(fleet_size=200, inflight=198, pending=2)
    assert not_ready is False

    # Browser watchdog health
    bad_health = evaluate_browser_health(uptime_seconds=13 * 3600, consecutive_soft_errors=7, rss_mb=1350.0)
    assert bad_health["healthy"] is False
    assert set(bad_health["reasons"]) == {"uptime_excedido", "erros_suaves_consecutivos", "memoria_alta"}


# ------------------------------------------------------------------ Sprint 3.2 Web API & Assets
def test_web_cockpit120_endpoints_and_static_assets(isolated_profile):
    # Populate realistic market, HubRegistry, RouteRegistry and native_demand.sqlite3
    (isolated_profile.data / "market.json").write_text(json.dumps({"models": [
        {"name": "A380-800", "price": 215629503, "capacity": 600, "speed": 1020, "fuel": 19.62, "range": 14500, "runway": 9680},
        {"name": "DC-9-10", "price": 1200000, "capacity": 90, "speed": 850, "fuel": 7.0, "range": 2000, "runway": 5000},
    ]}), encoding="utf-8")
    now = time.time()
    with closing(sqlite3.connect(isolated_profile.data / "native_demand.sqlite3")) as db, db:
        db.execute("""
            CREATE TABLE demand (
                origin_id TEXT NOT NULL, destination_id TEXT NOT NULL,
                y INTEGER NOT NULL, j INTEGER NOT NULL, f INTEGER NOT NULL,
                distance_km REAL, runway_ft INTEGER,
                event_demand_boosted INTEGER, observed_at REAL NOT NULL,
                PRIMARY KEY (origin_id, destination_id)
            )
        """)
        db.execute("INSERT INTO demand VALUES ('3207', '1004', 1102, 489, 431, 5838.0, 10826, 0, ?)", (now,))
    from hub_registry import HubRegistry
    from route_registry import RouteRegistry, endpoint as route_endpoint

    HubRegistry().record_options([{"id": "3207", "code": "CCS", "name": "Caracas"}])
    RouteRegistry().record(
        "77", "PP-OLD", "DC-9-10",
        route_endpoint("3207", code="CCS"), route_endpoint("1005", code="AUA"),
        source="audit", profit_per_day=120000,
    )
    (isolated_profile.data / "fleet_commitment_observations.json").write_text(json.dumps({
        "source": "game_hangar_and_fleet_status",
        "observed_at": int(now),
        "passenger_hangar": {"capacity": 231, "occupied": 231, "free": 0},
        "pending_fleet": {"total": 3, "maintenance": 3, "delivery": 0, "unclassified": 0},
    }), encoding="utf-8")
    cfg = AppConfig()
    cfg.set("web", "host", "127.0.0.1")
    cfg.set("web", "port", "0")
    bot = Bot(cfg)
    bot.update_stats(money=500_000_000, fleet_size=227)
    dash = WebDashboard(bot, cfg, LogBuffer())
    dash.start()
    try:
        port = dash.server.server_port
        base = f"http://127.0.0.1:{port}"

        def get_json(path: str):
            req = urllib.request.Request(base + path, headers={"Host": f"127.0.0.1:{port}"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))

        status, readiness = get_json("/api/investment/readiness")
        assert status == 200
        assert readiness["semaphore"]["release_gate"] == "G0"
        assert readiness["hangar"]["capacity"] == 231
        assert readiness["semaphore"]["checks"]["hangar_slot"]["status"] == "blocked"
        assert readiness["semaphore"]["checks"]["free_cash"]["status"] == "ok"
        assert "worker_activity" in readiness

        status, screening = get_json("/api/investment/screening?top_k=5&optimal_pricing=1")
        assert status == 200 and screening["status"] == "ok" and len(screening["top_k"]) == 1

        status, calibration = get_json("/api/investment/calibration")
        assert status == 200 and "calibration" in calibration and "staff" in calibration and "fleet_24h" in calibration

        status, replacement = get_json("/api/fleet/replacement-analysis")
        assert status == 200 and replacement["recommendation"] == "substituir_aeronave"

        status, ci = get_json("/api/fleet/cost-index")
        assert status == 200 and ci["status"] == "ok" and len(ci["recommendations"]) == 1

        # Static modular assets served cleanly
        for asset in ("/assets/cockpit120.css", "/assets/cockpit120.js"):
            with urllib.request.urlopen(base + asset, timeout=5) as resp:
                assert resp.status == 200
                assert len(resp.read()) > 100

        # Path traversal / unknown asset rejected with 404
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(base + "/assets/../config/secrets.ini", timeout=5)
        assert exc.value.code == 404

        # POST /api/investment/approve enforces X-AM4 and fails closed on unknown token
        post_req = urllib.request.Request(
            base + "/api/investment/approve",
            data=json.dumps({"token": "nonexistent"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(post_req, timeout=5)
        assert exc.value.code == 409
    finally:
        dash.stop()


def test_aircraft_purchase_telegram_notification(isolated_profile):
    from assisted_aircraft_order import _notify_aircraft_purchase

    (isolated_profile.data / "market.json").write_text(json.dumps({
        "models": [{"id": "2", "name": "A380-800"}]
    }), encoding="utf-8")
    sent: list[tuple[str, str | None]] = []

    class FakeBot:
        def notify(self, text: str, silent: bool = False, *, category: str | None = None) -> bool:
            sent.append((text, category))
            return True

    plan = {
        "model_id": "2",
        "hub_id": "2499",
        "origin_id": "2499",
        "destination_id": "3939",
        "configuration_yjf": {"y": 159, "j": 102, "f": 79},
        "checkout_cost": 216_929_503,
    }
    assert _notify_aircraft_purchase(
        FakeBot(), plan=plan, registration="PP-282", isolated_debit=True, state="UNKNOWN",
    ) is True
    assert len(sent) == 1
    msg, cat = sent[0]
    assert cat == "aircraft"
    assert "A380-800" in msg and "PP-282" in msg and "DXB" in msg and "KMG" in msg
    assert "159Y / 102J / 79F" in msg and "216.929.503" in msg
    assert "Débito confirmado" in msg

    assert _notify_aircraft_purchase(
        FakeBot(), plan=plan, registration="PP-282", aircraft_id="999",
        isolated_debit=True, state="CONFIRMED", delivery_confirmed=True,
    ) is True
    assert "Aeronave entregue e confirmada no hub" in sent[1][0]
    assert sent[1][1] == "aircraft"

    # Bots without notify() must safely return False
    assert _notify_aircraft_purchase(object(), plan=plan) is False


def test_stopover_select_next_subject_matches_reserve_and_respects_budget(tmp_path):
    from types import SimpleNamespace
    import stopover_research as research

    now = 1_800_000_000.0
    reg_fast = research.StopoverResearchRegistry(tmp_path / "fast.json")
    reg_ref = research.StopoverResearchRegistry(tmp_path / "ref.json")
    samples = [
        {"source": "game_route_search", "origin_id": "2891", "destination_id": "1440",
         "distance_km": 17000, "observed_at": now, "destination_runway_ft": 12000},
        {"source": "game_route_search", "origin_id": "2499", "destination_id": "3939",
         "distance_km": 4760, "observed_at": now, "destination_runway_ft": 14000},
    ]
    options = [
        ({"id": "11"}, {"engine_id": "9", "engine_available": True,
                        "engine_detail": {"model_identity_verified": True, "observed_at": now,
                                          "metrics": {"range_km": 14500, "required_runway_ft": 5500}}}),
        ({"id": "11"}, {"engine_id": "10", "engine_available": True,
                        "engine_detail": {"model_identity_verified": True, "observed_at": now,
                                          "metrics": {"range_km": 3500, "required_runway_ft": 5500}}}),
    ]
    # Run 4 consecutive rotations and verify fast hub-first selector matches full scan bit-for-bit
    for step in range(4):
        t = now + step
        fast_candidates = research.select_next_subject(reg_fast, samples, options, t)
        ref_candidates = [
            (subj, s) for s in samples for m, v in options
            if (subj := research.subject_for(s, m, v, t)) is not None
        ]
        res_fast = reg_fast.reserve(fast_candidates, t)
        res_ref = reg_ref.reserve(ref_candidates, t)
        assert res_fast == res_ref

    # Budget cap immediately stops slow stopover reads without hanging
    bot = SimpleNamespace(js=lambda *args: {"direct": 17000, "candidates": [{"id": "2601", "first": 14000, "second": 3500}]})
    reg_budget = research.StopoverResearchRegistry(tmp_path / "budget.json")
    subj = research.subject_for(samples[0], options[0][0], options[0][1], now)
    assert research.collect_stopover(bot, reg_budget, [(subj, samples[0])], budget_seconds=1e-9) == 0


def test_bot_cycle_prioritizes_departures_and_throttles_heavy_research():
    executed: list[str] = []

    class FakeCfg:
        def get_bool(self, section, key, default=False):
            return key in {
                "auto_depart", "autobuy_fuel", "collect_market_observations",
                "collect_engine_catalog", "planning_enabled",
            }

        def get(self, *args, **kwargs):
            return ""

        def get_int(self, section, key, default=0):
            return default

    class FakeBot:
        dry_run = True
        _observation_only = False
        _language_checked = True
        _last_research_at = 0.0
        _RESEARCH_INTERVAL_SECONDS = 600.0
        config = FakeCfg()

        def _ensure_session(self):
            pass

        def _guard(self, func, what):
            executed.append(what)

        def __getattr__(self, _):
            return lambda *args, **kwargs: None

    fake = FakeBot()
    Bot._cycle(fake)
    assert executed.index("decolar aeronaves") < executed.index("coletar demanda dos hubs")
    assert executed.index("verificar o mercado de combustível / CO₂") < executed.index("coletar demanda dos hubs")
    assert "pesquisar escalas e pistas por trecho" in executed

    # Immediate second cycle must skip heavy Selenium research collectors while still departing
    executed.clear()
    Bot._cycle(fake)
    assert "decolar aeronaves" in executed
    assert "coletar demanda dos hubs" not in executed
    assert "pesquisar escalas e pistas por trecho" not in executed


def test_web_investment_orders_and_assisted_order_prepare(isolated_profile):
    (isolated_profile.data / "market.json").write_text(json.dumps({"models": [
        {"id": "2", "name": "A380-800", "price": 215629503, "capacity": 600, "speed": 1020, "fuel": 19.62, "range": 14500, "runway": 9680},
    ]}), encoding="utf-8")
    (isolated_profile.data / "game_snapshot.json").write_text(json.dumps({
        "company_id": "123456",
    }), encoding="utf-8")
    isolated_profile.secrets.write_text("[web]\ntoken = tok12345\n", encoding="utf-8")
    cfg = AppConfig()
    cfg.set("web", "host", "127.0.0.1")
    cfg.set("web", "port", "0")
    bot = Bot(cfg)
    dash = WebDashboard(bot, cfg, LogBuffer())
    dash.start()
    try:
        port = dash.server.server_port
        base = f"http://127.0.0.1:{port}"
        headers = {"X-Token": "tok12345", "X-AM4": "1", "Content-Type": "application/json"}

        req = urllib.request.Request(base + "/api/investment/orders", headers=headers)
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            orders = json.loads(resp.read().decode("utf-8"))
        assert orders["company_id"] == "123456"
        assert orders["catalog_models"][0]["id"] == "2"
        assert orders["usage_24h"] == {
            "acquired_count": 0,
            "spent_usd": 0,
            "awaiting_delivery_count": 0,
        }

        prep_req = urllib.request.Request(
            base + "/api/admin/assisted-order-prepare",
            data=json.dumps({
                "model_id": "2",
                "engine_id": "7",
                "hub_id": "2499",
                "destination_id": "3939",
                "delivery_hub_id": "24154254",
                "configuration_yjf": {"y": 159, "j": 102, "f": 79},
                "checkout_cost": 216929503,
            }).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(prep_req, timeout=5) as resp:
            assert resp.status == 200
            prep = json.loads(resp.read().decode("utf-8"))
        assert prep["ok"] is True
        order_payload = prep["order_payload"]
        assert len(order_payload["approval_key"]) == 64
        assert order_payload["delivery_hub_id"] == "24154254"
        assert order_payload["plan"]["checkout_cost"] == 216929503
    finally:
        dash.stop()


def test_account_credentials_and_telegram_chat_discovery(isolated_profile, monkeypatch):
    import notify

    isolated_profile.secrets.write_text("[web]\ntoken = tok99999\n", encoding="utf-8")
    cfg = AppConfig()
    cfg.set("web", "host", "127.0.0.1")
    cfg.set("web", "port", "0")
    bot = Bot(cfg)
    dash = WebDashboard(bot, cfg, LogBuffer())
    dash.start()
    try:
        port = dash.server.server_port
        base = f"http://127.0.0.1:{port}"
        headers = {"X-Token": "tok99999", "X-AM4": "1", "Content-Type": "application/json"}

        # 1. Save login + Telegram credentials securely
        raw_token = "123456789:ABCDEFghijklmnopqrstuvwxyz12345"
        save_req = urllib.request.Request(
            base + "/api/account/credentials",
            data=json.dumps({
                "login": {"username": "pilot@example.com", "password": "SuperSecretPassword!"},
                "telegram": {"bot_token": raw_token, "chat_id": "987654321"},
            }).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(save_req, timeout=5) as resp:
            assert resp.status == 200
            saved = json.loads(resp.read().decode("utf-8"))
        assert saved["ok"] is True

        # 2. GET status must NEVER expose raw password or raw bot token!
        st_req = urllib.request.Request(base + "/api/account/secrets-status", headers=headers)
        with urllib.request.urlopen(st_req, timeout=5) as resp:
            raw_body = resp.read().decode("utf-8")
            assert resp.status == 200
        assert "SuperSecretPassword!" not in raw_body
        assert raw_token not in raw_body
        st = json.loads(raw_body)
        assert st["login"]["has_username"] is True and st["login"]["has_password"] is True
        assert st["login"]["username_masked"] == "pi***@example.com"
        assert st["telegram"]["enabled"] is True and st["telegram"]["chat_id"] == "987654321"
        assert bot.telegram.token == raw_token and bot.telegram.chat_id == "987654321"

        # 3. Updating only username preserves existing password
        upd_req = urllib.request.Request(
            base + "/api/account/credentials",
            data=json.dumps({"login": {"username": "captain@example.com", "password": ""}}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(upd_req, timeout=5) as resp:
            assert resp.status == 200
        assert cfg.credentials == ("captain@example.com", "SuperSecretPassword!")

        # 4. Detect Telegram chat ID via mocked discover_chats (no real network call)
        monkeypatch.setattr(
            notify, "discover_chats",
            lambda tok: (True, {
                "bot_username": "am4_test_bot",
                "bot_name": "AM4 Test",
                "chats": [{"chat_id": "555111222", "label": "Andrey", "type": "private", "username": "andrey", "last_text": "/start"}],
                "message": "1 conversa(s) encontrada(s) no bot @am4_test_bot.",
            }),
        )
        det_req = urllib.request.Request(
            base + "/api/account/telegram-detect-chat",
            data=json.dumps({"bot_token": ""}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(det_req, timeout=5) as resp:
            assert resp.status == 200
            det = json.loads(resp.read().decode("utf-8"))
        assert det["ok"] is True and det["chats"][0]["chat_id"] == "555111222"

        # 5. Missing X-AM4 header must be rejected with 403
        bad_req = urllib.request.Request(
            base + "/api/account/credentials",
            data=json.dumps({"login": {"clear": True}}).encode("utf-8"),
            headers={"X-Token": "tok99999", "Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(bad_req, timeout=5)
        assert exc.value.code == 403
    finally:
        dash.stop()


def test_headless_without_credentials_or_session_waits_cleanly_in_idle(isolated_profile, monkeypatch):
    import bot as bot_module
    from bot import Bot, BotState
    from supervisor import AutoRestart

    cfg = AppConfig()
    cfg.set("options", "headless", "on")
    cfg.set("options", "keep_session", "on")
    cfg.set("settings", "login_timeout", "300")

    # 1. Brand-new profile (no credentials, no saved chrome_session): never spawns Chromium, stays IDLE.
    created = []
    monkeypatch.setattr(bot_module, "create_driver", lambda **kw: created.append(kw))
    worker = Bot(cfg)
    worker._run()
    assert created == []
    assert worker.state is BotState.IDLE
    assert worker._awaiting_credentials is True
    assert AutoRestart().tick(False, worker.state, True) is False

    # 2. Existing chrome_session dir with expired session + headless + no credentials: returns fast to IDLE.
    session_dir = bot_module.chrome_session_path()
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "Cookies").write_text("stale", encoding="utf-8")

    class _DummyDriver:
        def quit(self):
            return None

    monkeypatch.setattr(bot_module, "create_driver", lambda **kw: _DummyDriver())
    worker2 = Bot(cfg)
    monkeypatch.setattr(worker2, "_is_logged_in", lambda timeout=5: False)
    started = time.monotonic()
    worker2._run()
    elapsed = time.monotonic() - started
    assert elapsed < 5.0
    assert worker2.state is BotState.IDLE
    assert worker2._awaiting_credentials is True

    # 3. Existing chrome_session dir with valid restored session: logs in normally without credentials.
    worker3 = Bot(cfg)
    monkeypatch.setattr(worker3, "_is_logged_in", lambda timeout=5: True)
    assert worker3._login() is True
    assert worker3._awaiting_credentials is False
