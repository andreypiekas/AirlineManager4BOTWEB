"""Unit tests for Staff Training Points observer, planner, cooldown control, and Web API."""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import staff_training as st  # noqa: E402
from web import WebDashboard  # noqa: E402


def _make_raw_snapshot(
    *,
    available_points: int = 27,
    hangar_level: str = "27/∞",
    hangar_countdown: str = "",
    hangar_has_button: bool = True,
    fuel_level: str = "10/∞",
    co2_level: str = "5/∞",
    cargo_locked: bool = True,
) -> dict:
    skills = {}
    for spec in st.TRAINING_SKILLS:
        sid = spec.skill_id
        if sid == "24":
            skills[sid] = {
                "level_text": hangar_level,
                "title": "Hangar Training",
                "desc": "Increases PAX hangar slots by 1",
                "has_button": hangar_has_button and not hangar_countdown,
                "button_disabled": False,
                "button_text": "Train (2)" if (hangar_has_button and not hangar_countdown) else "",
                "locked": False,
                "cooldown_text": hangar_countdown,
            }
        elif sid == "26":
            skills[sid] = {
                "level_text": fuel_level,
                "title": "Operations training",
                "desc": "Increase Fuel Capacity by 250,000 lbs",
                "has_button": True,
                "button_disabled": False,
                "button_text": "Train (2)",
                "locked": False,
                "cooldown_text": "",
            }
        elif sid == "27":
            skills[sid] = {
                "level_text": co2_level,
                "title": "Operations training",
                "desc": "Increase CO2 Capacity by 250,000 quotas",
                "has_button": True,
                "button_disabled": False,
                "button_text": "Train (1)",
                "locked": False,
                "cooldown_text": "",
            }
        elif sid in ("20", "21"):
            skills[sid] = {
                "level_text": f"0/{spec.max_level}",
                "title": spec.title,
                "desc": spec.description,
                "has_button": not cargo_locked,
                "button_disabled": cargo_locked,
                "button_text": "" if cargo_locked else "Train (1)",
                "locked": cargo_locked,
                "cooldown_text": "",
            }
        else:
            max_str = str(spec.max_level) if spec.max_level is not None else "∞"
            skills[sid] = {
                "level_text": f"{max_str}/{max_str}" if spec.max_level is not None else "0/∞",
                "title": spec.title,
                "desc": spec.description,
                "has_button": False,
                "button_disabled": True,
                "button_text": "",
                "locked": False,
                "cooldown_text": "",
            }
    return {
        "available_points": available_points,
        "global_countdown": hangar_countdown,
        "skills": skills,
    }


def test_catalog_contains_all_25_verified_skills_and_5_categories():
    assert len(st.TRAINING_CATEGORIES) == 5
    assert [c["id"] for c in st.TRAINING_CATEGORIES] == [
        "management", "operation", "events", "service", "cargo",
    ]
    assert len(st.TRAINING_SKILLS) == 25
    assert len(st.SKILLS_BY_ID) == 25
    expected_ids = {str(i) for i in range(1, 22)} | {"23", "24", "26", "27"}
    assert set(st.SKILLS_BY_ID.keys()) == expected_ids

    hangar = st.SKILLS_BY_ID["24"]
    assert hangar.category == "service"
    assert hangar.point_cost == 2
    assert hangar.max_level is None
    assert hangar.cooldown_hours == 24.0

    assert st.SKILLS_BY_ID["26"].point_cost == 2
    assert st.SKILLS_BY_ID["26"].max_level is None
    assert st.SKILLS_BY_ID["27"].point_cost == 1
    assert st.SKILLS_BY_ID["27"].max_level is None


