"""Tests for the Gate G4 autonomous aircraft purchase coordinator."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import autonomous_aircraft_order as g4
import paths
from assisted_aircraft_order import AssistedAircraftOrder, aircraft_approval_key
from config import AppConfig
from gamemode import EASY
from investment_journal import InvestmentJournal
from investment_policy import InvestmentPolicy
from maintenance_ledger import MaintenanceLedger


@pytest.fixture
def isolated_g4(tmp_path, monkeypatch):
    real_defaults = Path(__file__).resolve().parents[1] / "config" / "defaults.ini"
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "defaults.ini").write_text(real_defaults.read_text(encoding="utf-8"), encoding="utf-8")
    profile = paths.activate("g4test")
    profile.data.mkdir(parents=True, exist_ok=True)
    profile.root.mkdir(parents=True, exist_ok=True)
    try:
        yield profile
    finally:
        paths.activate("")


def _seed_g4_data(profile):
    from engine_catalog import EngineCatalogRegistry
    from engine_selection import EngineCatalog, EngineVariant
    from hub_registry import HubRegistry

    now = time.time()
    # market.json with A380-800 (#2)
    (profile.data / "market.json").write_text(json.dumps({
        "models": [{
            "id": "2", "name": "A380-800", "price": 215_629_503,
            "capacity": 600, "range": 14500, "runway": 9680,
            "speed": 945, "fuel": 21.5,
        }]
    }), encoding="utf-8")
    # Real EngineCatalogRegistry schema
    EngineCatalogRegistry().record(
        "2",
        "A380-800",
        EngineCatalog(
            selector_type="select",
            selector_id="engSelection",
            selector_name="engSelection",
            dom_id="engSelection",
            selected_engine_id="6",
            variants=(
                EngineVariant(engine_id="6", label="GP7270", available=True, selected=True, speed=940, fuel=22.0),
                EngineVariant(engine_id="7", label="RR Trent 972", available=True, selected=False, speed=950, fuel=21.2),
            ),
        ),
        observed_model_id="2",
        observed_at=now,
    )
    # Real HubRegistry schema
    HubRegistry().record_options([{"id": "2499", "label": "Dubai (DXB)"}])
    # native_demand.sqlite3 with DXB (2499) -> KMG (3939)
    with sqlite3.connect(profile.data / "native_demand.sqlite3") as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS demand (
                origin_id TEXT NOT NULL, destination_id TEXT NOT NULL,
                y INTEGER NOT NULL, j INTEGER NOT NULL, f INTEGER NOT NULL,
                distance_km REAL, runway_ft INTEGER,
                event_demand_boosted INTEGER, observed_at REAL NOT NULL,
                PRIMARY KEY (origin_id, destination_id)
            )
        """)
        db.execute(
            "INSERT OR REPLACE INTO demand VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2499", "3939", 926, 596, 463, 4760.0, 14764, 0, now),
        )


def _make_bot(cfg: AppConfig, *, cash: int = 280_000_000, hangar_free: int = 2, dry_run: bool = False):
    notifications: list[tuple[str, str | None]] = []

    class _FakeBot:
        _observation_only = False
        stopping = False
        mode = EASY

        def __init__(self):
            self.config = cfg
            self.dry_run = dry_run
            self._observation_company_id = "999888"

        def stats(self):
            return SimpleNamespace(hangar_free=hangar_free)

        def read_money(self):
            return cash

        def fuel_cost_basis(self):
            return 800

        def co2_cost_basis(self):
            return 180

        def load_factor(self):
            return 0.85

        def notify(self, text, silent=False, *, category=None):
            notifications.append((text, category))
            return True

    return _FakeBot(), notifications


def _enable_g4(cfg: AppConfig):
    cfg.set("investment", "planning_enabled", "on")
    cfg.set("investment", "mode", "autonomous")
    cfg.set("investment", "auto_buy_aircraft", "on")
    cfg.set("investment", "max_single_investment", "230000000")
    cfg.set("investment", "max_daily_spend", "230000000")
    cfg.set("investment", "max_cycle_spend", "230000000")
    cfg.set("investment", "max_acquisitions_per_day", "1")
    cfg.set("options", "autobuy_aircraft", "off")
    cfg.set("settings", "goal_model", "A380-800")
    cfg.set("settings", "engine_preference", "name:Trent 972")
    cfg.set("settings", "cash_reserve", "100000")


def test_g4_disabled_by_default_and_blocks_legacy_conflict(isolated_g4):
    cfg = AppConfig()
    assert g4.is_autonomous_g4_enabled(cfg) is False
    bot, _ = _make_bot(cfg)
    res = g4.evaluate_and_execute_autonomous_aircraft(bot)
    assert res["state"] == "idle"
    assert res["reason"] == "compra_autonoma_desligada"

    _enable_g4(cfg)
    cfg.set("options", "autobuy_aircraft", "on")
    assert g4.is_autonomous_g4_enabled(cfg) is False
    res2 = g4.evaluate_and_execute_autonomous_aircraft(bot)
    assert res2["state"] == "blocked"
    assert res2["reason"] == "compra_legada_ativa_conflito"


