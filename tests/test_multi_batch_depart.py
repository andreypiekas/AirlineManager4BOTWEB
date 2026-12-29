"""Regression tests for multi-batch bulk departures, sidebar fallback, post-refuel retry, and paginated selective dispatch."""
from __future__ import annotations

from types import SimpleNamespace

from bot import Bot
from route_registry import RouteRegistry, endpoint
from routes_list_depart import route_list_dispatch
from selective_depart import plan_dispatch
from test_routes_list_depart import native_row


class _Btn:
    def __init__(self, kind: str, *, ready: bool = True, displayed: bool | None = None, onclick: str = ""):
        self.kind = kind
        self.ready = ready
        self.displayed = ready if displayed is None else displayed
        self.onclick = onclick

    def is_displayed(self):
        return self.displayed

    def is_enabled(self):
        return self.ready

    def get_attribute(self, key):
        if key == "onclick":
            return self.onclick
        return "" if self.ready else "not-active"


class _BatchBot:
    dry_run = False
    stopping = False

    def __init__(self, *, landed: int, inflight: int = 100, popup_batch: int = 20,
                 sidebar_batch: int = 20, popup_ready: bool = True, sidebar_ready: bool = True):
        self.landed = landed
        self.inflight = inflight
        self.popup_batch = popup_batch
        self.sidebar_batch = sidebar_batch
        self.popup_ready = popup_ready
        self.sidebar_ready = sidebar_ready
        self.clicks: list[str] = []
        self.ajax_calls: list[str] = []
        self.closed = 0
        self.depart_counts = 0
        self._stop = SimpleNamespace(wait=lambda _sec: None)
        self.config = SimpleNamespace(
            get_bool=lambda section, key, default=False: {
                "allow_duplicate_routes": False,
                "auto_route": True,
                "block_duplicate_departures": True,
                "selective_depart": True,
                "skip_unprofitable_departures": False,
                "telegram_departures": False,
            }.get(key, default)
        )

    def open_popup(self, *args):
        pass

    def close_popup(self, quiet=False):
        self.closed += 1

    def _sel(self, key):
        return key

    def _find(self, key, timeout=5):
        if key == "depart_all":
            return _Btn("popup", ready=self.popup_ready and self.landed > 0)
        if key == "depart_all_sidebar":
            return _Btn("sidebar", ready=self.sidebar_ready and self.landed > 0)
        return None

    def js(self, script, *args):
        if "showFlightStatusList" in script:
            return self.sidebar_ready
        return {
            "landed": self.landed,
            "inflight": self.inflight,
            "popup_count": self.landed,
            "sidebar_count": self.landed,
        }

    def ajax(self, url, target, timeout=10):
        self.ajax_calls.append(url)

    def pause(self, *args):
        pass

    def click_element(self, button):
        self.clicks.append(button.kind)
        batch = self.popup_batch if button.kind == "popup" else self.sidebar_batch
        moved = min(self.landed, max(0, batch))
        self.landed -= moved
        self.inflight += moved

    def count(self, name):
        if name == "departures":
            self.depart_counts += 1


def test_depart_all_prefers_sidebar_global_depart_for_80_landed_aircraft(tmp_path, monkeypatch):
    import bot as module

    reg = RouteRegistry(tmp_path / "routes.json")
    monkeypatch.setattr(module, "RouteRegistry", lambda: reg)
    # Sidebar #listDepartAll (route_depart.php?mode=all&ids=x) departs 20 per click across all pages.
    fake = _BatchBot(landed=80, inflight=180, popup_batch=1, sidebar_batch=20, sidebar_ready=True)

    Bot._depart_all(fake)

    assert fake.clicks == ["sidebar", "sidebar", "sidebar", "sidebar"]
    assert fake.landed == 0
    assert fake.inflight == 260
    assert fake._last_depart_remaining_landed == 0
    summary = reg.snapshot()["last_dispatch"]
    assert summary["status"] == "decolagem_geral_concluida"
    assert summary["departed"] == 80