def test_parsers_and_snapshot_normalization():
    assert st.parse_countdown_seconds("05:34:23") == 5 * 3600 + 34 * 60 + 23
    assert st.parse_countdown_seconds("23:59:59") == 86399
    assert st.parse_countdown_seconds("") == 0
    assert st.parse_countdown_seconds("invalid") == 0

    assert st.parse_level_text("27/∞") == (27, None)
    assert st.parse_level_text("5/5") == (5, 5)
    assert st.parse_level_text("12") == (12, None)
    assert st.parse_level_text("bad") == (None, None)

    assert st.parse_button_cost("Train (2)", 1) == 2
    assert st.parse_button_cost("Train", 2) == 2

    raw = _make_raw_snapshot(available_points=27, hangar_countdown="05:34:23")
    snap = st.normalize_training_snapshot(raw, now=1_000_000.0)
    assert snap is not None
    assert snap["available_points"] == 27
    assert len(snap["skills"]) == 25
    assert snap["skills"]["24"]["level"] == 27
    assert snap["skills"]["24"]["max_level"] is None
    assert snap["skills"]["24"]["cooldown_seconds"] == 5 * 3600 + 34 * 60 + 23
    assert snap["skills"]["24"]["next_available_at"] == 1_000_000.0 + 5 * 3600 + 34 * 60 + 23
    assert snap["skills"]["24"]["has_button"] is False
    assert snap["skills"]["1"]["maxed"] is True
    assert snap["skills"]["20"]["locked"] is True
    assert snap["skills"]["26"]["cost"] == 2
    assert st.normalize_training_snapshot({"available_points": -1, "skills": {}}) is None


def test_store_plan_validation_enforces_hangar_24h_cooldown_and_reindexes(tmp_path: Path):
    store = st.StaffTrainingStore(data_dir=tmp_path)
    default = store.load_plan()
    assert default["enabled"] is False
    assert default["targets"] == []

    saved = store.save_plan({
        "enabled": True,
        "min_points_reserve": 4,
        "max_spends_per_cycle": 2,
        "notify_telegram": True,
        "targets": [
            {"skill_id": "26", "enabled": True, "priority": 10, "target_level": 20, "cooldown_hours": 0},
            {"skill_id": "24", "enabled": True, "priority": 2, "target_level": None, "cooldown_hours": 1},
            {"skill_id": "24", "enabled": True, "priority": 99},  # duplicate ignored
            {"skill_id": "999", "enabled": True, "priority": 1},  # unknown ignored
        ],
    })
    assert saved["enabled"] is True
    assert saved["min_points_reserve"] == 4
    assert [t["skill_id"] for t in saved["targets"]] == ["24", "26"]
    assert [t["priority"] for t in saved["targets"]] == [1, 2]
    # Hangar minimum 24h cooldown is enforced even if payload sent 1h
    assert saved["targets"][0]["cooldown_hours"] == 24.0
    assert saved["targets"][1]["target_level"] == 20

    reloaded = store.load_plan()
    assert reloaded["targets"] == saved["targets"]

    with pytest.raises(ValueError):
        store.validate_plan({"min_points_reserve": -5})
    with pytest.raises(ValueError):
        store.validate_plan({"max_spends_per_cycle": 0})


def test_hangar_only_plan_respects_live_and_local_24h_cooldown_and_throttles_polling():
    now = 2_000_000.0
    plan = st.StaffTrainingStore.validate_plan({
        "enabled": True,
        "min_points_reserve": 0,
        "max_spends_per_cycle": 1,
        "targets": [{"skill_id": "24", "enabled": True, "priority": 1}],
    })

    # 1. Live game countdown active (05:34:23 left) -> blocked & polling throttled for 30 min
    snap_cd = st.normalize_training_snapshot(
        _make_raw_snapshot(available_points=27, hangar_countdown="05:34:23"),
        now=now,
    )
    state = {**snap_cd, "last_spent_at": {}}
    target, reason = st.select_next_training_target(plan, state, now=now + 60.0)
    assert target is None
    assert reason == "em_cooldown"
    assert st.should_poll_training_now(plan, state, now=now + 600.0) is False
    assert st.should_poll_training_now(plan, state, now=now + 1805.0) is True

    # 2. Local 24h cooldown active even if DOM button appears enabled
    snap_ready = st.normalize_training_snapshot(
        _make_raw_snapshot(available_points=27, hangar_countdown=""),
        now=now,
    )
    state_local_cd = {**snap_ready, "last_spent_at": {"24": now - 3600.0}}
    target, reason = st.select_next_training_target(plan, state_local_cd, now=now)
    assert target is None
    assert reason == "em_cooldown"

    # 3. Exactly after 24h expires -> immediately eligible and should_poll_training_now is True
    after_24h = now + 23 * 3600.0 + 1.0
    target, reason = st.select_next_training_target(plan, state_local_cd, now=after_24h)
    assert reason == "pronto"
    assert target is not None and target["skill_id"] == "24" and target["cost"] == 2
    assert st.should_poll_training_now(plan, state_local_cd, now=after_24h) is True