def test_g4_blocks_on_unresolved_order_hangar_full_and_low_cash(isolated_g4):
    _seed_g4_data(isolated_g4)
    cfg = AppConfig()
    _enable_g4(cfg)
    assert g4.is_autonomous_g4_enabled(cfg) is True

    # 1. Hangar full -> blocked
    bot_full, _ = _make_bot(cfg, cash=300_000_000, hangar_free=0)
    r_hangar = g4.evaluate_and_execute_autonomous_aircraft(bot_full, min_interval_seconds=0)
    assert r_hangar["state"] == "blocked" and r_hangar["reason"] == "hangar_sem_vaga_confirmada"

    # 2. Cash minus maintenance commitments below aircraft price -> blocked
    assert MaintenanceLedger().record_scheduled(
        aircraft_id="50", registration="PP-050", kind="check", cost_usd=30_000_000,
    ) is not None
    bot_low, _ = _make_bot(cfg, cash=240_000_000, hangar_free=2)
    r_cash = g4.evaluate_and_execute_autonomous_aircraft(bot_low, min_interval_seconds=0)
    assert r_cash["state"] == "blocked" and r_cash["reason"] == "caixa_livre_insuficiente"

    # 3. Prior unresolved order in InvestmentJournal -> strictly blocked
    journal = InvestmentJournal(profile_id=isolated_g4.label)
    rec, _ = journal.register({
        "kind": "aircraft", "profile_id": isolated_g4.label,
        "plan_id": "prior_order_1", "snapshot_id": "sha256:" + ("a" * 64),
        "model_id": "2", "engine_id": "7", "hub_id": "2499", "origin_id": "2499",
        "destination_id": "3939", "configuration_yjf": {"y": 159, "j": 102, "f": 79},
        "checkout_cost": 216_929_503, "estimated_cost": 216_929_503,
        "capital_costs": {
            "aircraft_cost": 216_929_503, "engine_delta_cost": 0, "hub_cost": 0,
            "route_fee": 0, "hangar_cost": 0, "other_fees": 0, "total_investment": 216_929_503,
        },
    })
    journal.transition(rec["intent_key"], "PROPOSED", "APPROVED")
    bot_rich, _ = _make_bot(cfg, cash=500_000_000, hangar_free=2)
    r_pending = g4.evaluate_and_execute_autonomous_aircraft(bot_rich, min_interval_seconds=0)
    assert r_pending["state"] == "blocked" and r_pending["reason"] == "intencao_anterior_pendente"


def test_g4_resolve_helpers_and_event_rejection(isolated_g4, monkeypatch):
    _seed_g4_data(isolated_g4)
    cfg = AppConfig()
    _enable_g4(cfg)

    eid, label = g4.resolve_target_engine(cfg, "2")
    assert eid == "7" and "Trent 972" in label
    assert g4.match_delivery_hub_id("2499", [{"id": "24154254", "label": "Dubai (DXB)"}]) == "24154254"
    # Real AM4 #hubSelection options contain only city/country text (no IATA code) -> resolved via HubRegistry!
    assert g4.match_delivery_hub_id("2499", [
        {"id": "100", "text": "London", "disabled": False},
        {"id": "24154254", "text": "Dubai", "disabled": False},
    ], hub_name="Dubai, United Arab Emirates") == "24154254"
    assert g4.match_delivery_hub_id("2499", [
        {"id": "24154254", "text": "Dubai, United Arab Emirates", "disabled": False},
    ], hub_name="Dubai, United Arab Emirates") == "24154254"
    assert g4.match_delivery_hub_id("2499", [{"id": "1", "label": "London (LHR)"}]) is None

    # Live observation has event_demand_boosted=True (real validated_detail schema) -> MUST be rejected!
    monkeypatch.setattr(g4, "observe_routes", lambda bot, req, budget_seconds=45: {
        "routes": [{
            "origin_id": "2499", "destination_id": "3939", "status": "observed",
            "detail": {
                "observed_aircraft_on_route": 0,
                "event_demand_boosted": True,
                "observed_daily_demand": {"y": 926, "j": 596, "f": 463},
                "origin_runway_ft": 13124, "destination_runway_ft": 14764,
            },
        }]
    })
    bot, _ = _make_bot(cfg, cash=300_000_000, hangar_free=2)
    res = g4.evaluate_and_execute_autonomous_aircraft(bot, min_interval_seconds=0)
    assert res["state"] == "blocked"
    assert res["reason"] == "nenhuma_rota_passou_revalidacao_ao_vivo"