def test_depart_all_uses_hidden_sidebar_button_with_verified_mode_all_onclick(tmp_path, monkeypatch):
    import bot as module

    reg = RouteRegistry(tmp_path / "routes.json")
    monkeypatch.setattr(module, "RouteRegistry", lambda: reg)
    fake = _BatchBot(landed=60, inflight=200, popup_batch=0, sidebar_batch=20, sidebar_ready=True)
    orig_find = fake._find

    def hidden_sidebar_find(key, timeout=5):
        if key == "depart_all_sidebar" and fake.landed > 0:
            return _Btn(
                "sidebar",
                ready=True,
                displayed=False,
                onclick="depAllAirc = true;Ajax('route_depart.php?mode=all&ids=x','runme',this); ",
            )
        return orig_find(key, timeout=timeout)

    fake._find = hidden_sidebar_find
    Bot._depart_all(fake)

    assert fake.clicks == ["sidebar", "sidebar", "sidebar"]
    assert fake.landed == 0
    assert fake.inflight == 260
    assert reg.snapshot()["last_dispatch"]["status"] == "decolagem_geral_concluida"


def test_depart_all_falls_back_to_popup_routes_when_sidebar_unavailable(tmp_path, monkeypatch):
    import bot as module

    reg = RouteRegistry(tmp_path / "routes.json")
    monkeypatch.setattr(module, "RouteRegistry", lambda: reg)
    fake = _BatchBot(landed=45, inflight=200, popup_batch=20, sidebar_ready=False)

    Bot._depart_all(fake)

    assert fake.clicks == ["popup", "popup", "popup"]
    assert fake.ajax_calls == ["routes.php", "routes.php"]
    assert fake.landed == 0
    assert fake.inflight == 245
    summary = reg.snapshot()["last_dispatch"]
    assert summary["status"] == "decolagem_geral_concluida"
    assert summary["departed"] == 45


def test_depart_all_stops_cleanly_without_looping_when_fuel_blocks_all_batches(tmp_path, monkeypatch):
    import bot as module

    reg = RouteRegistry(tmp_path / "routes.json")
    monkeypatch.setattr(module, "RouteRegistry", lambda: reg)
    fake = _BatchBot(landed=15, inflight=200, popup_batch=0, sidebar_batch=0)

    Bot._depart_all(fake)

    # One sidebar attempt + one popup fallback attempt, then stops cleanly.
    assert fake.clicks == ["sidebar", "popup"]
    assert fake.landed == 15
    assert fake._last_depart_remaining_landed == 15
    summary = reg.snapshot()["last_dispatch"]
    assert summary["status"] == "decolagem_geral_parcial"
    assert summary["departed"] == 0


def test_route_list_dispatch_paginates_to_second_page_for_remaining_eligible_planes(tmp_path):
    reg = RouteRegistry(tmp_path / "routes.json")
    a, b, c, d = [endpoint(code=code) for code in ("DAC", "OSL", "LAX", "PBM")]
    reg.record("101", "PP-A", "A320", a, b, source="game")
    reg.record("103", "PP-C", "A320", c, d, source="game")

    class PaginatedGame:
        stopping = False
        dry_run = False

        def __init__(self):
            self.page = 0
            self.pages = [
                [native_row("101", "890")],
                [native_row("103", "892")],
            ]
            self.landed = {"101", "103"}
            self.inflight = set()
            self.clicked = []
            self.ajax_urls = []
            self.driver = self

        def ajax(self, url, target, timeout=12):
            self.ajax_urls.append(url)
            if "start=20" in url:
                self.page = 1

        def js(self, script, *args):
            if "pagination" in script and "routes.php?start=" in script:
                return "routes.php?start=20&sort=" if self.page == 0 else None
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            if "data-am4-safe-route-depart" in script:
                return True
            if "routeMainList" in script and "routesContainer" in script:
                return self.pages[self.page]
            if "#landedList [id^='flightStatus']" in script:
                return [{"id": i, "native_actions": []} for i in sorted(self.landed)]
            raise AssertionError(f"unexpected JS: {script[:80]}")

        def execute_script(self, script, aircraft_id=None):
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            return aircraft_id in self.inflight

        def find_element(self, by, locator):
            game = self
            row = [r for r in game.pages[game.page] if r["route_id"] in locator][0]

            class Btn:
                def click(self):
                    game.clicked.append((row["aircraft_id"], row["route_id"]))
                    game.landed.remove(row["aircraft_id"])
                    game.inflight.add(row["aircraft_id"])

            return Btn()

        def count(self, name):
            assert name == "departures"

    game = PaginatedGame()
    approved = [d for d in plan_dispatch(["101", "103"], reg.snapshot()) if d.approved]
    result = route_list_dispatch(game, reg, approved)
    assert result["departed"] == 2
    assert result["status"] == "decolagens_confirmadas"
    assert game.ajax_urls == ["routes.php?start=20&sort="]
    assert game.clicked == [("101", "890"), ("103", "892")]


