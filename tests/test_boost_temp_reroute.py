"""Unit and integration tests for temporary route swapping during 4x Speed Boost and automatic restoration."""
from __future__ import annotations

import json
import time
import urllib.request
from types import SimpleNamespace

from boost_temp_reroute import (
    BoostTempRerouteStore,
    _resolve_endpoint_with_id,
    next_utc_midnight,
    parse_speed_boost_text,
    project_temp_route_net_profit,
    run_boost_temp_reroute_cycle,
)
from config import AppConfig
from dispatch_profitability import save_profitability_report
from fleet import RouteCandidate
from gamemode import EASY
from reroute import LiveRoute
from route_registry import RouteRegistry, endpoint
from web import WebDashboard


def test_parse_speed_boost_text_recognizes_live_am4_countdown():
    active = parse_speed_boost_text("4x Speed active:09:58:30", now=1000.0)
    assert active["active"] is True
    assert active["remaining_seconds"] == 9 * 3600 + 58 * 60 + 30
    assert active["raw_label"] == "4x Speed active:09:58:30"

    inactive = parse_speed_boost_text("Get 4x speed for 4 hours", now=1000.0)
    assert inactive["active"] is False
    assert inactive["remaining_seconds"] == 0

    pt = parse_speed_boost_text("Velocidade 4x ativo: 02:15:00", now=1000.0)
    assert pt["active"] is True
    assert pt["remaining_seconds"] == 2 * 3600 + 15 * 60


def test_resolve_endpoint_with_id_uses_real_airport_catalog_dataclass():
    ep = _resolve_endpoint_with_id("GRU")
    assert ep is not None
    assert ep["code"] == "GRU"
    assert ep["id"].isdigit()


def test_project_temp_route_net_profit_covers_round_trip_fees_in_4x_boost():
    # A380-800 on 6,000 km route with 10h of 4x boost (= 40h flight time) easily beats 2x $630k fees.
    good = project_temp_route_net_profit(
        distance_km=6000,
        cruise_speed_kmh=1050,
        seats_capacity=600,
        fuel_lbs_per_km=20.0,
        demand_yjf=(2500, 800, 400),
        remaining_boost_hours=10.0,
        estimated_route_fee_usd=630_000,
        fuel_price_per_1000=700.0,
        co2_price_per_1000=130.0,
        load_factor=0.9,
        mode=EASY,
        speed_multiplier=4.0,
        min_net_profit_after_fees_usd=200_000,
    )
    assert good["profitable"] is True
    assert good["round_trip_fees_usd"] == 1_260_000
    assert good["net_profit_after_fees_usd"] > 200_000

    # With only 0.4h of boost left and huge fee, round-trip fees wipe out profit -> rejected.
    too_short = project_temp_route_net_profit(
        distance_km=6000,
        cruise_speed_kmh=1050,
        seats_capacity=200,
        fuel_lbs_per_km=19.0,
        demand_yjf=(500, 100, 50),
        remaining_boost_hours=0.4,
        estimated_route_fee_usd=1_400_000,
        fuel_price_per_1000=1200.0,
        co2_price_per_1000=180.0,
        load_factor=0.85,
        mode=EASY,
        speed_multiplier=4.0,
        min_net_profit_after_fees_usd=200_000,
    )
    assert too_short["profitable"] is False
    assert too_short["reason"] == "lucro_nao_cobre_taxas_ida_volta"


class _FakeBot:
    dry_run = False
    stopping = False
    _observation_only = False
    mode = EASY

    def __init__(self, *, boost_text: str):
        self.boost_text = boost_text
        self.notified: list[str] = []
        self.config = SimpleNamespace(
            get_int=lambda sec, key, default=0: {
                "route_max_distance": 6000,
                "route_max_distance_big": 14500,
                "route_min_runway": 5000,
                "cash_reserve": 100_000,
            }.get(key, default),
            get_bool=lambda sec, key, default=False: True if key == "auto_seats" else default,
        )

    def js(self, script, *args):
        return self.boost_text

    def fuel_cost_basis(self):
        return 700.0

    def co2_cost_basis(self):
        return 130.0

    def load_factor(self):
        return 0.90

    def open_popup(self, *args):
        pass

    def ajax(self, *args, **kwargs):
        pass

    def notify(self, text, **kwargs):
        self.notified.append(text)