def test_g4_dry_run_and_full_autonomous_execution(isolated_g4, monkeypatch):
    _seed_g4_data(isolated_g4)
    cfg = AppConfig()
    _enable_g4(cfg)

    # Real validated_detail schema: no event_demand_boosted key when clean, observed_daily_demand & *_runway_ft.
    monkeypatch.setattr(g4, "observe_routes", lambda bot, req, budget_seconds=45: {
        "routes": [{
            "origin_id": "2499", "destination_id": "3939", "status": "observed",
            "detail": {
                "observed_aircraft_on_route": 0,
                "observed_daily_demand": {"y": 926, "j": 596, "f": 463},
                "origin_runway_ft": 13124, "destination_runway_ft": 14764,
            },
        }]
    })
    monkeypatch.setattr(g4, "read_order_hub_options", lambda bot, model_id="2": {
        "company_id": "999888",
        "options": [{"id": "24154254", "label": "Dubai (DXB)"}],
    })
    def _fake_probe(bot, req):
        if req.expected_checkout_cost != 216_929_503:
            return {
                "status": "mismatch",
                "displayed_cost_usd": 216_929_503,
                "expected_checkout_cost": req.expected_checkout_cost,
            }
        return {
            "status": "matched",
            "company_id": "999888",
            "order_control_available": True,
            "displayed_cost_usd": 216_929_503,
        }

    monkeypatch.setattr(g4, "probe_aircraft_order", _fake_probe)

    # 1. Dry-run: never submits, persists dry_run status and sends simulation alert
    executed_calls = []
    monkeypatch.setattr(
        g4, "execute_assisted_g3_on_worker",
        lambda bot, req, allow_autonomous=False: executed_calls.append((req, allow_autonomous)) or {
            "state": "CONFIRMED", "intent_key": "abc123", "isolated_checkout_debit": True,
            "post_delivery_registered": True, "telegram_notified": True,
        },
    )
    bot_dry, dry_notes = _make_bot(cfg, cash=280_000_000, hangar_free=2, dry_run=True)
    res_dry = g4.evaluate_and_execute_autonomous_aircraft(bot_dry, min_interval_seconds=0)
    assert res_dry["state"] == "dry_run"
    assert res_dry["checkout_cost"] == 216_929_503
    assert executed_calls == []
    assert any(cat == "simulation" for _, cat in dry_notes)

    # 2. Checkout exceeds max_single_investment -> blocked before execution
    cfg.set("investment", "max_single_investment", "200000000")
    bot_real, _ = _make_bot(cfg, cash=280_000_000, hangar_free=2, dry_run=False)
    res_cap = g4.evaluate_and_execute_autonomous_aircraft(bot_real, min_interval_seconds=0)
    assert res_cap["state"] == "blocked" and res_cap["reason"] == "preco_base_acima_do_teto"
    assert executed_calls == []

    # 3. Real G4 autonomous execution within limits -> delegates with allow_autonomous=True
    cfg.set("investment", "max_single_investment", "230000000")
    res_real = g4.evaluate_and_execute_autonomous_aircraft(bot_real, min_interval_seconds=0)
    assert res_real["state"] == "confirmed"
    assert len(executed_calls) == 1
    req, allow_auto = executed_calls[0]
    assert allow_auto is True
    assert req.company_id == "999888"
    assert req.delivery_hub_id == "24154254"
    assert req.plan["model_id"] == "2"
    assert req.plan["engine_id"] == "7"
    assert req.plan["hub_id"] == "2499"
    assert req.plan["destination_id"] == "3939"
    assert req.plan["checkout_cost"] == 216_929_503
    assert req.approval_key == aircraft_approval_key(
        req.plan, profile_id=isolated_g4.label, company_id="999888",
        delivery_hub_id="24154254", reserve=100000,
    )

    # 4. AssistedAircraftOrder.run without allow_autonomous=True STILL rejects autonomous mode!
    journal = InvestmentJournal(profile_id=isolated_g4.label)
    policy = InvestmentPolicy.from_config(cfg)
    g3_only = AssistedAircraftOrder(journal, policy, bot_real, read_readiness=lambda _: None)
    blocked = g3_only.run(
        req.plan, company_id="999888", delivery_hub_id="24154254",
        approval_key=req.approval_key, reserve=100000,
    )
    assert blocked["state"] == "BLOCKED" and blocked["reasons"] == ["modo_assistido_indisponivel"]


def test_late_reconcile_confirms_active_fleet_aircraft_past_window(isolated_g4, monkeypatch):
    """Exact PP-282 scenario: debit verified within 120s, aircraft delivered & already flying 9h later."""
    import assisted_aircraft_order as aao
    from post_delivery_routing import PostDeliveryRoutingStore
    from route_registry import RouteRegistry

    _seed_g4_data(isolated_g4)
    cfg = AppConfig()
    _enable_g4(cfg)

    t0 = time.time()
    monkeypatch.setattr(time, "time", lambda: t0)
    journal = InvestmentJournal(profile_id=isolated_g4.label)
    plan = {
        "kind": "aircraft", "profile_id": isolated_g4.label,
        "plan_id": "pp282_order", "snapshot_id": "sha256:" + ("c" * 64),
        "model_id": "2", "engine_id": "7", "hub_id": "2499", "origin_id": "2499",
        "destination_id": "3939", "configuration_yjf": {"y": 159, "j": 102, "f": 79},
        "checkout_cost": 216_929_503, "estimated_cost": 216_929_503,
        "capital_costs": {
            "aircraft_cost": 216_929_503, "engine_delta_cost": 0, "hub_cost": 0,
            "route_fee": 0, "hangar_cost": 0, "other_fees": 0, "total_investment": 216_929_503,
        },
    }
    rec, _ = journal.register(plan)
    key = rec["intent_key"]
    owner = "owner_pp282_test"
    assert journal.acquire_executor(owner)
    assert journal.approve_in_cycle(key, owner, 230_000_000) is None
    assert journal.transition(key, "APPROVED", "PRECHECKED")
    h0, h1, h2 = "0" * 64, "1" * 64, "2" * 64
    assert journal.claim_submission(key, owner, baseline={
        "company_id": "999888", "delivery_hub_id": "24154254",
        "fleet_ids": ["100", "101"], "observed_at": t0,
        "registration": "PP-282", "cash": 270_421_568,
        "ledger_rows": [h1, h0], "ledger_observed_at": t0,
    })
    monkeypatch.setattr(time, "time", lambda: t0 + 5.0)
    assert journal.observe_checkout_debit(key, {
        "observed_at": t0 + 5.0, "cash": 53_492_065,
        "ledger_rows": [h2, h1, h0],
        "first_is_checkout": True,
    }, company_id="999888") is True
    assert journal.transition(key, "SUBMITTED", "UNKNOWN")
    assert journal.release_executor(owner)

    PostDeliveryRoutingStore().register_plan(
        intent_key=key, hub_id="2499", destination_id="3939",
        model_id="2", engine_id="7", configuration_yjf={"y": 159, "j": 102, "f": 79},
        registration="PP-282",
    )
    assert len(PostDeliveryRoutingStore().awaiting()) == 1

    # Jump 9 hours ahead: PP-282 arrived, left Parked, and is actively flying DXB -> SCL.
    t_late = t0 + 9 * 3600
    monkeypatch.setattr(time, "time", lambda: t_late)

    RouteRegistry().record(
        aircraft_id="26260245", registration="PP-282", model="A380-800",
        origin={"id": "2499", "code": "DXB", "name": "Dubai"},
        destination={"id": "4000", "code": "SCL", "name": "Santiago"},
        source="game",
    )

    bot, notes = _make_bot(cfg, cash=302_000_000, hangar_free=1)
    bot.open_popup = lambda *a, **kw: None
    bot.close_popup = lambda *a, **kw: None
    bot._require_observation_session = lambda: None
    bot._verify_observation_company = lambda: None

    monkeypatch.setattr(aao, "read_parked_ids", lambda _: frozenset())
    monkeypatch.setattr(aao, "read_pilot_pending", lambda _, baseline=False: {
        "profile_id": isolated_g4.label, "company_id": "999888",
        "observed_at": t_late - 1.0, "observed_until": t_late,
        "pending": {"rows": []},
        "fleet_ids": ["100", "101", "26260245", "26260999"],
        "registrations_by_id": {
            "100": "PP-100", "101": "PP-101", "26260245": "PP-282", "26260999": "PP-283",
        },
    })

    aao.reconcile_submitted_aircraft(bot)

    updated = journal.get(key)
    assert updated["observed_aircraft_id"] == "26260245"
    assert updated["state"] == "CONFIRMED"
    receipt = journal.history(key)[-1]["evidence"]
    assert receipt["source"] == "game_active_fleet_and_debit"
    assert receipt["aircraft_id"] == "26260245"
    assert receipt["registration"] == "PP-282"
    assert journal.active_cycle() is None
    assert PostDeliveryRoutingStore().awaiting() == []
    assert any(cat == "aircraft" and "PP-282" in text for text, cat in notes)