def test_depart_all_skips_empty_page1_pending_bug_and_dispatches_from_page2(tmp_path, monkeypatch):
    """AM4 bug with 20+ Pending: page 1 has 'THERE ARE NO ACTIVE ROUTES' (no #departAll), page 2 has Depart 20."""
    import bot as module

    reg = RouteRegistry(tmp_path / "routes.json")
    monkeypatch.setattr(module, "RouteRegistry", lambda: reg)

    class EmptyPage1Bot(_BatchBot):
        def __init__(self):
            super().__init__(landed=44, inflight=218, popup_batch=20, sidebar_ready=False)
            self.page = 1

        def open_popup(self, *args):
            self.page = 1

        def ajax(self, url, target, timeout=10):
            self.ajax_calls.append(url)
            if "start=20" in url:
                self.page = 2
            elif "start=40" in url:
                self.page = 3
            else:
                self.page = 1

        def _find(self, key, timeout=5):
            if key == "depart_all_sidebar":
                return None
            if key == "depart_all":
                # Page 1 is empty ("THERE ARE NO ACTIVE ROUTES"); Page 2+ exposes #departAll.
                if self.page == 1 or self.landed <= 0:
                    return None
                return _Btn("popup", ready=True)
            return None

        def js(self, script, *args):
            if "pagination" in script and "routes.php?start=" in script:
                if self.page == 1:
                    return "routes.php?start=20&sort="
                if self.page == 2:
                    return "routes.php?start=40&sort="
                return None
            return super().js(script, *args)

    fake = EmptyPage1Bot()
    Bot._depart_all(fake)

    assert fake.clicks == ["popup", "popup", "popup"]
    assert fake.landed == 0
    assert fake.inflight == 262
    assert "routes.php?start=20&sort=" in fake.ajax_calls
    summary = reg.snapshot()["last_dispatch"]
    assert summary["status"] == "decolagem_geral_concluida"
    assert summary["departed"] == 44


def test_route_list_dispatch_skips_empty_page1_pending_bug_and_dispatches_page2(tmp_path):
    """Selective dispatch must not break on page 1 when AM4 renders 0 rows due to 20+ Pending aircraft."""
    reg = RouteRegistry(tmp_path / "routes.json")
    a, b, c, d = [endpoint(code=code) for code in ("QHP", "GRU", "EPR", "ICN")]
    reg.record("101", "Cessna Citation X-VIP", "Citation", a, b, source="game")
    reg.record("103", "PP-178", "MC-21-400", c, d, source="game")

    class EmptyPage1SelectiveGame:
        stopping = False
        dry_run = False

        def __init__(self):
            self.page = 0
            self.pages = [
                [],  # Page 1: "THERE ARE NO ACTIVE ROUTES"
                [native_row("101", "890"), native_row("103", "892")],  # Page 2
            ]
            self.landed = {"101", "103"}
            self.inflight = set()
            self.clicked = []
            self.ajax_urls = []
            self.driver = self

        def ajax(self, url, target, timeout=12):
            self.ajax_urls.append(url)
            if "start=20" in url:
                self.page = 1
            else:
                self.page = 0

        def js(self, script, *args):
            if "pagination" in script and "routes.php?start=" in script:
                return "routes.php?start=20&sort=" if self.page == 0 else None
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            if "data-am4-safe-route-depart" in script:
                return True
            if "routeMainList" in script and "routesContainer" in script:
                return self.pages[self.page]
            if "#landedList [id^='flightStatus']" in script:
                return [{"id": i, "native_actions": []} for i in sorted(self.landed)]
            raise AssertionError(f"unexpected JS: {script[:80]}")

        def execute_script(self, script, aircraft_id=None):
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            return aircraft_id in self.inflight

        def find_element(self, by, locator):
            game = self
            row = [r for r in game.pages[game.page] if r["route_id"] in locator][0]

            class Btn:
                def click(self):
                    game.clicked.append((row["aircraft_id"], row["route_id"]))
                    game.landed.remove(row["aircraft_id"])
                    game.inflight.add(row["aircraft_id"])

            return Btn()

        def count(self, name):
            assert name == "departures"

    game = EmptyPage1SelectiveGame()
    approved = [d for d in plan_dispatch(["101", "103"], reg.snapshot()) if d.approved]
    result = route_list_dispatch(game, reg, approved)
    assert result["departed"] == 2
    assert result["status"] == "decolagens_confirmadas"
    assert game.ajax_urls == ["routes.php?start=20&sort="]
    assert game.clicked == [("101", "890"), ("103", "892")]