def test_priority_fallback_reserve_and_target_level():
    now = 3_000_000.0
    snap = st.normalize_training_snapshot(
        _make_raw_snapshot(
            available_points=5,
            hangar_countdown="02:00:00",
            fuel_level="10/∞",
            co2_level="5/∞",
        ),
        now=now,
    )
    state = {**snap, "last_spent_at": {}}

    # Priority #1 Hangar is on cooldown -> falls back to Priority #2 Fuel Capacity (cost 2)
    plan = st.StaffTrainingStore.validate_plan({
        "enabled": True,
        "min_points_reserve": 3,
        "targets": [
            {"skill_id": "24", "enabled": True, "priority": 1},
            {"skill_id": "26", "enabled": True, "priority": 2, "target_level": 12},
            {"skill_id": "27", "enabled": True, "priority": 3},
        ],
    })
    target, reason = st.select_next_training_target(plan, state, now=now)
    assert reason == "pronto"
    assert target is not None and target["skill_id"] == "26"

    # If reserve is 4, 5 - 2 = 3 < 4 (insufficient for Fuel), falls back to CO2 (cost 1 -> 5 - 1 = 4 >= 4)
    plan_tight = st.StaffTrainingStore.validate_plan({
        **plan,
        "min_points_reserve": 4,
    })
    target2, reason2 = st.select_next_training_target(plan_tight, state, now=now)
    assert reason2 == "pronto"
    assert target2 is not None and target2["skill_id"] == "27"

    # If Fuel target_level is already reached (10 >= 10), skips Fuel
    plan_cap = st.StaffTrainingStore.validate_plan({
        "enabled": True,
        "min_points_reserve": 0,
        "targets": [{"skill_id": "26", "enabled": True, "priority": 1, "target_level": 10}],
    })
    target3, reason3 = st.select_next_training_target(plan_cap, state, now=now)
    assert target3 is None
    assert reason3 == "nivel_alvo_atingido"


def test_run_staff_training_cycle_dry_run_and_live_hangar_spend(tmp_path: Path, monkeypatch):
    store = st.StaffTrainingStore(data_dir=tmp_path)
    store.save_plan({
        "enabled": True,
        "min_points_reserve": 0,
        "max_spends_per_cycle": 3,
        "notify_telegram": True,
        "targets": [{"skill_id": "24", "enabled": True, "priority": 1}],
    })

    snap_before = st.normalize_training_snapshot(
        _make_raw_snapshot(available_points=27, hangar_level="27/∞", hangar_countdown=""),
    )
    snap_after = st.normalize_training_snapshot(
        _make_raw_snapshot(available_points=25, hangar_level="28/∞", hangar_countdown="23:59:59"),
    )

    clicks: list[tuple[str, str]] = []
    closed = []
    notifications = []

    monkeypatch.setattr(st, "_open_training_panel", lambda bot: snap_before)

    def _fake_click(bot, sid, cat):
        clicks.append((sid, cat))
        return snap_after

    monkeypatch.setattr(st, "_apply_one_training_click", _fake_click)

    # Dry-run never clicks
    dry_bot = SimpleNamespace(
        stopping=False,
        dry_run=True,
        _observation_only=False,
        close_popup=lambda quiet=True: closed.append(quiet),
        notify=lambda msg, category="fleet": notifications.append((msg, category)),
    )
    res_dry = st.run_staff_training_cycle(dry_bot, force_read=True, store=store)
    assert res_dry["status"] == "ok"
    assert res_dry["applied_count"] == 0
    assert clicks == []
    assert notifications == []
    assert store.load_state()["last_action"]["state"] == "dry_run"

    # Real run clicks ONCE (stops after 1 because Hangar enters 24h cooldown even with max_spends_per_cycle=3)
    live_bot = SimpleNamespace(
        stopping=False,
        dry_run=False,
        _observation_only=False,
        close_popup=lambda quiet=True: closed.append(quiet),
        notify=lambda msg, category="fleet": notifications.append((msg, category)),
    )
    res_live = st.run_staff_training_cycle(live_bot, force_read=True, store=store)
    assert res_live["status"] == "ok"
    assert res_live["applied_count"] == 1
    assert res_live["available_points"] == 25
    assert clicks == [("24", "service")]
    assert len(notifications) == 1
    assert "Hangar PAX" in notifications[0][0]
    assert notifications[0][1] == "aircraft"

    saved_state = store.load_state()
    assert saved_state["available_points"] == 25
    assert "24" in saved_state["last_spent_at"]
    assert len(saved_state["history"]) == 1
    assert saved_state["history"][0]["level_before"] == 27
    assert saved_state["history"][0]["level_after"] == 28

    # Immediate re-run is skipped because Hangar is now on 24h cooldown
    res_next = st.run_staff_training_cycle(live_bot, force_read=False, store=store)
    assert res_next == {"status": "skipped", "reason": "not_due"}