def test_g4_allows_concurrent_purchase_when_prior_order_debit_verified_and_excludes_route(isolated_g4, monkeypatch):
    """Gate G4 keeps buying when a prior order is in delivery with verified debit, while never duplicating its route."""
    _seed_g4_data(isolated_g4)
    now = time.time()
    # Add a second virgin destination from Dubai (DXB 2499 -> 3940) alongside 2499 -> 3939.
    with sqlite3.connect(isolated_g4.data / "native_demand.sqlite3") as db:
        db.execute(
            "INSERT OR REPLACE INTO demand VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2499", "3940", 850, 520, 390, 5200.0, 13000, 0, now),
        )

    cfg = AppConfig()
    _enable_g4(cfg)
    cfg.set("investment", "max_daily_spend", "690000000")
    cfg.set("investment", "max_acquisitions_per_day", "3")

    # Seed Order #1 (2499 -> 3939) as UNKNOWN in delivery WITH verified checkout debit.
    journal = InvestmentJournal(profile_id=isolated_g4.label)
    plan1 = {
        "kind": "aircraft", "profile_id": isolated_g4.label,
        "plan_id": "in_delivery_1", "snapshot_id": "sha256:" + ("d" * 64),
        "model_id": "2", "engine_id": "7", "hub_id": "2499", "origin_id": "2499",
        "destination_id": "3939", "configuration_yjf": {"y": 159, "j": 102, "f": 79},
        "checkout_cost": 216_929_503, "estimated_cost": 216_929_503,
        "capital_costs": {
            "aircraft_cost": 216_929_503, "engine_delta_cost": 0, "hub_cost": 0,
            "route_fee": 0, "hangar_cost": 0, "other_fees": 0, "total_investment": 216_929_503,
        },
    }
    rec1, _ = journal.register(plan1)
    key1 = rec1["intent_key"]
    owner1 = "owner_order_1"
    assert journal.acquire_executor(owner1)
    assert journal.approve_in_cycle(key1, owner1, 230_000_000) is None
    assert journal.transition(key1, "APPROVED", "PRECHECKED")
    h0, h1, h2 = "9" * 64, "a" * 64, "b" * 64
    assert journal.claim_submission(key1, owner1, baseline={
        "company_id": "999888", "delivery_hub_id": "24154254",
        "fleet_ids": ["100"], "observed_at": now,
        "registration": "PP-282", "cash": 500_000_000,
        "ledger_rows": [h1, h0], "ledger_observed_at": now,
    })
    assert journal.observe_checkout_debit(key1, {
        "observed_at": now + 3.0, "cash": 283_070_497,
        "ledger_rows": [h2, h1, h0],
        "first_is_checkout": True,
    }, company_id="999888") is True
    assert journal.transition(key1, "SUBMITTED", "UNKNOWN")
    assert journal.release_executor(owner1)

    observed_dests: list[str] = []

    def _fake_observe(bot, req, budget_seconds=30):
        out = []
        for orig_id, dest_id, _dist in req.routes:
            observed_dests.append(dest_id)
            out.append({
                "origin_id": orig_id, "destination_id": dest_id,
                "status": "observed",
                "detail": {
                    "observed_aircraft_on_route": 0, "demand_event_warning": False,
                    "daily_demand": {"y": 850, "j": 520, "f": 390},
                    "distance_km": 5200, "runway_ft": 13000,
                },
            })
        return {"routes": out}

    monkeypatch.setattr(g4, "observe_routes", _fake_observe)
    monkeypatch.setattr(g4, "read_order_hub_options", lambda bot, model_id="2": {
        "company_id": "999888", "options": [{"id": "24154254", "label": "Dubai (DXB)"}],
    })
    monkeypatch.setattr(g4, "probe_aircraft_order", lambda bot, req: {
        "status": "matched", "company_id": "999888",
        "order_control_available": True, "displayed_cost_usd": 216_929_503,
    })
    captured_reqs: list[object] = []
    monkeypatch.setattr(
        g4, "execute_assisted_g3_on_worker",
        lambda bot, req, allow_autonomous=False: captured_reqs.append((req, allow_autonomous)) or {
            "state": "UNKNOWN", "intent_key": "second_order", "isolated_checkout_debit": True,
        },
    )

    bot, _ = _make_bot(cfg, cash=302_000_000, hangar_free=1, dry_run=False)
    res = g4.evaluate_and_execute_autonomous_aircraft(bot, min_interval_seconds=0)
    assert res["state"] == "unknown"
    assert len(captured_reqs) == 1
    req2, allow_auto = captured_reqs[0]
    assert allow_auto is True
    # Route 2499 -> 3939 from Order #1 in delivery MUST have been excluded!
    assert "3939" not in observed_dests
    assert req2.plan["destination_id"] == "3940"

    # Also verify InvestmentJournal allows Order #2's cycle & claim under allow_debit_verified_in_delivery=True,
    # while still blocking under default G3 flags!
    rec2, _ = journal.register(req2.plan)
    key2 = rec2["intent_key"]
    owner2 = "owner_order_2"
    assert journal.acquire_executor(owner2)
    assert journal.approve_in_cycle(key2, owner2, 230_000_000) == "limite_ciclo_esgotado"
    assert journal.approve_in_cycle(key2, owner2, 230_000_000, ignore_debit_verified_in_delivery=True) is None
    assert journal.transition(key2, "APPROVED", "PRECHECKED")
    assert journal.claim_submission(key2, owner2) is False
    assert journal.claim_submission(key2, owner2, allow_debit_verified_in_delivery=True) is True
    assert journal.release_executor(owner2)


