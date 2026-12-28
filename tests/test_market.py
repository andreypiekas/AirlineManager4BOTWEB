from types import SimpleNamespace
from threading import Lock
from unittest.mock import Mock

import pytest

from market import (
    PriceHistory,
    buy_thresholds,
    effective_market_price,
    market_affordable_quantity,
    market_purchase_cost,
    observed_market_quote,
    parse_discount_pct,
    percentile,
    recent_market_quotes,
)
from bot import Bot, Stats
from dashboard import _tank


def test_observe_only_trade_never_reaches_purchase_logic():
    bot = Bot.__new__(Bot)
    bot._stats = Stats()
    bot._stats_lock = Lock()
    bot._sel = lambda key: key
    bot._find = Mock(return_value=SimpleNamespace(text=""))
    bot._text = lambda key, **kwargs: {"fuel_price": "$ 500", "fuel_timer": "00:10:00",
                                       "fuel_holding": "1000", "fuel_free": "9000"}.get(key)
    bot.note_event = Mock()
    bot.config = Mock()
    bot._trade("fuel", allow_purchase=False)
    assert bot.stats().fuel_quote.price == 500
    assert bot.stats().fuel_capacity == 10000
    assert not bot.config.mock_calls
    bot._find.return_value = None
    bot._trade("fuel", allow_purchase=False)
    assert bot.stats().fuel_quote is None


@pytest.mark.parametrize("fuel,co2,observation_only", [
    (False, False, False), (True, False, False), (False, True, False),
    (True, True, False), (True, True, True),
])
def test_planning_reads_both_markets_and_respects_purchase_options(monkeypatch, fuel, co2, observation_only):
    bot = Bot.__new__(Bot)
    bot._stats = Stats()
    bot._stats_lock = Lock()
    settings = {"planning_enabled": not observation_only, "collect_market_observations": not observation_only,
                "autobuy_fuel": fuel, "autobuy_co2": co2}
    bot.config = SimpleNamespace(get_bool=lambda section, key: settings[key])
    bot.open_popup = Mock()
    bot.close_popup = Mock()
    bot._trade = Mock()
    bot._click = Mock()
    bot._sel = lambda key: key
    bot.driver = Mock()
    monkeypatch.setattr("bot.WebDriverWait", Mock())
    bot._check_market(observation_only=observation_only)
    assert [(call.args, call.kwargs) for call in bot._trade.call_args_list] == [
        (("fuel",), {"allow_purchase": fuel and not observation_only}),
        (("co2",), {"allow_purchase": co2 and not observation_only}),
    ]
    bot.close_popup.assert_called_once()


def test_current_quote_expires_independently_and_never_uses_purchase_threshold():
    fuel = observed_market_quote("$ 1,234", "00:20:00", "00:19:59", 100, 101)
    co2 = observed_market_quote("$ 105", "00:00:20", "00:00:19", 105, 106)
    stats = SimpleNamespace(fuel_quote=fuel, co2_quote=co2, fuel_buy_at=650, co2_price=10)
    evidence = recent_market_quotes(stats, 107)
    assert evidence["fuel"] == {"price": 1234, "observed_at": 101, "expires_at": 1000,
                                "source": "game_market", "unit": "USD/1000"}
    assert evidence["co2"]["price"] == 105
    assert recent_market_quotes(stats, 124)["co2"] is None
    assert recent_market_quotes(stats, 1000) == {"fuel": None, "co2": None}
    assert recent_market_quotes(SimpleNamespace(fuel_price=700, co2_buy_at=100), 107) == {
        "fuel": None, "co2": None}


@pytest.mark.parametrize("price,before,after,finished", [
    ("$ 100", "00:00:01", "00:29:59", 102),
    ("$ 100", None, "00:01:00", 101),
    ("$ 100", "00:00:02", "00:00:01", 101),
    ("$ 100", "00:01:00", "00:00:59", 160),
    ("$ 100", "00:00:61", "00:00:59", 101),
    ("Price $100 / $200", "00:01:00", "00:00:59", 101),
    ("$ 0", "00:01:00", "00:00:59", 101),
    ("$ 100000", "00:01:00", "00:00:59", 101),
])
def test_ambiguous_or_expired_observations_rejected(price, before, after, finished):
    assert observed_market_quote(price, before, after, 100, finished) is None


def test_percentile_picks_the_nearest_rank():
    prices = [500, 400, 300, 200, 100]
    assert percentile(prices, 0) == 100
    assert percentile(prices, 50) == 300
    assert percentile(prices, 100) == 500