def test_web_api_staff_training_get_and_post(tmp_path: Path, monkeypatch):
    import paths as paths_mod

    fake_profile = SimpleNamespace(
        data=tmp_path,
        session=tmp_path / "session",
        logs=tmp_path / "logs",
        settings=tmp_path / "settings.ini",
        secrets=tmp_path / "secrets.ini",
    )
    monkeypatch.setattr(paths_mod, "current", lambda: fake_profile)

    from config import AppConfig

    cfg = AppConfig()
    cfg.set("web", "host", "127.0.0.1")
    cfg.set("web", "port", "0")
    dummy_bot = SimpleNamespace(
        running=False,
        state="Parado",
        start=lambda: None,
        stop=lambda: None,
        stats=lambda: {},
        request_staff_training_refresh=lambda: (False, "idle"),
    )
    dummy_buf = SimpleNamespace(since=lambda n=0: [], last_id=0)
    dash = WebDashboard(dummy_bot, cfg, dummy_buf)
    assert dash.start() is True
    try:
        port = dash.server.server_port
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/api/staff/training", timeout=5) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert len(data["categories"]) == 5
            assert len(data["skills"]) == 25
            assert data["plan"]["enabled"] is False

        # POST without X-AM4 header must be rejected (403)
        req_no_csrf = urllib.request.Request(
            f"{base}/api/staff/training",
            data=json.dumps({"enabled": True, "targets": []}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req_no_csrf, timeout=5)
        assert exc_info.value.code == 403

        # Valid POST with X-AM4 header saves Hangar-only plan
        payload = {
            "enabled": True,
            "min_points_reserve": 2,
            "max_spends_per_cycle": 1,
            "notify_telegram": True,
            "targets": [{"skill_id": "24", "enabled": True, "priority": 1, "cooldown_hours": 24}],
        }
        req_ok = urllib.request.Request(
            f"{base}/api/staff/training",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        with urllib.request.urlopen(req_ok, timeout=5) as resp:
            assert resp.status == 200
            saved = json.loads(resp.read().decode("utf-8"))
            assert saved["ok"] is True
            plan_out = saved["training"]["plan"]
            assert plan_out["enabled"] is True
            assert len(plan_out["targets"]) == 1
            assert plan_out["targets"][0]["skill_id"] == "24"

        # Invalid payload returns HTTP 400
        req_bad = urllib.request.Request(
            f"{base}/api/staff/training",
            data=json.dumps({"min_points_reserve": -99}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-AM4": "1"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_bad:
            urllib.request.urlopen(req_bad, timeout=5)
        assert exc_bad.value.code == 400
    finally:
        dash.stop()