def test_create_routes_uses_research_details_for_post_delivery_and_isolates_errors(isolated_g4, monkeypatch):
    """Post-delivery routing must never require #rDetails, must parse real research_details keys,
    and a TimeoutException on one parked aircraft must not block routing the next parked aircraft."""
    from selenium.common.exceptions import TimeoutException

    import fleet
    from post_delivery_routing import PostDeliveryRoutingStore

    _seed_g4_data(isolated_g4)
    now = time.time()
    with sqlite3.connect(isolated_g4.data / "native_demand.sqlite3") as db:
        db.execute(
            "INSERT OR REPLACE INTO demand VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("3934", "2644", 780, 410, 290, 4210.0, 11800, 0, now),
        )

    cfg = AppConfig()
    cfg.set("options", "route_stopover", "off")
    cfg.set("options", "allow_duplicate_routes", "off")
    cfg.set("options", "auto_seats", "on")

    store = PostDeliveryRoutingStore()
    store.register_plan(
        intent_key="sha256:" + ("e" * 64),
        hub_id="3934", destination_id="2644", model_id="2", engine_id="7",
        configuration_yjf={"y": 105, "j": 117, "f": 87}, registration="PP-283",
    )

    ajax_calls: list[tuple[str, str]] = []
    created_calls: list[tuple[str, str, fleet.RouteCandidate]] = []

    class _FakeBot:
        stopping = False
        dry_run = False
        mode = EASY

        def __init__(self):
            self.config = cfg

        def fuel_cost_basis(self):
            return 800.0

        def co2_cost_basis(self):
            return 180.0

        def load_factor(self):
            return 0.85

        def open_popup(self, *a, **kw):
            pass

        def close_popup(self, *a, **kw):
            pass

        def ajax(self, url, target, timeout=20):
            ajax_calls.append((url, target))
            if target == "rDetails":
                raise AssertionError("Post-delivery routing must NOT call bot.ajax(..., 'rDetails')")
            return None

        def js(self, script, *args):
            if "hubSelect" in script and "val(arguments[0])" not in script:
                if "options" in script:
                    return [{"id": "2499", "label": "Dubai"}, {"id": "3934", "label": "Ulaanbaatar"}]
                return "2499"
            return 0

    bot = _FakeBot()
    monkeypatch.setattr(fleet, "read_parked", lambda _b: [
        fleet.ParkedAircraft("26279093", "Cessna Citation X- VIP", "Cessna Citation X-VIP", 12),
        fleet.ParkedAircraft("26278585", "A380-800", "PP-283", 600),
    ])

    def _fake_parked_specs(_b, aid):
        if aid == "26278585":
            return {"id": "3934", "range": "14,500", "runway": "9,680"}
        return None

    def _fake_search(_b, hub_id, dist, rwy):
        # Simulate Cessna Citation X-VIP hitting a Selenium TimeoutException during generic search.
        raise TimeoutException("simulated timeout on first parked aircraft")

    monkeypatch.setattr(fleet, "parked_specs", _fake_parked_specs)
    monkeypatch.setattr(fleet, "search_routes", _fake_search)
    monkeypatch.setattr(fleet, "research_details", lambda _b, hub_id, dest_id: {
        "codes": ["ULN", "GUM"],
        "runways": ["11,811 ft", "12,015 ft"],
        "occupied": "0",
        "capable_aircraft_ids": ["26278585"],
        "observed_daily_demand": {"y": "780", "j": "410", "f": "290"},
        "event_demand_boosted": None,
    })

    def _fake_create_route(_b, ac, cand, *, origin_id="", **kw):
        created_calls.append((ac.reg, str(origin_id), cand))
        return "created"

    monkeypatch.setattr(fleet, "create_route", _fake_create_route)

    created = fleet.create_routes(bot, max_routes=2)
    assert created == 1
    assert len(created_calls) == 1
    reg, origin_id, cand = created_calls[0]
    assert reg == "PP-283"
    assert origin_id == "3934"
    assert cand.arr_id == "2644"
    assert cand.distance == 4210.0
    assert (cand.y, cand.j, cand.f) == (780, 410, 290)
    assert cand.runway == 12015
    assert store.awaiting() == []