def test_fixed_price_only():
    assert buy_thresholds(650) == (650, None)
    assert buy_thresholds(650, None, 400) == (650, 400)


def test_history_raises_the_buy_threshold_but_not_the_exceptional_one():
    # A week of expensive fuel: buy at the percentile, exceptional only below the fixed good price.
    assert buy_thresholds(650, 900, 850) == (900, 650)


def test_cheap_history_keeps_the_fixed_price_as_buy_threshold():
    assert buy_thresholds(650, 500, 480) == (650, 480)


def test_equal_percentiles_never_make_every_purchase_exceptional():
    # buy_percentile == excellent_percentile used to give buy_at == excellent_at.
    buy_at, excellent_at = buy_thresholds(650, 700, 700)
    assert buy_at == 700
    assert excellent_at == 650
    buy_at, excellent_at = buy_thresholds(650, 650, 650)
    assert (buy_at, excellent_at) == (650, None)


def test_exceptional_is_always_strictly_below_the_buy_threshold():
    for fixed in (0, 100, 650, 1000):
        for history in (None, 50, 650, 900):
            for top in (None, 40, 650, 900):
                buy_at, excellent_at = buy_thresholds(fixed, history, top)
                assert excellent_at is None or excellent_at < buy_at
                assert excellent_at is None or fixed <= 0 or excellent_at <= fixed


def test_without_fixed_price_the_history_alone_decides():
    assert buy_thresholds(0, 900, 800) == (900, 800)


def test_parse_discount_pct_handles_badge_and_strict_panel_text():
    assert parse_discount_pct("-25%") == 25
    assert parse_discount_pct("  - 50 % ") == 50
    assert parse_discount_pct("25%", strict_minus=False) == 25
    assert parse_discount_pct("25% off", strict_minus=True) is None
    assert parse_discount_pct("Total price $1,598 -25% Amount", strict_minus=True) == 25
    assert parse_discount_pct("-0%") is None
    assert parse_discount_pct("-100%") is None
    assert parse_discount_pct(None) is None


def test_effective_market_price_and_am4_coupon_math():
    # Live AM4 fuel.php readings with -25% coupon at raw $2,130:
    # 1,000 Lbs -> $1,598 | 2,000 Lbs -> $3,195 | 10,000 Lbs -> $15,975
    assert effective_market_price(2130, 25) == (1598, 25)
    assert effective_market_price(2130, None, sum_cost=1598, amount=1000) == (1598, 25)
    assert effective_market_price(2130, None, sum_cost=2130, amount=1000) == (2130, 0)
    assert effective_market_price(800, None) == (800, 0)

    assert market_purchase_cost(2130, 1000, 25) == 1598
    assert market_purchase_cost(2130, 2000, 25) == 3195
    assert market_purchase_cost(2130, 10000, 25) == 15975
    assert market_purchase_cost(800, 10000, 0) == 8000

    assert market_affordable_quantity(15975, 2130, 25) == 10000
    assert market_affordable_quantity(15975, 2130, 0) == 7500


def _make_trade_bot(tmp_path, *, raw_price_text, discount_text=None, sum_cost_text=None,
                    amount_value="1000", fuel_price_good=800, money=1_000_000,
                    dry_run=True, panel_text="", quantity_buy=100_000, holding="1,000,000",
                    free="500,000"):
    bot = Bot.__new__(Bot)
    bot._stats = Stats(money=money)
    bot._stats_lock = Lock()
    bot._state = {}
    bot._dry_windows = {}
    bot._stop = SimpleNamespace(wait=Mock())
    bot.history = PriceHistory(tmp_path / "prices.json")
    bot._sel = lambda key: key
    amount_el = SimpleNamespace(get_attribute=lambda name: amount_value if name == "value" else None)
    bot._find = lambda key, **kwargs: (
        amount_el if key == "fuel_amount" else SimpleNamespace(text=panel_text)
    )
    texts = {
        "fuel_price": raw_price_text,
        "fuel_discount": discount_text,
        "fuel_sum_cost": sum_cost_text,
        "fuel_timer": "00:20:00",
        "fuel_holding": holding,
        "fuel_free": free,
    }
    bot._text = lambda key, **kwargs: texts.get(key)
    bot.driver = SimpleNamespace(
        find_element=lambda *args, **kwargs: SimpleNamespace(get_attribute=lambda name: "")
    )
    bot.note_event = Mock()
    bot.notify = Mock()
    bot._save_state = Mock()
    settings = {
        "fuel_price_good": fuel_price_good,
        "fuel_quantity_buy": quantity_buy,
        "history_days": 3,
        "buy_percentile": 25,
        "excellent_percentile": 10,
        "min_stock_pct": 15,
        "stock_days": 0,
        "cash_reserve": 0,
        "market_max_spend_pct": 100,
        "co2_price_good": 180,
    }
    options = {"smart_buy": False, "dry_run": dry_run}
    bot.config = SimpleNamespace(
        get_int=lambda section, key, default=0: settings.get(key, default),
        get_bool=lambda section, key, default=False: options.get(key, default),
    )
    return bot


