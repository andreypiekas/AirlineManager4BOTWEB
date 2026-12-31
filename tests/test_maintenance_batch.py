"""Unit and integration tests for synchronized bulk maintenance & A-check waves."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

import paths
from config import AppConfig
from maintenance import Aircraft
from maintenance_batch import (
    MaintenanceBatchStore,
    execute_maintenance_wave,
    maybe_trigger_auto_wave,
)


@pytest.fixture
def isolated_profile(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(paths, "PROFILES_DIR", tmp_path)
    prof = paths.Profile("mbtest")
    prof.data.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(paths, "current", lambda: prof)
    return prof


def _make_cfg(**overrides) -> AppConfig:
    cfg = AppConfig()
    cfg.set("settings", "repair_wear_pct", str(overrides.get("repair_wear_pct", 50)))
    cfg.set("settings", "check_hours_min", str(overrides.get("check_hours_min", 10)))
    cfg.set("options", "auto_repair", "on")
    cfg.set("options", "auto_check", "on")
    return cfg


def _make_bot(cfg: AppConfig, *, notifications: list[str] | None = None):
    sent = notifications if notifications is not None else []
    return SimpleNamespace(
        config=cfg,
        stopping=False,
        dry_run=False,
        notify=lambda msg, **kw: sent.append(msg) or True,
    )


def test_wave_both_all_multi_cycle_no_double_charge_and_auto_release(isolated_profile):
    """Mode='both', scope='all' schedules A-check once (skipping redundant repair), waits for away planes, then completes."""
    store = MaintenanceBatchStore()
    cfg = _make_cfg()
    notified: list[str] = []
    bot = _make_bot(cfg, notifications=notified)

    wave = store.start_wave(mode="both", scope="all", hold_departures=True, max_hold_minutes=120, now=1000.0)
    assert wave["status"] == "queued"
    assert store.active_departure_hold(now=1005.0) is not None

    calls: list[tuple[str, str]] = []

    def fake_plan(_bot, ac: Aircraft, kind: str):
        calls.append((ac.id, kind))
        return True, (5_000_000 if kind == "check" else 200_000), "ok"

    # Cycle 1: ac 101 & 102 at base, ac 103 away from base
    fleet_c1 = [
        Aircraft("101", "PP-101", "A380-800", wear=35.0, hours_to_check=220, at_base=True),
        Aircraft("102", "PP-102", "A380-800", wear=62.0, hours_to_check=4, at_base=True),
        Aircraft("103", "PP-103", "MC-21-400", wear=18.0, hours_to_check=90, at_base=False),
    ]
    res1 = execute_maintenance_wave(bot, fleet_c1, store=store, plan_fn=fake_plan, now=1060.0)
    assert res1["status"] == "waiting_for_base"
    # Only A-check called for 101 & 102 (no redundant repair since A-check resets wear in AM4!)
    assert calls == [("102", "check"), ("101", "check")]
    assert res1["pending_away_ids"] == ["103"]
    assert res1["checked_count"] == 2
    assert res1["total_cost_usd"] == 10_000_000
    assert store.active_departure_hold(now=1100.0)["pending_away_ids"] == ["103"]

    # Cycle 2: 103 returns to base; 101 & 102 must NOT be re-scheduled!
    fleet_c2 = [
        Aircraft("101", "PP-101", "A380-800", wear=0.0, hours_to_check=450, at_base=True),
        Aircraft("102", "PP-102", "A380-800", wear=0.0, hours_to_check=450, at_base=True),
        Aircraft("103", "PP-103", "MC-21-400", wear=19.0, hours_to_check=88, at_base=True),
    ]
    res2 = execute_maintenance_wave(bot, fleet_c2, store=store, plan_fn=fake_plan, now=1600.0)
    assert res2["status"] == "completed"
    assert calls == [("102", "check"), ("101", "check"), ("103", "check")]
    assert res2["checked_count"] == 3
    assert res2["total_cost_usd"] == 15_000_000
    assert store.active_wave() is None
    assert store.active_departure_hold(now=1610.0) is None
    assert len(store.report()["history"]) == 1
    assert any("concluída" in m.lower() for m in notified)


def test_wave_thresholds_splits_check_and_repair_and_timeout_releases(isolated_profile):
    """Thresholds scope only targets aircraft crossing wear/check limits, and safety timeout releases hold."""
    store = MaintenanceBatchStore()
    cfg = _make_cfg(repair_wear_pct=50, check_hours_min=10)
    bot = _make_bot(cfg)

    store.start_wave(mode="both", scope="thresholds", hold_departures=True, max_hold_minutes=60, now=1000.0)
    calls: list[tuple[str, str]] = []

    def fake_plan(_bot, ac: Aircraft, kind: str):
        calls.append((ac.id, kind))
        return True, (4_000_000 if kind == "check" else 300_000), "ok"

    fleet = [
        Aircraft("201", "PP-201", "A380-800", wear=55.0, hours_to_check=200, at_base=True),  # repair only
        Aircraft("202", "PP-202", "A380-800", wear=58.0, hours_to_check=5, at_base=True),    # check only (resets wear)
        Aircraft("203", "PP-203", "A380-800", wear=12.0, hours_to_check=300, at_base=True),  # healthy -> ignored
        Aircraft("204", "PP-204", "A380-800", wear=60.0, hours_to_check=250, at_base=False), # away from base
    ]
    res1 = execute_maintenance_wave(bot, fleet, store=store, plan_fn=fake_plan, now=1100.0)
    assert calls == [("202", "check"), ("201", "repair")]
    assert res1["status"] == "waiting_for_base"
    assert res1["pending_away_ids"] == ["204"]

    # Past 60 min timeout: wave completes and releases departure hold even though 204 is still away
    res2 = execute_maintenance_wave(bot, fleet, store=store, plan_fn=fake_plan, now=1000.0 + 3700.0)
    assert res2["status"] == "completed"
    assert res2["timeout_reached"] is True
    assert store.active_wave() is None
    assert store.active_departure_hold(now=1000.0 + 3710.0) is None


def test_auto_wave_suppresses_scattered_and_triggers_on_count_or_critical(isolated_profile):
    """Auto wave suppresses 1-by-1 maintenance below min_aircraft, triggers on count or critical wear/check."""
    store = MaintenanceBatchStore()
    store.save_plan({
        "auto_wave_enabled": True,
        "auto_wave_mode": "both",
        "auto_wave_scope": "thresholds",
        "auto_wave_min_aircraft": 3,
        "suppress_scattered": True,
        "auto_wave_hold_departures": True,
    })
    assert store.should_suppress_scattered() is True

    cfg = _make_cfg(repair_wear_pct=50, check_hours_min=10)
    bot = _make_bot(cfg)

    # 2 aircraft above threshold (not critical) -> below min 3 -> no wave yet
    fleet_small = [
        Aircraft("301", "PP-301", "A380-800", wear=52.0, hours_to_check=100, at_base=True),
        Aircraft("302", "PP-302", "A380-800", wear=20.0, hours_to_check=8, at_base=True),
        Aircraft("303", "PP-303", "A380-800", wear=10.0, hours_to_check=200, at_base=True),
    ]
    assert maybe_trigger_auto_wave(bot, fleet_small, store=store, now=2000.0) is None
    assert store.has_active_wave() is False

    # Critical A-check overdue (<= 0h) triggers immediately even with < 3 due aircraft
    fleet_crit = [
        Aircraft("301", "PP-301", "A380-800", wear=10.0, hours_to_check=-1, at_base=True),
        Aircraft("302", "PP-302", "A380-800", wear=10.0, hours_to_check=200, at_base=True),
    ]
    wave = maybe_trigger_auto_wave(bot, fleet_crit, store=store, now=2100.0)
    assert wave is not None and wave["source"] == "auto" and wave["hold_departures"] is True


def test_depart_all_holds_during_parada_geral_and_only_returns_outstation_targets(isolated_profile, monkeypatch):
    """During Parada Geral, _depart_all holds all planes when targets are inflight, and only dispatches away targets when landed."""
    import bot as bot_mod

    store = MaintenanceBatchStore()
    wave = store.start_wave(mode="repair", scope="all", hold_departures=True, max_hold_minutes=120)
    wave["pending_away_ids"] = ["900"]
    wave["status"] = "waiting_for_base"
    store.update_wave(wave)

    cfg = _make_cfg()
    cfg.set("options", "dry_run", "off")
    b = bot_mod.Bot.__new__(bot_mod.Bot)
    b.config = cfg
    b._last_depart_remaining_landed = 0
    b.open_popup = lambda *a, **kw: None
    b.close_popup = lambda *a, **kw: None

    monkeypatch.setattr(bot_mod, "audit_active", lambda _b: False)
    monkeypatch.setattr(bot_mod, "has_pending_reroute", lambda: False)

    dispatched: list[dict] = []
    monkeypatch.setattr(
        bot_mod,
        "selective_dispatch",
        lambda _b, _reg, extra_blocked=None: dispatched.append(dict(extra_blocked or {})),
    )

    # Case 1: Only non-pending plane 901 is landed -> HOLD ALL departures (no selective_dispatch)
    b.js = lambda _script: [{"id": "901", "native_actions": []}]
    b._depart_all()
    assert dispatched == []

    # Case 2: Outstation target 900 AND healthy 901 are landed -> dispatch ONLY 900 (block 901!)
    b.js = lambda _script: [
        {"id": "900", "native_actions": []},
        {"id": "901", "native_actions": []},
    ]
    b._depart_all()
    assert dispatched == [{"901": "parada_geral_manutencao"}]


def test_web_api_maintenance_batch_lifecycle_and_csrf(isolated_profile):
    """WebDashboard exposes GET/POST /api/fleet/maintenance-batch, /start, and /cancel with CSRF checks."""
    from web import WebDashboard

    cfg = _make_cfg()
    cfg.set("web", "port", "0")
    cfg.set("web", "host", "127.0.0.1")
    cfg.set("web", "token", "")
    cfg.save()

    woke = {"count": 0}
    dummy_bot = SimpleNamespace(
        config=cfg,
        state=SimpleNamespace(value="Em execução"),
        is_alive=lambda: True,
        start=lambda: None,
        run_now=lambda: woke.__setitem__("count", woke["count"] + 1),
        recent_fleet=lambda max_age=3600: [
            Aircraft("1", "PP-1", "A380-800", wear=60.0, hours_to_check=5, at_base=True),
            Aircraft("2", "PP-2", "MC-21-400", wear=15.0, hours_to_check=200, at_base=False),
        ],
        stats=lambda: SimpleNamespace(money=500_000_000, fuel_price=800, co2_price=150, mode="easy"),
    )
    dash = WebDashboard(dummy_bot, cfg, SimpleNamespace(since=lambda n=0: [], last_id=0))
    assert dash.start() is True
    try:
        base = f"http://127.0.0.1:{dash.server.server_port}"

        with urllib.request.urlopen(f"{base}/api/fleet/maintenance-batch", timeout=5) as r:
            assert r.status == 200
            body = json.loads(r.read().decode("utf-8"))
            assert body["plan"]["auto_wave_enabled"] is False
            assert body["active_wave"] is None
            assert body["fleet_summary"]["fleet_total"] == 2
            assert body["fleet_summary"]["above_repair_threshold"] == 1
            assert body["fleet_summary"]["below_check_threshold"] == 1

        # Missing X-AM4 header -> 403
        req_no_csrf = urllib.request.Request(
            f"{base}/api/fleet/maintenance-batch/start",
            data=json.dumps({"mode": "both", "scope": "all"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req_no_csrf, timeout=5)
        assert exc.value.code == 403

        # Save automatic batch plan
        req_save = urllib.request.Request(
            f"{base}/api/fleet/maintenance-batch",
            data=json.dumps({
                "auto_wave_enabled": True,
                "auto_wave_mode": "both",
                "auto_wave_scope": "all",
                "auto_wave_min_aircraft": 12,
                "suppress_scattered": True,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        with urllib.request.urlopen(req_save, timeout=5) as r:
            saved = json.loads(r.read().decode("utf-8"))
            assert saved["ok"] is True
            assert saved["maintenance_batch"]["plan"]["auto_wave_enabled"] is True
            assert saved["maintenance_batch"]["plan"]["auto_wave_min_aircraft"] == 12

        # Start manual wave -> succeeds and wakes bot
        req_start = urllib.request.Request(
            f"{base}/api/fleet/maintenance-batch/start",
            data=json.dumps({"mode": "both", "scope": "all", "hold_departures": True}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        with urllib.request.urlopen(req_start, timeout=5) as r:
            started = json.loads(r.read().decode("utf-8"))
            assert started["ok"] is True
            assert started["wave"]["mode"] == "both"
            assert started["wave"]["scope"] == "all"
            assert woke["count"] == 1

        # Second start while active -> 400
        with pytest.raises(urllib.error.HTTPError) as exc2:
            urllib.request.urlopen(req_start, timeout=5)
        assert exc2.value.code == 400

        # Cancel active wave -> moves to history and wakes bot
        req_cancel = urllib.request.Request(
            f"{base}/api/fleet/maintenance-batch/cancel",
            data=b"{}",
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        with urllib.request.urlopen(req_cancel, timeout=5) as r:
            cancelled = json.loads(r.read().decode("utf-8"))
            assert cancelled["ok"] is True
            assert cancelled["maintenance_batch"]["active_wave"] is None
            assert len(cancelled["maintenance_batch"]["history"]) == 1
            assert cancelled["maintenance_batch"]["history"][0]["status"] == "cancelled"
            assert woke["count"] == 2
    finally:
        dash.stop()