def test_reconcile_unknown_without_isolated_debit_via_active_fleet_registration(isolated_g4, monkeypatch):
    """An UNKNOWN order whose 120s debit was missed still confirms once the exact registration is flying."""
    import assisted_aircraft_order as aao

    cfg = AppConfig()
    cfg.set("investment", "planning_enabled", "on")
    cfg.set("investment", "mode", "autonomous")
    cfg.set("investment", "auto_buy_aircraft", "on")
    cfg.set("investment", "max_single_investment", "230000000")
    cfg.set("investment", "max_daily_spend", "2300000000")
    cfg.set("investment", "max_cycle_spend", "230000000")
    cfg.set("investment", "max_acquisitions_per_day", "20")
    cfg.save()

    journal = InvestmentJournal(profile_id=isolated_g4.label)
    plan = {
        "plan_id": "plan-pp293",
        "kind": "aircraft",
        "snapshot_id": "sha256:" + "1" * 64,
        "hub_id": "3934",
        "model_id": "2",
        "engine_id": "7",
        "origin_id": "3934",
        "destination_id": "2555",
        "configuration_yjf": {"y": 121, "j": 148, "f": 61},
        "checkout_cost": 216_979_503,
        "estimated_cost": 216_979_503,
        "capital_costs": {
            "aircraft_cost": 216_979_503, "engine_delta_cost": 0, "hub_cost": 0,
            "route_fee": 0, "hangar_cost": 0, "other_fees": 0, "total_investment": 216_979_503,
        },
    }
    reg_intent, _ = journal.register(plan)
    key = reg_intent["intent_key"]

    owner = "a" * 32
    assert journal.acquire_executor(owner)
    assert journal.approve_in_cycle(key, owner, 230_000_000) is None
    assert journal.transition(key, "APPROVED", "PRECHECKED")
    now = time.time()
    assert journal.claim_submission(
        key, owner,
        baseline={
            "company_id": "123456",
            "delivery_hub_id": "24154254",
            "fleet_ids": ["100", "101"],
            "observed_at": now - 5.0,
            "registration": "PP-293",
            "cash": 400_000_000,
            "ledger_rows": ["0" * 64],
            "ledger_observed_at": now - 2.0,
        },
    )
    assert journal.transition(key, "SUBMITTED", "UNKNOWN")
    assert journal.release_executor(owner)
    # Age the submission by 1 hour (past 120s debit window and 15 min MAX_WINDOW)
    with sqlite3.connect(journal.path) as conn, conn:
        conn.execute("UPDATE intents SET updated_at = updated_at - 3600 WHERE intent_key=?", (key,))
        conn.execute("UPDATE events SET observed_at = observed_at - 3600 WHERE intent_key=?", (key,))

    # Confirm no isolated debit was recorded
    assert "observed_checkout_debit_at" not in journal.get(key)

    bot = SimpleNamespace(
        config=cfg,
        stopping=False,
        dry_run=False,
        _observation_only=False,
        _observation_company_id="123456",
        _require_observation_session=lambda: None,
        _verify_observation_company=lambda: None,
        open_popup=lambda *a, **kw: None,
        close_popup=lambda **kw: None,
        notify=lambda *a, **kw: True,
    )
    now = time.time()
    monkeypatch.setattr(aao, "read_parked_ids", lambda _b: [])
    monkeypatch.setattr(aao, "read_pilot_pending", lambda _b, baseline=True: {
        "company_id": "123456",
        "profile_id": isolated_g4.label,
        "observed_at": now - 1.0,
        "observed_until": now,
        "fleet_ids": ["100", "101", "26395412"],
        "registrations_by_id": {"100": "PP-100", "101": "PP-101", "26395412": "PP-293"},
        "pending": {"rows": []},
    })
    monkeypatch.setattr(aao, "_is_active_routed_aircraft", lambda aid, reg, since: aid == "26395412" and reg == "PP-293")

    aao.reconcile_submitted_aircraft(bot)

    settled = journal.get(key)
    assert settled["state"] == "CONFIRMED"
    assert settled["observed_aircraft_id"] == "26395412"
    assert journal.unresolved()["count"] == 0