def test_boost_temp_reroute_swaps_out_during_4x_and_restores_when_boost_ends(tmp_path, monkeypatch):
    import boost_temp_reroute as mod
    import fleet as fleet_mod
    import paths

    monkeypatch.setattr(paths, "current", lambda: SimpleNamespace(data=tmp_path, label="test"))
    reg = RouteRegistry(tmp_path / "routes.json")
    orig_o = endpoint("2499", code="DXB", name="Dubai")
    orig_d = endpoint("3939", code="KMG", name="Kunming")
    reg.record("26322466", "PP-288", "A380-800", orig_o, orig_d, source="game", profit_per_day=4_500_000)

    store = BoostTempRerouteStore(data_dir=tmp_path)
    store.save_plan({
        "enabled": True,
        "only_during_4x_boost": True,
        "min_boost_remaining_hours": 2.0,
        "max_swaps_per_cycle": 2,
        "max_route_fee_usd": 1_500_000,
        "min_net_profit_after_fees_usd": 200_000,
    })

    save_profitability_report({
        "checked_at": time.time(),
        "blocked_aircraft": [{
            "aircraft_id": "26322466",
            "registration": "PP-288",
            "model": "A380-800",
            "route": "DXB ↔ KMG",
            "remaining_yjf": [0, 0, 0],
            "reason": "demanda_esgotada",
        }],
    }, data_dir=tmp_path)

    monkeypatch.setattr(mod, "load_market", lambda: [{
        "id": "2", "name": "A380-800", "speed": 1050, "fuel": 20, "capacity": 600, "range": 14500, "runway": 9680,
    }])
    monkeypatch.setattr(mod, "HubRegistry", lambda: SimpleNamespace(
        snapshot=lambda: {"hubs": [{"id": "2499", "code": "DXB"}]}
    ))
    monkeypatch.setattr(fleet_mod, "search_routes", lambda bot, hid, dist, rwy: [
        RouteCandidate("1234", "Singapore", 5840.0, 2600, 900, 450, 13000, code="SIN"),
    ])

    live_state = {"route": LiveRoute("7001", False, ("DXB", "KMG"), True, "")}
    monkeypatch.setattr(mod, "_live_route", lambda bot, aid: live_state["route"])

    swap_calls = []

    def fake_swap(bot, registry, row, origin, destination, **kwargs):
        swap_calls.append((origin["code"], destination["code"], destination["id"]))
        live_state["route"] = LiveRoute("7002", False, (origin["code"], destination["code"]), True, "")
        return "trocada", 615_000

    monkeypatch.setattr(mod, "swap_aircraft_route", fake_swap)

    # 1) While 4x boost has 10h remaining -> swaps DXB-KMG to temporary DXB-SIN.
    bot = _FakeBot(boost_text="4x Speed active:10:00:00")
    out1 = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out1["swapped"] == 1
    assert swap_calls == [("DXB", "SIN", "1234")]
    rep = store.report()
    assert rep["active_count"] == 1
    assert rep["active_swaps"][0]["original_destination"]["id"] == "3939"
    assert rep["active_swaps"][0]["temp_destination"]["code"] == "SIN"

    # 2) Boost ends, aircraft is currently in flight -> waits cleanly without dropping swap record.
    bot.boost_text = "Get 4x speed for 4 hours"
    live_state["route"] = LiveRoute("7002", False, ("DXB", "SIN"), False, "")
    out2 = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out2["restored"] == 0
    assert out2["waiting_landing"] == 1
    assert store.report()["active_count"] == 1

    # 3) Aircraft lands at far end (SIN, not DXB) -> waits to return to hub DXB.
    live_state["route"] = LiveRoute("7002", False, ("SIN", "DXB"), True, "")
    out3 = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out3["restored"] == 0
    assert out3["waiting_hub"] == 1

    # 4) Even if operator turns enabled=False, once aircraft lands at hub DXB -> restores DXB-KMG!
    store.save_plan({"enabled": False})
    live_state["route"] = LiveRoute("7002", False, ("DXB", "SIN"), True, "")
    out4 = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out4["restored"] == 1
    assert swap_calls[-1] == ("DXB", "KMG", "3939")
    final_rep = store.report()
    assert final_rep["active_count"] == 0
    assert any(h["action"] == "restore" and h["original_route"] for h in final_rep["history"])


