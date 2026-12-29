"""Tests for external hub ranking, G4 stopover screening, route reprice, auto-hangar, and model swap."""
from __future__ import annotations

import json
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import external_hub_ranking as ehr  # noqa: E402
import fleet_automation as fa  # noqa: E402
import route_reprice as rr  # noqa: E402
from gamemode import EASY  # noqa: E402
from two_stage_screening import screen_native_demand  # noqa: E402


def _create_demand_db(path: Path, rows: list[tuple]) -> Path:
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE demand ("
            "origin_id TEXT, destination_id TEXT, y INTEGER, j INTEGER, f INTEGER, "
            "distance_km REAL, runway_ft INTEGER, event_demand_boosted INTEGER, observed_at REAL)"
        )
        db.executemany("INSERT INTO demand VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return path


def test_two_stage_screening_stopover_flag(tmp_path: Path):
    now = time.time()
    db_path = _create_demand_db(
        tmp_path / "native_demand.sqlite3",
        [
            # Direct route (10,000 km <= 14,500 km)
            ("2499", "3939", 900, 400, 200, 10000.0, 12000, 0, now),
            # Ultra-long route requiring stopover (18,000 km > 14,500 km)
            ("2499", "1440", 1200, 700, 500, 18000.0, 12000, 0, now),
        ],
    )
    a380 = {"name": "A380-800", "capacity": 600, "range": 14500, "runway": 9680, "speed": 945, "fuel": 21.5}

    direct_only = screen_native_demand(
        model=a380, mode=EASY, owned_hub_ids=["2499"],
        allow_stopover=False, demand_db_path=db_path,
    )
    assert [r["destination_id"] for r in direct_only["top_k"]] == ["3939"]
    assert direct_only["top_k"][0]["needs_stopover"] is False

    with_stopover = screen_native_demand(
        model=a380, mode=EASY, owned_hub_ids=["2499"],
        allow_stopover=True, demand_db_path=db_path,
    )
    dests = {r["destination_id"]: r for r in with_stopover["top_k"]}
    assert set(dests.keys()) == {"3939", "1440"}
    assert dests["1440"]["needs_stopover"] is True
    assert dests["1440"]["direct_distance_km"] == 18000
    assert dests["1440"]["distance_km"] == int(round(18000 * 1.03))


def test_external_hub_ranking_excludes_owned_and_scores_candidates(tmp_path: Path):
    now = time.time()
    db_path = _create_demand_db(
        tmp_path / "native_demand.sqlite3",
        [
            ("2499", "3939", 1000, 600, 350, 5000.0, 12000, 0, now),
            ("2499", "1440", 1400, 800, 450, 13000.0, 12000, 0, now),
        ],
    )
    exp_path = tmp_path / "hub_expansion.json"
    exp_path.write_text(json.dumps({
        "candidates": {
            "1440": {"id": "1440", "name": "Los Angeles", "code": "LAX", "hub_price": 45_000_000, "hub_points": 20},
            "3939": {"id": "3939", "name": "Kunming", "code": "KMG", "hub_price": 18_000_000, "hub_points": 20},
        }
    }), encoding="utf-8")
    a380 = {
        "name": "A380-800", "capacity": 600, "range": 14500, "runway": 9680,
        "speed": 945, "fuel": 21.5, "price": 215_629_503,
    }
    res = ehr.rank_external_hubs(
        model=a380, owned_hub_ids=["2499"], demand_db_path=db_path, hub_expansion_path=exp_path,
    )
    assert res["status"] == "ok"
    ids = [h["hub_id"] for h in res["hubs"]]
    assert "2499" not in ids
    assert set(ids) == {"1440", "3939"}
    lax = next(h for h in res["hubs"] if h["hub_id"] == "1440")
    assert lax["code"] == "LAX"
    assert lax["hub_price_usd"] == 45_000_000
    assert lax["estimated_payback_days"] is not None and lax["estimated_payback_days"] > 0


def test_route_reprice_parsing_and_cycle(tmp_path: Path, monkeypatch):
    panel = rr.parse_ticket_panel({
        "e": "3623", "b": "7466", "f": "11559",
        "auto_onclick": "playSound('neutral_click');ticketPriceSuggest(3623,7466,11559,this,344);",
        "save_onclick": "Ajax('set_ticket_prices.php?e='+$('#eTicket').val()+'&id=36280264','runme',this);",
        "has_save": True,
    })
    assert panel is not None
    assert panel["current"] == (3623, 7466, 11559)
    assert panel["autoprice"] == (3623, 7466, 11559)
    assert panel["route_id"] == "36280264"
    assert rr.needs_reprice((3623, 7466, 11559), (3984, 8062, 12251)) is True
    assert rr.needs_reprice((3984, 8062, 12251), (3984, 8062, 12251)) is False

    monkeypatch.setattr(
        rr.RouteRegistry, "snapshot",
        lambda self: {"current_relations": [{"aircraft_id": "24133203", "registration": "PP-0103-4", "route_key": "DAC-MAD"}]},
    )
    applied_calls = []

    class _FakeCfg:
        def get_bool(self, sec, key, default=False):
            return key in ("auto_reprice_routes", "optimal_ticket_pricing")

    class _FakeBot:
        config = _FakeCfg()
        stopping = False
        _observation_only = False
        dry_run = False
        mode = EASY

        def open_popup(self, *a, **kw): pass
        def close_popup(self, **kw): pass
        def ajax(self, *a, **kw): pass
        def pause(self, *a, **kw): pass

        def js(self, script, *args):
            if "ticketPriceSuggest" in script:
                return {
                    "e": "3623", "b": "7466", "f": "11559",
                    "auto_onclick": "ticketPriceSuggest(3623,7466,11559,this,344);",
                    "save_onclick": "Ajax('set_ticket_prices.php?e=1&id=36280264','runme',this);",
                    "has_save": True,
                }
            applied_calls.append(args)
            return True

    store = rr.RouteRepriceStore(data_dir=tmp_path)
    out = rr.run_route_reprice_cycle(_FakeBot(), store=store)
    assert out["status"] == "ok"
    assert out["checked"] == 1
    assert out["adjusted"] == 1
    assert applied_calls == [(3984, 8062, 12251)]
    # Second run within 24h is throttled
    out2 = rr.run_route_reprice_cycle(_FakeBot(), store=store)
    assert out2["status"] == "up_to_date"


def test_fleet_automation_validation_hangar_buy_and_model_swap(tmp_path: Path, monkeypatch):
    store = fa.FleetAutomationStore(data_dir=tmp_path)
    assert store.load_plan()["hangar_buy"]["enabled"] is False
    assert store.load_plan()["model_swap"]["enabled"] is False

    with pytest.raises(ValueError):
        store.validate_plan({"model_swap": {"enabled": True, "sell_model": ""}})
    with pytest.raises(ValueError):
        store.validate_plan({"model_swap": {"enabled": True, "sell_model": "A380-800", "buy_model": "A380-800"}})
    with pytest.raises(ValueError):
        store.validate_plan({"hangar_buy": {"amount": 5}})

    ok, reason = fa.evaluate_hangar_buy_readiness(
        {"enabled": True, "only_when_full": True, "max_price_usd": 300_000_000,
         "min_cash_reserve_usd": 50_000_000, "max_buys_per_24h": 1},
        hangar_free=0, quote_price_usd=250_000_000, free_cash_usd=400_000_000, buys_24h=0,
    )
    assert ok is True and reason == "pronto"
    ok2, reason2 = fa.evaluate_hangar_buy_readiness(
        {"enabled": True, "only_when_full": True, "max_price_usd": 200_000_000,
         "min_cash_reserve_usd": 50_000_000, "max_buys_per_24h": 1},
        hangar_free=0, quote_price_usd=250_000_000, free_cash_usd=400_000_000, buys_24h=0,
    )
    assert ok2 is False and reason2 == "preco_acima_do_teto"

    # End-to-end Model Swap cycle (sells lowest-margin MC-21-400)
    store.save_plan({
        "hangar_buy": {"enabled": False},
        "model_swap": {
            "enabled": True,
            "sell_model": "MC-21-400",
            "buy_model": "A380-800",
            "min_cash_before_sell_usd": 220_000_000,
            "min_market_pct": 70,
            "only_when_hangar_full": True,
            "max_swaps_per_24h": 2,
            "notify_telegram": True,
        },
    })
    monkeypatch.setattr(fa, "_read_last_hangar_observation", lambda: {"capacity": 275, "occupied": 275, "free": 0})
    monkeypatch.setattr(
        fa.RouteRegistry, "snapshot",
        lambda self: {
            "current_relations": [
                {"aircraft_id": "10", "registration": "PP-HIGH", "model": "MC-21-400", "route_key": "A-B",
                 "last_24h": {"estimated_operating_margin": 900_000}},
                {"aircraft_id": "20", "registration": "PP-LOW", "model": "MC-21-400", "route_key": "C-D",
                 "last_24h": {"estimated_operating_margin": 250_000}},
            ]
        },
    )
    sold_ids = []
    notified = []
    updated_stats = []

    class _FakeBot:
        stopping = False
        _observation_only = False
        dry_run = False

        def __init__(self):
            self.cash = 300_000_000

        def read_money(self): return self.cash
        def open_popup(self, *a, **kw): pass
        def close_popup(self, **kw): pass
        def ajax(self, *a, **kw): pass
        def pause(self, *a, **kw): pass
        def update_stats(self, **kw): updated_stats.append(kw)
        def notify(self, msg, category="aircraft"): notified.append((msg, category))

        def js(self, script, *args):
            if "landedList" in script and ":scope > div" in script:
                return ["10", "20"]
            if "still_landed" in script:
                return {"refused": False, "message": "", "still_landed": False}
            if "READ_SELL" in script or "available:" in script:
                return {"available": True, "onclick": "fleet_sell.php"}
            if "mode=do" in script and "doBtn.click" in script:
                sold_ids.append(args[0])
                self.cash += 470_154
                return True
            if "has_confirm_button" in script:
                return {"has_confirm_button": True, "value_text": "$ 470,154",
                        "original_text": "$ 5,664,503", "full_text": "Market 83% $ 470,154"}
            return True

    import maintenance_ledger
    monkeypatch.setattr(maintenance_ledger.MaintenanceLedger, "entries", lambda self: [])

    out = fa.run_fleet_automation_cycle(_FakeBot(), store=store)
    assert out["swap"]["state"] == "sold"
    assert out["swap"]["registration"] == "PP-LOW"
    assert out["swap"]["confirmed"] is True
    assert out["swap"]["cash_delta"] == 470_154
    assert sold_ids == ["20"]
    assert updated_stats == [{"hangar_free": 1}]
    assert len(notified) == 1
    assert "PP-LOW" in notified[0][0]


def test_model_swap_rejects_unconfirmed_sale_and_ignores_historical_fakes(tmp_path: Path, monkeypatch):
    store = fa.FleetAutomationStore(data_dir=tmp_path)
    store.save_plan({
        "hangar_buy": {"enabled": False},
        "model_swap": {
            "enabled": True,
            "sell_model": "MC-21-400",
            "buy_model": "A380-800",
            "min_cash_before_sell_usd": 220_000_000,
            "min_market_pct": 70,
            "only_when_hangar_full": True,
            "max_swaps_per_24h": 2,
            "notify_telegram": True,
        },
    })
    # Pre-populate 5 historical fake entries where cash never changed: they must NOT count toward 24h limit.
    now = time.time()
    store.save_state({
        "swap_history": [
            {"at": now - 60 * i, "aircraft_id": "24008888", "registration": "21-400-8",
             "cash_before": 248_000_000, "cash_after": 248_000_000}
            for i in range(1, 6)
        ]
    })
    assert fa.build_fleet_automation_report(store=store, now=now)["model_swaps_24h"] == 0

    monkeypatch.setattr(fa, "_read_last_hangar_observation", lambda: {"capacity": 289, "occupied": 289, "free": 0})
    monkeypatch.setattr(
        fa.RouteRegistry, "snapshot",
        lambda self: {
            "current_relations": [
                {"aircraft_id": "24008888", "registration": "21-400-8", "model": "MC-21-400", "route_key": "UIO-DTW",
                 "last_24h": {"estimated_operating_margin": 200_000}},
                {"aircraft_id": "24008899", "registration": "21-400-9", "model": "MC-21-400", "route_key": "GRU-SCL",
                 "last_24h": {"estimated_operating_margin": 300_000}},
            ]
        },
    )
    import maintenance_ledger
    monkeypatch.setattr(maintenance_ledger.MaintenanceLedger, "entries", lambda self: [])

    notified = []

    class _RefusedSellBot:
        stopping = False
        _observation_only = False
        dry_run = False

        def read_money(self): return 300_000_000  # Never rises because AM4 refused the sell!
        def open_popup(self, *a, **kw): pass
        def close_popup(self, **kw): pass
        def ajax(self, *a, **kw): pass
        def pause(self, *a, **kw): pass
        def notify(self, msg, category="aircraft"): notified.append(msg)

        def js(self, script, *args):
            if "landedList" in script and ":scope > div" in script:
                return ["24008899"]  # 24008888 is in flight -> skipped automatically!
            if "still_landed" in script:
                return {"refused": True, "message": "Cannot sell while under maintenance", "still_landed": True}
            if "available:" in script:
                return {"available": True, "onclick": "fleet_sell.php"}
            if "has_confirm_button" in script:
                return {"has_confirm_button": True, "value_text": "$ 504,141",
                        "original_text": "$ 5,664,503", "full_text": "Market 89% $ 504,141"}
            return True

    out = fa.run_fleet_automation_cycle(_RefusedSellBot(), store=store)
    assert out["swap"]["state"] == "idle"
    assert notified == []
    assert fa.build_fleet_automation_report(store=store)["model_swaps_24h"] == 0


def test_model_swap_blocks_selling_when_replacement_cannot_be_bought(tmp_path: Path, monkeypatch):
    from config import AppConfig

    store = fa.FleetAutomationStore(data_dir=tmp_path)
    store.save_plan({
        "hangar_buy": {"enabled": False},
        "model_swap": {
            "enabled": True,
            "sell_model": "MC-21-400",
            "buy_model": "A380-800",
            "min_cash_before_sell_usd": 100_000_000,  # Low user floor, but A380 costs ~218M+!
            "min_market_pct": 70,
            "only_when_hangar_full": True,
            "max_swaps_per_24h": 5,
            "notify_telegram": True,
        },
    })
    monkeypatch.setattr(fa, "_read_last_hangar_observation", lambda: {"capacity": 289, "occupied": 289, "free": 0})
    import maintenance_ledger
    monkeypatch.setattr(maintenance_ledger.MaintenanceLedger, "entries", lambda self: [])

    cfg = AppConfig()
    cfg.set("investment", "planning_enabled", "on")
    cfg.set("investment", "mode", "autonomous")
    cfg.set("investment", "auto_buy_aircraft", "off")  # G4 OFF!

    class _CfgBot:
        stopping = False
        _observation_only = False
        dry_run = False
        config = cfg

        def read_money(self): return 180_000_000
        def open_popup(self, *a, **kw): raise AssertionError("Must not open game popup when G4 cannot buy!")
        def close_popup(self, **kw): pass

    out_g4_off = fa.run_fleet_automation_cycle(_CfgBot(), store=store)
    assert out_g4_off["swap"]["state"] == "blocked"
    assert out_g4_off["swap"]["reason"] == "compra_autonoma_g4_desligada"

    # Now enable G4, but cash ($180M) is below A380-800 (~$218.9M with cabin buffer) -> MUST NOT SELL!
    cfg.set("investment", "auto_buy_aircraft", "on")
    cfg.set("investment", "max_single_investment", "230000000")
    cfg.set("investment", "max_daily_spend", "2300000000")
    cfg.set("investment", "max_cycle_spend", "230000000")
    cfg.set("investment", "max_acquisitions_per_day", "10")
    import economy
    import investment_journal
    monkeypatch.setattr(
        investment_journal.InvestmentJournal, "read_existing",
        classmethod(lambda cls, **kw: {"intents": [], "period_usage": {"acquisition_count": 0, "estimated_exposure": 0}}),
    )
    monkeypatch.setattr(
        economy, "load_market",
        lambda: [{"id": "2", "name": "A380-800", "price": 215_629_503, "capacity": 600, "range": 14500, "runway": 9680, "speed": 945, "fuel": 21.5}],
    )
    out_low_cash = fa.run_fleet_automation_cycle(_CfgBot(), store=store)
    assert out_low_cash["swap"]["state"] == "blocked"
    assert out_low_cash["swap"]["reason"] == "saldo_insuficiente_para_substituta"


def test_web_api_external_ranking_and_fleet_automation(tmp_path: Path, monkeypatch):
    import paths as paths_mod
    from config import AppConfig
    from web import WebDashboard

    fake_profile = SimpleNamespace(
        data=tmp_path,
        session=tmp_path / "session",
        logs=tmp_path / "logs",
        settings=tmp_path / "settings.ini",
        secrets=tmp_path / "secrets.ini",
        label="test",
        is_main=True,
    )
    monkeypatch.setattr(paths_mod, "current", lambda: fake_profile)

    cfg = AppConfig()
    cfg.set("web", "host", "127.0.0.1")
    cfg.set("web", "port", "0")
    dummy_bot = SimpleNamespace(
        running=False,
        is_alive=lambda: False,
        state="Parado",
        start=lambda: None,
        stop=lambda: None,
        load_factor=lambda: 0.85,
        stats=lambda: SimpleNamespace(money=None, fuel_price=None, co2_price=None, mode="easy"),
    )
    dash = WebDashboard(dummy_bot, cfg, SimpleNamespace(since=lambda n=0: [], last_id=0))
    assert dash.start() is True
    try:
        base = f"http://127.0.0.1:{dash.server.server_port}"
        with urllib.request.urlopen(f"{base}/api/hubs/external-ranking", timeout=5) as r:
            assert r.status == 200
            body = json.loads(r.read().decode("utf-8"))
            assert "hubs" in body

        with urllib.request.urlopen(f"{base}/api/fleet/automation", timeout=5) as r:
            assert r.status == 200
            body = json.loads(r.read().decode("utf-8"))
            assert body["plan"]["hangar_buy"]["enabled"] is False
            assert body["plan"]["model_swap"]["enabled"] is False

        req_no_csrf = urllib.request.Request(
            f"{base}/api/fleet/automation",
            data=json.dumps({"hangar_buy": {"enabled": True}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req_no_csrf, timeout=5)
        assert exc.value.code == 403

        req_ok = urllib.request.Request(
            f"{base}/api/fleet/automation",
            data=json.dumps({
                "hangar_buy": {"enabled": True, "amount": 1, "max_price_usd": 600_000_000},
                "model_swap": {"enabled": True, "sell_model": "MC-21-400", "buy_model": "A380-800"},
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        with urllib.request.urlopen(req_ok, timeout=5) as r:
            assert r.status == 200
            saved = json.loads(r.read().decode("utf-8"))
            assert saved["ok"] is True
            assert saved["automation"]["plan"]["model_swap"]["sell_model"] == "MC-21-400"
    finally:
        dash.stop()


def test_dispatch_profitability_blocks_unprofitable_and_approves_profitable(tmp_path: Path, monkeypatch):
    import dispatch_profitability as dp
    import selective_depart as sd

    # 1. Zero remaining demand -> always unprofitable
    ev_zero = dp.evaluate_flight_profitability(
        seats_yjf=(400, 50, 20), remaining_yjf=(0, 0, 0), tickets_yjf=(3000, 6000, 9000),
        distance_km=10000.0, fuel_lbs_per_km=21.5, fuel_price_per_1000=800.0, co2_price_per_1000=150.0,
    )
    assert ev_zero["profitable"] is False
    assert ev_zero["reason"] == "demanda_esgotada"

    # 2. Tiny remaining demand (5 Y pax * $3000 = $15,000) vs fuel cost (21.5 * 10000 / 1000 * 800 = $172,000) -> blocked
    ev_loss = dp.evaluate_flight_profitability(
        seats_yjf=(400, 50, 20), remaining_yjf=(5, 0, 0), tickets_yjf=(3000, 6000, 9000),
        distance_km=10000.0, fuel_lbs_per_km=21.5, fuel_price_per_1000=800.0, co2_price_per_1000=150.0,
    )
    assert ev_loss["profitable"] is False
    assert ev_loss["reason"] == "demanda_nao_cobre_custos"
    assert ev_loss["expected_profit_usd"] < 0

    # 3. Healthy remaining demand -> profitable
    ev_ok = dp.evaluate_flight_profitability(
        seats_yjf=(400, 50, 20), remaining_yjf=(500, 80, 40), tickets_yjf=(3000, 6000, 9000),
        distance_km=10000.0, fuel_lbs_per_km=21.5, fuel_price_per_1000=800.0, co2_price_per_1000=150.0,
    )
    assert ev_ok["profitable"] is True
    assert ev_ok["expected_profit_usd"] > 500_000

    # 4. Higher min_profit_usd threshold rejects borderline flight
    ev_thresh = dp.evaluate_flight_profitability(
        seats_yjf=(400, 50, 20), remaining_yjf=(500, 80, 40), tickets_yjf=(3000, 6000, 9000),
        distance_km=10000.0, fuel_lbs_per_km=21.5, fuel_price_per_1000=800.0, co2_price_per_1000=150.0,
        min_profit_usd=5_000_000,
    )
    assert ev_thresh["profitable"] is False

    # 5. End-to-end evaluate_ready_departures + selective_depart extra_blocked integration
    monkeypatch.setattr(dp, "load_market", lambda: [{"name": "A380-800", "fuel": 21.5}])
    fake_bot = SimpleNamespace(
        config=SimpleNamespace(get_int=lambda sec, k, d=0: 0),
        fuel_cost_basis=lambda: 800.0,
        co2_cost_basis=lambda: 150.0,
        load_factor=lambda: 0.85,
        driver=SimpleNamespace(
            execute_async_script=lambda script, ids: [
                {"aircraft_id": "101", "ok": True, "seats": [400, 50, 20], "remaining": [0, 0, 0],
                 "tickets": [3000, 6000, 9000], "distance_km": 10000},
                {"aircraft_id": "102", "ok": True, "seats": [400, 50, 20], "remaining": [600, 100, 50],
                 "tickets": [3000, 6000, 9000], "distance_km": 10000},
            ]
        ),
    )
    now = time.time()
    fake_registry = SimpleNamespace(
        snapshot=lambda allow_duplicates=True: {
            "current_relations": [
                {"aircraft_id": "101", "registration": "PP-DRY", "model": "A380-800", "route_key": "DXB-KMG",
                 "origin": {"code": "DXB"}, "destination": {"code": "KMG"}, "source": "game", "game_verified_at": now},
                {"aircraft_id": "102", "registration": "PP-PROFIT", "model": "A380-800", "route_key": "DXB-LAX",
                 "origin": {"code": "DXB"}, "destination": {"code": "LAX"}, "source": "game", "game_verified_at": now},
            ],
            "relations": [],
            "duplicate_routes": 0,
        }
    )
    prof = dp.evaluate_ready_departures(fake_bot, fake_registry, landed_ids=["101", "102"], data_dir=tmp_path)
    assert prof["checked_count"] == 2
    assert prof["approved_count"] == 1
    assert prof["blocked_count"] == 1
    assert "101" in prof["blocked_ids"]
    assert "102" not in prof["blocked_ids"]

    # Verify selective_depart.plan_dispatch honors _extra_blocked
    snap = {
        "relations": fake_registry.snapshot()["current_relations"],
        "_extra_blocked": prof["blocked_ids"],
    }
    decs = {d.aircraft_id: d for d in sd.plan_dispatch(["101", "102"], snap)}
    assert decs["101"].approved is False and decs["101"].reason == "demanda_esgotada"
    assert decs["102"].approved is True and decs["102"].reason == "aprovada"