def test_unknown_with_observed_aircraft_id_unblocks_g4_swap_and_registers_post_delivery(isolated_g4, monkeypatch):
    """An UNKNOWN in-delivery order with observed_aircraft_id (missed 120s debit) must NOT block G4 or model_swap."""
    import assisted_aircraft_order as aao
    import autonomous_aircraft_order as g4
    import fleet_automation as fa
    from investment_journal import is_verified_in_delivery
    from post_delivery_routing import PostDeliveryRoutingStore

    cfg = AppConfig()
    cfg.set("investment", "planning_enabled", "on")
    cfg.set("investment", "mode", "autonomous")
    cfg.set("investment", "auto_buy_aircraft", "on")
    cfg.set("investment", "max_single_investment", "230000000")
    cfg.set("investment", "max_daily_spend", "4600000000")
    cfg.set("investment", "max_cycle_spend", "230000000")
    cfg.set("investment", "max_acquisitions_per_day", "20")
    cfg.set("settings", "goal_model", "A380-800")
    cfg.set("settings", "cash_reserve", "100000")
    cfg.set("options", "optimal_ticket_pricing", "on")
    cfg.save()

    journal = InvestmentJournal(profile_id=isolated_g4.label)
    plan1 = {
        "plan_id": "plan-pp354",
        "kind": "aircraft",
        "snapshot_id": "sha256:" + "2" * 64,
        "hub_id": "465",
        "model_id": "2",
        "engine_id": "7",
        "origin_id": "465",
        "destination_id": "1023",
        "configuration_yjf": {"y": 135, "j": 180, "f": 35},
        "checkout_cost": 216_879_503,
        "estimated_cost": 216_879_503,
        "capital_costs": {
            "aircraft_cost": 216_879_503, "engine_delta_cost": 0, "hub_cost": 0,
            "route_fee": 0, "hangar_cost": 0, "other_fees": 0, "total_investment": 216_879_503,
        },
    }
    reg1, _ = journal.register(plan1)
    key1 = reg1["intent_key"]

    owner1 = "b" * 32
    assert journal.acquire_executor(owner1)
    assert journal.approve_in_cycle(key1, owner1, 230_000_000) is None
    assert journal.transition(key1, "APPROVED", "PRECHECKED")
    now = time.time()
    assert journal.claim_submission(
        key1, owner1,
        baseline={
            "company_id": "27631823",
            "delivery_hub_id": "24118947",
            "fleet_ids": ["100", "101"],
            "observed_at": now - 5.0,
            "registration": "PP-354",
            "cash": 245_755_362,
            "ledger_rows": ["0" * 64],
            "ledger_observed_at": now - 2.0,
        },
    )
    assert journal.transition(key1, "SUBMITTED", "UNKNOWN")
    assert journal.release_executor(owner1)

    # Without debit AND without observed_aircraft_id: MUST stay blocking!
    assert is_verified_in_delivery(journal.get(key1)) is False
    bot_swap = SimpleNamespace(config=cfg)
    ok_before, reason_before, _ = fa.check_replacement_buy_readiness(
        bot_swap, buy_model="A380-800", free_cash=588_000_000, now=now + 300,
    )
    assert ok_before is False and reason_before == "intencao_anterior_pendente"

    # Simulate reconcile discovering PP-354 (27500555) still in Pending delivery (past 120s debit window)
    with sqlite3.connect(journal.path) as conn, conn:
        conn.execute("UPDATE intents SET updated_at = updated_at - 300 WHERE intent_key=?", (key1,))
        conn.execute("UPDATE events SET observed_at = observed_at - 300 WHERE intent_key=?", (key1,))

    bot_rec = SimpleNamespace(
        config=cfg,
        stopping=False,
        dry_run=False,
        _observation_only=False,
        _observation_company_id="27631823",
        _require_observation_session=lambda: None,
        _verify_observation_company=lambda: None,
        open_popup=lambda *a, **kw: None,
        close_popup=lambda **kw: None,
        notify=lambda *a, **kw: True,
    )
    now2 = time.time()
    monkeypatch.setattr(aao, "read_parked_ids", lambda _b: [])
    monkeypatch.setattr(aao, "read_pilot_pending", lambda _b, baseline=True: {
        "company_id": "27631823",
        "profile_id": isolated_g4.label,
        "observed_at": now2 - 1.0,
        "observed_until": now2,
        "fleet_ids": ["100", "101", "27500555"],
        "registrations_by_id": {"100": "PP-100", "101": "PP-101", "27500555": "PP-354"},
        "pending": {"rows": [{"id": "27500555", "status": "delivery", "registration": "PP-354"}]},
    })

    aao.reconcile_submitted_aircraft(bot_rec)

    after = journal.get(key1)
    assert after["state"] == "UNKNOWN"
    assert "observed_checkout_debit_at" not in after
    assert after["observed_aircraft_id"] == "27500555"
    assert is_verified_in_delivery(after) is True

    # Missing post-delivery routing plan must have been registered automatically during reconcile
    store = PostDeliveryRoutingStore()
    assert store.has_plan(key1) is True
    pdp = store.lookup_for_aircraft(aircraft_id="27500555")
    assert pdp is not None and pdp["registration"] == "PP-354" and pdp["hub_id"] == "465" and pdp["destination_id"] == "1023"

    # Both model_swap preflight, G4, and InvestmentJournal (autonomous flags) must now pass intencao_anterior_pendente
    ok_swap, reason_swap, _ = fa.check_replacement_buy_readiness(
        bot_swap, buy_model="A380-800", free_cash=588_000_000, now=now2 + 10,
    )
    assert reason_swap != "intencao_anterior_pendente"

    bot_g4 = SimpleNamespace(
        config=cfg,
        stopping=False,
        dry_run=False,
        _observation_only=False,
        stats=lambda: SimpleNamespace(hangar_free=0),
        read_money=lambda: 588_000_000,
    )
    res_g4 = g4.evaluate_and_execute_autonomous_aircraft(bot_g4, min_interval_seconds=0)
    assert res_g4["reason"] == "hangar_sem_vaga_confirmada"

    plan2 = {**plan1, "plan_id": "plan-pp355", "destination_id": "2044"}
    reg2, _ = journal.register(plan2)
    key2 = reg2["intent_key"]
    owner2 = "c" * 32
    assert journal.acquire_executor(owner2)
    assert journal.approve_in_cycle(key2, owner2, 230_000_000) == "limite_ciclo_esgotado"
    assert journal.approve_in_cycle(key2, owner2, 230_000_000, ignore_debit_verified_in_delivery=True) is None
    assert journal.transition(key2, "APPROVED", "PRECHECKED")
    assert journal.claim_submission(key2, owner2) is False
    assert journal.claim_submission(key2, owner2, allow_debit_verified_in_delivery=True) is True
    assert journal.release_executor(owner2)