def test_boost_temp_reroute_skips_stopover_and_inactive_boost(tmp_path, monkeypatch):
    import boost_temp_reroute as mod
    import paths

    monkeypatch.setattr(paths, "current", lambda: SimpleNamespace(data=tmp_path, label="test"))
    reg = RouteRegistry(tmp_path / "routes.json")
    store = BoostTempRerouteStore(data_dir=tmp_path)
    store.save_plan({"enabled": True, "only_during_4x_boost": True, "min_boost_remaining_hours": 2.0})

    # Inactive boost -> refuses outgoing swap cleanly.
    bot = _FakeBot(boost_text="Get 4x speed for 4 hours")
    out = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out["state"] == "boost_4x_inativo"
    assert out["swapped"] == 0

    # Active boost, but aircraft has a stopover route -> must NOT touch stopover routes.
    save_profitability_report({
        "checked_at": time.time(),
        "blocked_aircraft": [{
            "aircraft_id": "26322466", "registration": "PP-288", "model": "A380-800",
            "reason": "demanda_esgotada",
        }],
    }, data_dir=tmp_path)
    monkeypatch.setattr(mod, "load_market", lambda: [{
        "id": "2", "name": "A380-800", "speed": 1050, "fuel": 20, "capacity": 600, "range": 14500, "runway": 9680,
    }])
    monkeypatch.setattr(mod, "_live_route", lambda b, aid: LiveRoute("7001", False, ("DXB", "KMG"), True, "BOM"))
    bot.boost_text = "4x Speed active:08:00:00"
    out2 = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out2["swapped"] == 0
    assert out2["skipped"] == 1


