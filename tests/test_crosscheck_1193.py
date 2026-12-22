"""Cross-check short history, cached dates, volume deltas and user-selected markets."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import mobile_chip_hub as hub
import stock_analysis_v117 as sa
from test_claude_feedback_v1193 import _bars, _fetch_and_calc

TW = timezone(timedelta(hours=8))


@pytest.mark.parametrize("n", [15, 34, 45, 60, 250])
def test_full_history_including_seeds(monkeypatch, n):
    raw = _bars(n)
    df = _fetch_and_calc(raw, raw)
    bars = raw.rename(columns=str.lower).to_dict("records")
    series = sa.compute_series(bars)
    for col, key in zip(("RSI14", "DIF", "MACD", "OSC", "ATR14"),
                        ("rsi", "macd", "macd_sig", "macd_hist", "atr")):
        values = np.asarray(series[key], dtype=float)
        np.testing.assert_allclose(df[col], values, rtol=1e-12, atol=1e-12, equal_nan=True)
    monkeypatch.setattr(hub, "_download_symbol_history_raw", lambda s: (s, raw))
    pack = hub._load_symbol_history_pack.__wrapped__("0050.TW")
    for key, col in [("dif", "DIF"), ("macd", "MACD"), ("osc", "OSC"), ("ma20", "MA20")]:
        np.testing.assert_allclose(pack["df"][key], df[col], equal_nan=True)
    # Direct anchor independent of any shared moving-average implementation.
    change = raw.Close.diff().iloc[1:15]
    expected = 100 * change.clip(lower=0).sum() / change.abs().sum()
    assert df.RSI14.iloc[14] == pytest.approx(expected)
    if n >= 26:
        # The fast EMA has already advanced 14 steps when the slow EMA first exists.
        fast = raw.Close.iloc[:12].mean()
        for price in raw.Close.iloc[12:26]:
            fast += (price - fast) * 2 / 13
        assert df.DIF.iloc[25] == pytest.approx(fast - raw.Close.iloc[:26].mean())


def test_zero_range_is_neutral_after_warmup():
    raw = _bars(40).assign(Open=10, High=10, Low=10, Close=10)
    df = _fetch_and_calc(raw, raw)
    assert df.RSI14.iloc[:14].isna().all() and df.RSI14.iloc[14:].eq(50).all()
    assert df.OSC.iloc[:33].isna().all() and df.OSC.iloc[33:].eq(0).all()


@pytest.mark.parametrize("error", ["backwards", "duplicate", "bad_range", "inf", "gaps", "negvol"])
def test_history_rejected(error):
    raw = _bars(40)
    if error == "backwards":
        raw = raw.iloc[::-1]
    elif error == "duplicate":
        raw = pd.concat([raw, raw.tail(1)])
    elif error == "bad_range":
        raw.loc[raw.index[-1], "High"] = 1
    elif error == "inf":
        raw.loc[raw.index[-1], "Open"] = np.inf
    elif error == "gaps":
        raw.loc[raw.index[:3], "Low"] = np.nan
    else:
        raw.loc[raw.index[-1], "Volume"] = -1
    assert sa.checked_daily_frame(raw) is None and _fetch_and_calc(raw, raw) is None


@pytest.mark.parametrize("tick,trade", [
    ("08:59:59", True), ("10:00:01", True), ("13:31:00", True), ("", True),
    ("10:00:00", False), ("10:00:00", "true"),
])
def test_bad_print_cannot_create_bar(tick, trade):
    raw = _bars(249)
    day = (raw.index[-1] + pd.Timedelta(days=1)).strftime("%Y%m%d")
    quote = dict(match_price=20, is_trading=trade, date_str=day, time=tick,
                 open=20, high=21, low=19, volume=3000)
    df = _fetch_and_calc(raw, raw, quote)
    pd.testing.assert_series_equal(df.Close, raw.Close)


def test_cached_time_rollover():
    q = dict(match_price=100, is_trading=True, date_str="20261215", time="13:30:00")
    now = datetime(2026, 12, 15, 20, 49, 27, tzinfo=TW)
    assert sa.regular_trade(q, now.astimezone(timezone.utc))
    assert not sa.regular_trade(q, now + timedelta(days=1))
    assert not sa.regular_trade({**q, "time": "13:30:01"}, now)


@pytest.mark.parametrize("market,ticker", [("tse","0050.TW"), ("otc","0050.TWO")])
def test_explicit_selection_wins(monkeypatch, market, ticker):
    wrong = "0050.TW" if market == "otc" else "0050.TWO"
    assert hub._to_yf_ticker(ticker, {wrong: "原市場"}) == ticker
    monkeypatch.setattr(hub, "_load_symbol_history_pack", lambda _: {"resolved_ticker": wrong, "last_close": 88})
    assert not hub._checked_history(ticker, pinned=True)
    assert hub._checked_live(lambda _: {"code":"0050", "market":market, "match_price":88}, wrong) is None


def test_delta_does_not_reuse_invalid_baseline(monkeypatch):
    state = {}
    monkeypatch.setattr(hub, "st", SimpleNamespace(session_state=state))
    def push(n):
        hub._record_live_tick_delta("0050", dict(code="0050", market="tse", is_trading=True,
                                  match_price=10, lots=n, date_str="20261215", time="09:00:01"))
    for n in (100, 95, 104):
        push(n)
    assert state["mc_tick_tape"]["0050"][0]["vol"] == 4
    hub._record_live_tick_delta("0050", None)
    push(300)
    assert "0050" not in state["mc_tick_tape"]
    push(301)
    assert state["mc_tick_tape"]["0050"][0]["vol"] == 1


def test_manual_market_change_and_loss_of_source(monkeypatch):
    monkeypatch.setattr(hub, "_fetch_twse_t86_latest_map", lambda: ({}, "待核對"))
    monkeypatch.setattr(hub, "_fetch_sector_heatmap_snapshot", lambda: [])
    monkeypatch.setattr(hub, "_fetch_intraday_bar_tape", lambda _: [])
    monkeypatch.setattr(hub, "_load_symbol_history_pack", lambda symbol: {"resolved_ticker":symbol, "df":None})
    seen = []
    def fake(symbol):
        seen.append(symbol)
        if symbol != "0050.TWO":
            return None
        return {"code":"0050", "market":"otc", "name":"原市場", "match_price":88, "is_trading":False}
    monkeypatch.setattr(hub, "_qa_market", fake, raising=False)
    app = AppTest.from_string(
        'import mobile_chip_hub as h\nh.render_mobile_chip_hub_mode(h._qa_market, {"0050.TWO":"原市場"}, ["0050.TWO"])',
        default_timeout=45,
    )
    app.session_state["v11_live_auto"] = False
    app.run()
    assert not app.exception and app.session_state["mc_watchlist"][0]["price"] == 88
    seen.clear()
    app.text_input(key="mc_quick_code_input").set_value("0050.TW")
    app.button(key="v11_btn_switch").click().run()
    row = app.session_state["mc_watchlist"][0]
    assert not app.exception and row["yf_ticker"] == "0050.TW" and row["twse_live"] is None
    assert row["name"] != "原市場" and row["price"] is None
    assert "0050.TWO" not in seen and seen.count("0050.TW") == 1