def test_g4_global_event_falls_back_to_clean_pre_event_baseline_and_prefers_clean(isolated_g4, monkeypatch):
    """During a global AM4 event (all routes boosted), G4 uses conservative pre-event SQLite baseline without inflating cabin."""
    _seed_g4_data(isolated_g4)
    # Add a second clean pre-event route (higher baseline profit, recorded 7 days ago) so Stage 2 observes a global event
    old_ts = time.time() - 7 * 86400
    with sqlite3.connect(isolated_g4.data / "native_demand.sqlite3") as db:
        db.execute("UPDATE demand SET observed_at = ?", (old_ts,))
        db.execute(
            "INSERT OR REPLACE INTO demand VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("2499", "2555", 1191, 640, 520, 6565.0, 13829, None, old_ts),
        )

    cfg = AppConfig()
    _enable_g4(cfg)
    # Global +60% event on ALL observed routes (like New Year's Day 2027-01-01)
    monkeypatch.setattr(g4, "observe_routes", lambda bot, req, budget_seconds=45: {
        "routes": [
            {
                "origin_id": "2499", "destination_id": "2555", "status": "observed",
                "detail": {
                    "observed_aircraft_on_route": 0,
                    "event_demand_boosted": True,
                    "observed_daily_demand": {"y": 1906, "j": 1024, "f": 832},
                    "origin_runway_ft": 14534, "destination_runway_ft": 13829,
                },
            },
            {
                "origin_id": "2499", "destination_id": "3939", "status": "observed",
                "detail": {
                    "observed_aircraft_on_route": 0,
                    "event_demand_boosted": True,
                    "observed_daily_demand": {"y": 1482, "j": 954, "f": 741},
                    "origin_runway_ft": 13124, "destination_runway_ft": 14764,
                },
            },
        ]
    })
    monkeypatch.setattr(g4, "read_order_hub_options", lambda bot, model_id="2": {
        "company_id": "999888",
        "options": [{"delivery_hub_id": "24154254", "label": "Dubai (DXB)", "disabled": False}],
    })
    monkeypatch.setattr(g4, "probe_aircraft_order", lambda bot, req: {
        "status": "ok",
        "company_id": "999888",
        "displayed_cost_usd": 216_879_503,
        "order_control_available": True,
    })

    bot_dry, _ = _make_bot(cfg, cash=300_000_000, hangar_free=2, dry_run=True)
    res_global = g4.evaluate_and_execute_autonomous_aircraft(bot_dry, min_interval_seconds=0)
    assert res_global["state"] == "dry_run"
    # Verify cabin matches the UNBOOSTED baseline demand for 2499->3939 (not inflated +60% event demand!)
    from gamemode import EASY
    from route_optimizer import estimate_route
    model_spec = {"id": "2", "name": "A380-800", "price": 215_629_503, "capacity": 600, "range": 14500, "runway": 9680, "speed": 945, "fuel": 21.5, "co2": 0.16, "a_check": 6_468_885, "a_check_hours": 450}
    expected_est = estimate_route(
        g4._LiveRouteCandidate(distance=4760.0, y=926, j=596, f=463),
        seats=600, model=model_spec,
        mode=EASY, load_factor=bot_dry.load_factor(), fuel_price=bot_dry.fuel_cost_basis(),
        co2_price=bot_dry.co2_cost_basis(), premium=True, optimal_pricing=False,
    )
    boosted_est = estimate_route(
        g4._LiveRouteCandidate(distance=4760.0, y=1482, j=954, f=741),
        seats=600, model=model_spec,
        mode=EASY, load_factor=bot_dry.load_factor(), fuel_price=bot_dry.fuel_cost_basis(),
        co2_price=bot_dry.co2_cost_basis(), premium=True, optimal_pricing=False,
    )
    assert res_global["cabin_yjf"] == {"y": expected_est.layout[0], "j": expected_est.layout[1], "f": expected_est.layout[2]}
    assert res_global["cabin_yjf"] != {"y": boosted_est.layout[0], "j": boosted_est.layout[1], "f": boosted_est.layout[2]}

    # When one route (2555) is CLEAN and the higher-profit route (3939) is event-boosted, the CLEAN route MUST win!
    monkeypatch.setattr(g4, "observe_routes", lambda bot, req, budget_seconds=45: {
        "routes": [
            {
                "origin_id": "2499", "destination_id": "2555", "status": "observed",
                "detail": {
                    "observed_aircraft_on_route": 0,
                    "event_demand_boosted": False,
                    "observed_daily_demand": {"y": 1191, "j": 640, "f": 520},
                    "origin_runway_ft": 14534, "destination_runway_ft": 13829,
                },
            },
            {
                "origin_id": "2499", "destination_id": "3939", "status": "observed",
                "detail": {
                    "observed_aircraft_on_route": 0,
                    "event_demand_boosted": True,
                    "observed_daily_demand": {"y": 1482, "j": 954, "f": 741},
                    "origin_runway_ft": 13124, "destination_runway_ft": 14764,
                },
            },
        ]
    })
    res_clean_wins = g4.evaluate_and_execute_autonomous_aircraft(bot_dry, min_interval_seconds=0)
    assert res_clean_wins["state"] == "dry_run"
    assert not (res_clean_wins["route"].endswith("KMG") or "3939" in res_clean_wins["route"])