def test_route_list_dispatch_runs_second_pass_when_departures_shift_rows_earlier(tmp_path):
    """When page 2 departures shift remaining landed aircraft up onto page 2, a second pass catches them."""
    reg = RouteRegistry(tmp_path / "routes.json")
    a, b, c, d = [endpoint(code=code) for code in ("QHP", "GRU", "EPR", "ICN")]
    reg.record("101", "PP-1", "A380-800", a, b, source="game")
    reg.record("102", "PP-2", "A380-800", c, d, source="game")

    class ShiftingGame:
        stopping = False
        dry_run = False

        def __init__(self):
            self.page = 0
            self.pass_num = 0
            self.landed = {"101", "102"}
            self.inflight = set()
            self.clicked = []
            self.ajax_urls = []
            self.driver = self

        def _current_rows(self):
            if self.page == 0:
                return []
            if self.pass_num == 0:
                return [native_row("101", "890")] if "101" in self.landed else []
            return [native_row("102", "891")] if "102" in self.landed else []

        def ajax(self, url, target, timeout=12):
            self.ajax_urls.append(url)
            if url == "routes.php":
                self.pass_num += 1
                self.page = 0
            elif "start=20" in url:
                self.page = 1

        def js(self, script, *args):
            if "pagination" in script and "routes.php?start=" in script:
                return "routes.php?start=20&sort=" if self.page == 0 else None
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            if "data-am4-safe-route-depart" in script:
                return True
            if "routeMainList" in script and "routesContainer" in script:
                return self._current_rows()
            if "#landedList [id^='flightStatus']" in script:
                return [{"id": i, "native_actions": []} for i in sorted(self.landed)]
            raise AssertionError(f"unexpected JS: {script[:80]}")

        def execute_script(self, script, aircraft_id=None):
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            return aircraft_id in self.inflight

        def find_element(self, by, locator):
            game = self
            row = [r for r in game._current_rows() if r["route_id"] in locator][0]

            class Btn:
                def click(self):
                    game.clicked.append((row["aircraft_id"], row["route_id"]))
                    game.landed.remove(row["aircraft_id"])
                    game.inflight.add(row["aircraft_id"])

            return Btn()

        def count(self, name):
            assert name == "departures"

    game = ShiftingGame()
    approved = [d for d in plan_dispatch(["101", "102"], reg.snapshot()) if d.approved]
    result = route_list_dispatch(game, reg, approved)
    assert result["departed"] == 2
    assert result["status"] == "decolagens_confirmadas"
    assert game.clicked == [("101", "890"), ("102", "891")]
    assert game.ajax_urls[0] == "routes.php?start=20&sort="
    assert "routes.php" in game.ajax_urls


def test_route_list_dispatch_restores_page2_when_am4_resets_route_action_after_each_click(tmp_path):
    """Live Pi behavior (18:14): after each click on page 2, AM4 reloads #routeAction back to empty page 1."""
    reg = RouteRegistry(tmp_path / "routes.json")
    airports = [endpoint(code=c) for c in ("QHP", "GRU", "EPR", "ICN", "TXL", "SSG")]
    reg.record("101", "21-400-9", "MC-21-400", airports[0], airports[1], source="game")
    reg.record("102", "21-400-16", "MC-21-400", airports[2], airports[3], source="game")
    reg.record("103", "Cessna Citation X-VIP", "Citation", airports[4], airports[5], source="game")

    class ResetToPage1AfterClickGame:
        stopping = False
        dry_run = False

        def __init__(self):
            self.page = 0  # Starts on empty page 1
            self.landed = {"101", "102", "103"}
            self.inflight = set()
            self.rows_by_id = {
                "101": native_row("101", "890"),
                "102": native_row("102", "891"),
                "103": native_row("103", "892"),
            }
            self.clicked = []
            self.ajax_urls = []
            self.driver = self

        def _current_rows(self):
            if self.page == 0:
                return []  # AM4 empty page 1 ("THERE ARE NO ACTIVE ROUTES")
            return [self.rows_by_id[i] for i in ("101", "102", "103") if i in self.landed]

        def ajax(self, url, target, timeout=12):
            self.ajax_urls.append(url)
            self.page = 1 if "start=20" in url else 0

        def js(self, script, *args):
            if "pagination" in script and "routes.php?start=" in script:
                return "routes.php?start=20&sort=" if self.page == 0 else None
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            if "data-am4-safe-route-depart" in script:
                return True
            if "routeMainList" in script and "routesContainer" in script:
                return self._current_rows()
            if "#landedList [id^='flightStatus']" in script:
                return [{"id": i, "native_actions": []} for i in sorted(self.landed)]
            raise AssertionError(f"unexpected JS: {script[:80]}")

        def execute_script(self, script, aircraft_id=None):
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            return aircraft_id in self.inflight

        def find_element(self, by, locator):
            game = self
            row = [r for r in game._current_rows() if r["route_id"] in locator][0]

            class Btn:
                def click(self):
                    game.clicked.append((row["aircraft_id"], row["route_id"]))
                    game.landed.remove(row["aircraft_id"])
                    game.inflight.add(row["aircraft_id"])
                    # AM4 #runme resets #routeAction back to empty page 1 after departure!
                    game.page = 0

            return Btn()

        def count(self, name):
            assert name == "departures"

    game = ResetToPage1AfterClickGame()
    approved = [d for d in plan_dispatch(["101", "102", "103"], reg.snapshot()) if d.approved]
    result = route_list_dispatch(game, reg, approved)
    assert result["departed"] == 3
    assert result["status"] == "decolagens_confirmadas"
    assert game.clicked == [("101", "890"), ("102", "891"), ("103", "892")]
    assert game.landed == set()