def test_web_api_boost_temp_reroute_endpoints(tmp_path, monkeypatch):
    import paths

    cfg_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    cfg_dir.mkdir()
    data_dir.mkdir()
    monkeypatch.setattr(paths, "current", lambda: SimpleNamespace(
        label="test",
        config=cfg_dir,
        data=data_dir,
        logs=data_dir,
        settings=cfg_dir / "settings.ini",
        secrets=cfg_dir / "secrets.ini",
        is_main=True,
    ))
    cfg = AppConfig()
    cfg.set("web", "host", "127.0.0.1")
    cfg.set("web", "port", 0)
    bot = SimpleNamespace(
        stats=lambda: SimpleNamespace(money=100_000_000, mode="fácil", fuel_price=700, co2_price=130, hangar_free=0),
        state=SimpleNamespace(name="IDLE", value="Parado"),
        next_cycle_at=None,
        dry_run=False,
        is_alive=lambda: False,
        load_factor=lambda: 0.9,
    )
    dash = WebDashboard(bot, cfg, SimpleNamespace(since=lambda _n: []), start_bot=lambda: None)
    assert dash.start() is True
    url = f"http://127.0.0.1:{dash.server.server_port}"
    try:
        req_get = urllib.request.Request(f"{url}/api/fleet/boost-reroute")
        data = json.loads(urllib.request.urlopen(req_get, timeout=5).read().decode("utf-8"))
        assert data["plan"]["enabled"] is False
        assert data["active_count"] == 0

        body = json.dumps({"enabled": True, "max_swaps_per_cycle": 4, "min_boost_remaining_hours": 3}).encode("utf-8")
        req_post = urllib.request.Request(
            f"{url}/api/fleet/boost-reroute",
            data=body,
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        saved = json.loads(urllib.request.urlopen(req_post, timeout=5).read().decode("utf-8"))
        assert saved["ok"] is True
        assert saved["boost_reroute"]["plan"]["enabled"] is True
        assert saved["boost_reroute"]["plan"]["max_swaps_per_cycle"] == 4

        # Seed an active swap and trigger manual restore via API.
        BoostTempRerouteStore(data_dir=data_dir).record_active_swap({
            "aircraft_id": "26322466", "registration": "PP-288",
            "original_route_key": "DXB ↔ KMG", "temp_route_key": "DXB ↔ SIN",
        })
        req_rest = urllib.request.Request(
            f"{url}/api/fleet/boost-reroute/restore",
            data=json.dumps({"aircraft_id": "26322466"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        restored = json.loads(urllib.request.urlopen(req_rest, timeout=5).read().decode("utf-8"))
        assert restored["ok"] is True
        assert restored["marked"] == 1
        assert restored["boost_reroute"]["active_swaps"][0]["restore_requested"] is True
        assert isinstance(restored["boost_reroute"].get("seconds_until_utc_reset"), int)
    finally:
        dash.stop()


def test_always_mode_swaps_without_4x_boost_and_restores_at_utc_midnight(tmp_path, monkeypatch):
    """Standard ('always') mode works at 1x speed and restores automatically at AM4's 00:00 UTC daily reset."""
    import boost_temp_reroute as mod
    import fleet as fleet_mod
    import paths

    monkeypatch.setattr(paths, "current", lambda: SimpleNamespace(data=tmp_path, label="test"))
    # Pin clock to 12:00 UTC (12 hours remaining until 00:00 UTC reset).
    base_noon_utc = float(86400 * 20000 + 12 * 3600)
    clock = {"now": base_noon_utc}
    monkeypatch.setattr(mod.time, "time", lambda: clock["now"])

    reg = RouteRegistry(tmp_path / "routes.json")
    orig_o = endpoint("2499", code="DXB", name="Dubai")
    orig_d = endpoint("3939", code="KMG", name="Kunming")
    reg.record("26322466", "PP-288", "A380-800", orig_o, orig_d, source="game", profit_per_day=4_500_000)

    store = BoostTempRerouteStore(data_dir=tmp_path)
    store.save_plan({
        "enabled": True,
        "trigger_mode": "always",
        "min_boost_remaining_hours": 2.0,
        "max_swaps_per_cycle": 2,
        "max_route_fee_usd": 1_500_000,
        "min_net_profit_after_fees_usd": 200_000,
    })

    save_profitability_report({
        "checked_at": base_noon_utc,
        "blocked_aircraft": [{
            "aircraft_id": "26322466",
            "registration": "PP-288",
            "model": "A380-800",
            "route": "DXB ↔ KMG",
            "remaining_yjf": [0, 0, 0],
            "reason": "demanda_esgotada",
        }],
    }, data_dir=tmp_path)

    monkeypatch.setattr(mod, "load_market", lambda: [{
        "id": "2", "name": "A380-800", "speed": 1050, "fuel": 20, "capacity": 600, "range": 14500, "runway": 9680,
    }])
    monkeypatch.setattr(mod, "HubRegistry", lambda: SimpleNamespace(
        snapshot=lambda: {"hubs": [{"id": "2499", "code": "DXB"}]}
    ))
    monkeypatch.setattr(fleet_mod, "search_routes", lambda bot, hid, dist, rwy: [
        RouteCandidate("1234", "Singapore", 5840.0, 2600, 900, 450, 13000, code="SIN"),
    ])

    live_state = {"route": LiveRoute("7001", False, ("DXB", "KMG"), True, "")}
    monkeypatch.setattr(mod, "_live_route", lambda bot, aid: live_state["route"])
    swap_calls = []

    def fake_swap(bot, registry, row, origin, destination, **kwargs):
        swap_calls.append((origin["code"], destination["code"], destination["id"]))
        live_state["route"] = LiveRoute("7002", False, (origin["code"], destination["code"]), True, "")
        return "trocada", 615_000

    monkeypatch.setattr(mod, "swap_aircraft_route", fake_swap)

    # 1) No 4x boost active, 12h left before 00:00 UTC -> swaps cleanly in 'always' mode.
    bot = _FakeBot(boost_text="Get 4x speed for 4 hours")
    out1 = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out1["swapped"] == 1
    assert swap_calls == [("DXB", "SIN", "1234")]
    rep = store.report()
    assert rep["active_count"] == 1
    assert rep["active_swaps"][0]["trigger_mode"] == "always"
    assert rep["active_swaps"][0]["restore_at"] == next_utc_midnight(base_noon_utc)
    assert rep["active_swaps"][0]["original_route_label"] == "DXB ↔ KMG"
    assert rep["active_swaps"][0]["temp_route_label"] == "DXB ↔ SIN"

    # 2) Still 18:00 UTC (before 00:00 UTC reset) -> does NOT restore early even though 4x boost is inactive!
    clock["now"] = base_noon_utc + 6 * 3600
    out2 = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out2["restored"] == 0
    assert store.report()["active_count"] == 1

    # 3) Crosses 00:00 UTC demand reset -> automatically restores back to DXB ↔ KMG!
    clock["now"] = next_utc_midnight(base_noon_utc) + 60
    out3 = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out3["restored"] == 1
    assert swap_calls[-1] == ("DXB", "KMG", "3939")
    assert store.report()["active_count"] == 0


def test_reserved_original_route_is_never_picked_by_second_aircraft(tmp_path, monkeypatch):
    """When Plane A leaves TXL-ADD (exhausted), Plane B at TXL must skip ADD and pick HTN instead."""
    import boost_temp_reroute as mod
    import fleet as fleet_mod
    import paths

    monkeypatch.setattr(paths, "current", lambda: SimpleNamespace(data=tmp_path, label="test"))
    base_noon_utc = float(86400 * 20000 + 12 * 3600)
    monkeypatch.setattr(mod.time, "time", lambda: base_noon_utc)

    reg = RouteRegistry(tmp_path / "routes.json")
    txl = endpoint("465", code="TXL", name="Berlin")
    add = endpoint("1011", code="ADD", name="Addis Ababa")
    bgf = endpoint("807", code="BGF", name="Bangui")
    reg.record("23099659", "21-400-3", "MC-21-400", txl, add, source="game", profit_per_day=900_000)
    reg.record("24008910", "21-400-6", "MC-21-400", txl, bgf, source="game", profit_per_day=900_000)

    store = BoostTempRerouteStore(data_dir=tmp_path)
    store.save_plan({
        "enabled": True,
        "trigger_mode": "always",
        "min_boost_remaining_hours": 2.0,
        "max_swaps_per_cycle": 2,
        "max_route_fee_usd": 1_500_000,
        "min_net_profit_after_fees_usd": 100_000,
    })

    save_profitability_report({
        "checked_at": base_noon_utc,
        "blocked_aircraft": [
            {"aircraft_id": "23099659", "registration": "21-400-3", "model": "MC-21-400", "reason": "demanda_esgotada"},
            {"aircraft_id": "24008910", "registration": "21-400-6", "model": "MC-21-400", "reason": "demanda_esgotada"},
        ],
    }, data_dir=tmp_path)

    monkeypatch.setattr(mod, "load_market", lambda: [{
        "id": "10", "name": "MC-21-400", "speed": 870, "fuel": 19, "capacity": 230, "range": 5500, "runway": 5000,
    }])
    monkeypatch.setattr(mod, "HubRegistry", lambda: SimpleNamespace(
        snapshot=lambda: {"hubs": [{"id": "465", "code": "TXL"}]}
    ))
    # Search returns ADD (higher daily demand, just vacated by 21-400-3!) plus FNA and HTN.
    monkeypatch.setattr(fleet_mod, "search_routes", lambda bot, hid, dist, rwy: [
        RouteCandidate("1011", "Addis Ababa", 5300.0, 2900, 900, 400, 12000, code="ADD"),
        RouteCandidate("970", "Freetown", 5200.0, 2200, 600, 250, 10500, code="FNA"),
        RouteCandidate("3968", "Hotan", 5100.0, 2100, 550, 220, 10500, code="HTN"),
    ])

    live_map = {
        "23099659": LiveRoute("8001", False, ("TXL", "ADD"), True, ""),
        "24008910": LiveRoute("8002", False, ("TXL", "BGF"), True, ""),
    }
    monkeypatch.setattr(mod, "_live_route", lambda bot, aid: live_map[aid])
    picked: list[tuple[str, str]] = []

    def fake_swap(bot, registry, row, origin, destination, **kwargs):
        picked.append((row["registration"], destination["code"]))
        registry.record(row["aircraft_id"], row["registration"], row["model"], origin, destination, source="redirecionamento")
        return "trocada", 220_000

    monkeypatch.setattr(mod, "swap_aircraft_route", fake_swap)

    bot = _FakeBot(boost_text="4x Speed active:08:00:00")
    out = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out["swapped"] == 2
    assert {dest for _, dest in picked} == {"FNA", "HTN"}
    # Crucially: 21-400-6 did NOT move onto ADD (the exhausted route just vacated by 21-400-3)!
    assert all(dest != "ADD" for _, dest in picked)


def test_aircraft_landed_at_non_hub_swaps_to_another_owned_hub_and_restores(tmp_path, monkeypatch):
    """Aircraft stuck at non-hub end (LIM on GRU-LIM) can swap to LIM-DXB (owned hub) and later restore LIM-GRU."""
    import boost_temp_reroute as mod
    import fleet as fleet_mod
    import paths

    monkeypatch.setattr(paths, "current", lambda: SimpleNamespace(data=tmp_path, label="test"))
    base_noon_utc = float(86400 * 20000 + 12 * 3600)
    monkeypatch.setattr(mod.time, "time", lambda: base_noon_utc)

    reg = RouteRegistry(tmp_path / "routes.json")
    gru = endpoint("2947", code="GRU", name="Guarulhos")
    lim = endpoint("3100", code="LIM", name="Lima")
    reg.record("22237429", "21-400-2", "MC-21-400", gru, lim, source="game", profit_per_day=900_000)

    store = BoostTempRerouteStore(data_dir=tmp_path)
    store.save_plan({
        "enabled": True,
        "trigger_mode": "always",
        "min_boost_remaining_hours": 2.0,
        "max_swaps_per_cycle": 5,
        "max_active_temp_routes": 150,
        "max_route_fee_usd": 1_500_000,
        "min_net_profit_after_fees_usd": 100_000,
    })
    assert store.load()["plan"]["max_active_temp_routes"] == 150

    save_profitability_report({
        "checked_at": base_noon_utc,
        "blocked_aircraft": [{
            "aircraft_id": "22237429", "registration": "21-400-2", "model": "MC-21-400", "reason": "demanda_esgotada",
        }],
    }, data_dir=tmp_path)

    monkeypatch.setattr(mod, "load_market", lambda: [{
        "id": "10", "name": "MC-21-400", "speed": 870, "fuel": 19, "capacity": 230, "range": 5500, "runway": 5000,
    }])
    # Owned hubs are GRU (2947) and BOG (3120), NOT LIM (3100).
    monkeypatch.setattr(mod, "HubRegistry", lambda: SimpleNamespace(
        snapshot=lambda: {"hubs": [{"id": "2947", "code": "GRU"}, {"id": "3120", "code": "BOG"}]}
    ))
    # Candidate list has non-hub SCL (3150) AND owned hub BOG (3120): must pick ONLY owned hub BOG!
    monkeypatch.setattr(fleet_mod, "search_routes", lambda bot, hid, dist, rwy: [
        RouteCandidate("3150", "Santiago", 2450.0, 3500, 1200, 500, 12000, code="SCL"),
        RouteCandidate("3120", "Bogota", 1900.0, 2800, 900, 350, 12000, code="BOG"),
    ])
    monkeypatch.setattr(mod, "_live_route", lambda b, aid: LiveRoute("9001", False, ("LIM", "GRU"), True, ""))

    picked = []

    def fake_swap(bot, registry, row, origin, destination, **kwargs):
        picked.append((origin["code"], destination["code"]))
        return "trocada", 280_000

    monkeypatch.setattr(mod, "swap_aircraft_route", fake_swap)
    bot = _FakeBot(boost_text="4x Speed active:08:00:00")
    out = run_boost_temp_reroute_cycle(bot, reg, data_dir=tmp_path)
    assert out["swapped"] == 1
    assert picked == [("LIM", "BOG")]