def test_trade_buys_fuel_when_coupon_brings_price_below_threshold_without_skewing_history(tmp_path):
    bot = _make_trade_bot(
        tmp_path,
        raw_price_text="$ 1,000",
        discount_text="-25%",
        sum_cost_text="750",
        fuel_price_good=800,
    )
    bot._trade("fuel", allow_purchase=True)

    stats = bot.stats()
    assert stats.fuel_price == 750
    assert stats.fuel_raw_price == 1000
    assert stats.fuel_discount_pct == 25
    assert stats.fuel_quote is not None and stats.fuel_quote.price == 1000
    # History keeps the undiscounted $1,000 market price so percentiles stay accurate after coupon expires.
    assert [p for _, p in bot.history.series("fuel")] == [1000]
    # Dry-run purchase triggered at effective $750 (cost $75,000 for 100,000 Lbs).
    assert bot.notify.call_count == 1
    msg = bot.notify.call_args.args[0]
    assert "$750" in msg and "$75,000" in msg and "cupom -25%" in msg


def test_trade_waits_when_discounted_price_is_still_above_threshold(tmp_path):
    bot = _make_trade_bot(
        tmp_path,
        raw_price_text="$ 2,130",
        discount_text="-25%",
        sum_cost_text="1,598",
        fuel_price_good=800,
    )
    bot._trade("fuel", allow_purchase=True)

    stats = bot.stats()
    assert stats.fuel_price == 1598
    assert stats.fuel_raw_price == 2130
    assert stats.fuel_discount_pct == 25
    assert bot.notify.call_count == 0


def test_trade_detects_coupon_via_sum_cost_fallback_when_badge_absent(tmp_path):
    bot = _make_trade_bot(
        tmp_path,
        raw_price_text="$ 1,000",
        discount_text=None,
        sum_cost_text="750",
        amount_value="1000",
        fuel_price_good=800,
    )
    bot._trade("fuel", allow_purchase=True)

    stats = bot.stats()
    assert stats.fuel_price == 750
    assert stats.fuel_raw_price == 1000
    assert stats.fuel_discount_pct == 25
    assert bot.notify.call_count == 1


def test_trade_real_purchase_records_discounted_cost_and_stock_price(tmp_path, monkeypatch):
    bot = _make_trade_bot(
        tmp_path,
        raw_price_text="$ 2,130",
        discount_text="-25%",
        sum_cost_text="1,598",
        fuel_price_good=1600,
        money=15_975,
        dry_run=False,
        quantity_buy=50_000,
        holding="0",
        free="500,000",
    )
    amount_input = Mock()
    wait_mock = Mock()
    wait_mock.until.return_value = amount_input
    monkeypatch.setattr("bot.WebDriverWait", lambda *args, **kwargs: wait_mock)
    bot.read_money = Mock(return_value=15_975)
    bot.pause = Mock()
    bot._click = Mock()
    bot.confirm_purchase = Mock(return_value=True)
    bot.spent = Mock()
    bot.count = Mock()

    bot._trade("fuel", allow_purchase=True)

    amount_input.send_keys.assert_called_once_with("10000")
    bot._click.assert_called_once_with("fuel_buy")
    assert bot.confirm_purchase.call_args.args[:2] == (15_975, 15_975)
    bot.spent.assert_called_once_with(15_975)
    assert bot._state["stock_price"]["fuel"] == 1597.5
    assert bot.stats().fuel == 10_000


def test_dashboard_tank_includes_discount_metadata_only_when_active():
    with_coupon = _tank(5_000_000, 10_000_000, 1598, 800, [410, 1000], discount_pct=25, raw_price=2130)
    assert with_coupon["price"] == 1598
    assert with_coupon["discount_pct"] == 25
    assert with_coupon["raw_price"] == 2130

    without_coupon = _tank(5_000_000, 10_000_000, 800, 800, [410, 1000])
    assert without_coupon["discount_pct"] is None
    assert without_coupon["raw_price"] is None