def test_route_list_dispatch_restores_page2_when_am4_resets_to_nonempty_page1(tmp_path):
    """Live Pi behavior (18:23): after a click on page 2, AM4 resets #routeAction to page 1 WITH 1 unrelated row."""
    reg = RouteRegistry(tmp_path / "routes.json")
    airports = [endpoint(code=c) for c in ("QHP", "GRU", "EPR", "ICN", "TXL", "SSG")]
    reg.record("101", "21-400-16", "MC-21-400", airports[0], airports[1], source="game")
    reg.record("102", "21-400-22", "MC-21-400", airports[2], airports[3], source="game")
    reg.record("103", "PP-165-2", "MC-21-400", airports[4], airports[5], source="game")

    class ResetToNonEmptyPage1Game:
        stopping = False
        dry_run = False

        def __init__(self):
            self.page = 0
            self.landed = {"101", "102", "103"}
            self.inflight = set()
            self.rows_by_id = {
                "101": native_row("101", "890"),
                "102": native_row("102", "891"),
                "103": native_row("103", "892"),
            }
            self.unrelated_page1_row = native_row("999", "9990")
            self.clicked = []
            self.ajax_urls = []
            self.driver = self

        def _current_rows(self):
            if self.page == 0:
                return [self.unrelated_page1_row]  # Non-empty page 1 (1 unrelated row)!
            return [self.rows_by_id[i] for i in ("101", "102", "103") if i in self.landed]

        def ajax(self, url, target, timeout=12):
            self.ajax_urls.append(url)
            self.page = 1 if "start=20" in url else 0

        def js(self, script, *args):
            if "pagination" in script and "routes.php?start=" in script:
                return "routes.php?start=20&sort=" if self.page == 0 else None
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            if "data-am4-safe-route-depart" in script:
                return True
            if "routeMainList" in script and "routesContainer" in script:
                return self._current_rows()
            if "#landedList [id^='flightStatus']" in script:
                return [{"id": i, "native_actions": []} for i in sorted(self.landed)]
            raise AssertionError(f"unexpected JS: {script[:80]}")

        def execute_script(self, script, aircraft_id=None):
            if 'const elements = [document.getElementById("runme")' in script:
                return {"fingerprint": "0:abcd", "reason": "nao_informado"}
            return aircraft_id in self.inflight

        def find_element(self, by, locator):
            game = self
            row = [r for r in game._current_rows() if r["route_id"] in locator][0]

            class Btn:
                def click(self):
                    game.clicked.append((row["aircraft_id"], row["route_id"]))
                    game.landed.remove(row["aircraft_id"])
                    game.inflight.add(row["aircraft_id"])
                    # AM4 #runme reloads #routeAction back to page 1 (which now has 1 unrelated row)!
                    game.page = 0

            return Btn()

        def count(self, name):
            assert name == "departures"

    game = ResetToNonEmptyPage1Game()
    approved = [d for d in plan_dispatch(["101", "102", "103"], reg.snapshot()) if d.approved]
    result = route_list_dispatch(game, reg, approved)
    assert result["departed"] == 3
    assert result["status"] == "decolagens_confirmadas"
    assert game.clicked == [("101", "890"), ("102", "891"), ("103", "892")]
    assert game.landed == set()
