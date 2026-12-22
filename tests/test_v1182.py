"""Offline regression coverage for the two data boundaries, modules 43 and 44."""
from datetime import date, datetime, timedelta
import json
from types import SimpleNamespace

import pandas as pd
import pytest
import sim_monitor_panel as panel
import stock_analysis_v117 as stock
import keep_alive_daemon as heartbeat


@pytest.mark.parametrize("raw,expected", [
    (" 6488.two ", "6488"), ("2330.TW", "2330"), ("00631l", "00631L"),
    ("5274.TWO", "5274"), ("2314.tw", "2314"), ("23.TW30", ""), ("2330.TW.TW", ""),
])
def test_symbol(raw, expected):
    assert stock._clean_code(raw) == expected


def test_tomorrow_is_not_available():
    assert stock.is_date_stale("2026-12-14", today=date(2026, 12, 13)) == (True, -1)


@pytest.mark.parametrize("bad", [dict(close=float("nan")), dict(volume=-1), dict(high=9),
                                 dict(low=12), dict(open=0), dict(date="bad")])
def test_bad_candle(bad):
    row = dict(date="2026-12-11", open=10, high=11, low=9, close=10, volume=5)
    assert stock.valid_daily_bars([row])
    assert not stock.valid_daily_bars([row, row])
    assert not stock.valid_daily_bars([row | bad])


@pytest.mark.parametrize("vix", [float("nan"), float("inf"), 0, -1, None])
def test_bad_risk_filter(vix):
    value = stock.compute_final_decision(75, float("nan"), True, vix, True)
    assert value["final_score"] == 75 and value["suggested_pos_pct"] == 0
    assert value["vix_status"] == "★待核對"


def test_aged_external_data(monkeypatch):
    stale = pd.DataFrame({"Close": [10, 20]}, index=pd.date_range("2001-01-01", periods=2))
    monkeypatch.setattr(stock.yf, "Ticker", lambda sym: SimpleNamespace(history=lambda **kw: stale))
    assert stock._fetch_overnight_and_vix("一般產業", True, True) == (None, None)


@pytest.mark.parametrize("text", ['{"net":1e400}', '{"net":1,"net":2}', '[]', 'false', 'null'])
def test_status_must_be_unambiguous(text):
    with pytest.raises(ValueError):
        panel.strict_json_loads(text)


def test_bad_plan_and_stale_status():
    data = dict(plan="A", time="2001-01-01T09:00:00+08:00", gate="OK", today={"side": 1})
    assert panel.parse_v22_account_status("B", json.dumps(data))["unavailable"]
    view = panel.parse_v22_account_status("A", json.dumps(data))
    assert view["mark"] is None
    assert "正常" not in view["gate_label"]
    data.update(locked=True, time=datetime.now(panel.TAIPEI_TZ).isoformat())
    view = panel.parse_v22_account_status("A", json.dumps(data))
    assert "鎖定" in view["gate_label"]


def test_legacy_missing_data_not_flat():
    source = dict(active_rounds_count=0, closed_rounds_count=1, total_net_pnl_ntd=-50)
    assert panel.valid_legacy(source)
    assert not panel.valid_legacy(source | {"meta": ["bad"]})
    assert not panel.valid_legacy(source | {"active_rounds_count": 2})
    assert not panel.valid_legacy({})


def test_plain_csv_preserves_numbers():
    raw = panel.csv_download(pd.DataFrame({"entry": ["=1+1", "-1.2", " +SUM(1)"]})).decode("utf-8-sig")
    assert "'=1+1" in raw and "' +SUM" in raw and "'-1.2" not in raw


def test_health_html_is_not_ready(monkeypatch):
    monkeypatch.setattr(heartbeat.requests, "get", lambda *a, **kw: SimpleNamespace(status_code=200, text="<html>"))
    assert not heartbeat.ping_streamlit_app("http://localhost")


@pytest.mark.parametrize("age,code,vix,paused", [(0,"2330",18,False), (58,"2330",18,True),
                                                  (-1,"2330",18,True), (0,"2314",18,True), (0,"2330",None,True)])
def test_actual_decision_render(monkeypatch, age, code, vix, paused):
    from streamlit.testing.v1 import AppTest
    last = datetime.now(stock.TAIPEI_TZ).date() - timedelta(days=age)
    bars = [dict(date=(last - timedelta(days=89-i)).isoformat(), open=100+i, low=99+i,
                 close=100+i, high=101+i, volume=12) for i in range(90)]
    monkeypatch.setattr(stock, "_fetch_stock_cached", lambda s: (bars, {}, s))
    monkeypatch.setattr(stock, "_fetch_overnight_cached", lambda *args: (5, vix))
    at = AppTest.from_string("import stock_analysis_v117 as m\nm.render_stock_analysis_v117_mode()", default_timeout=30)
    at.session_state["v117_last_code"] = code
    at.session_state["v117_code"] = code
    at.run()
    assert not at.exception and not at.error
    labels = {m.label: m.value for m in at.metric}
    assert ("暫停" in labels["建議部位（佔標準部位）"]) == paused
    assert ("建議部位金額" not in labels) == paused
    assert any("進出場時機建議" in m.value for m in at.markdown) != paused
    assert len(at.get("plotly_chart")) == 1

def test_market_codes_are_consistent():
    import mobile_chip_hub as mobile
    import quant_enhancer as quant
    assert mobile._clean_code("3324.TWO") == "3324"
    assert mobile._to_yf_ticker("3324.TWO", {}) == "3324.TWO"
    assert quant.resolve_quant_symbol("8042") == "8042.TWO"
    assert ("3653.TW", "3653 健策") in quant.DEFAULT_CORE_UNIVERSE
    assert len(quant.FULL_WATCHLIST_67) == len({row[0] for row in quant.FULL_WATCHLIST_67}) == 101
    assert "2314" in quant.RESTRICTED_CODES and "76101" not in quant.RESTRICTED_CODES   # R10 解禁、2314 已下市


def test_isolated_code_has_no_equity_quotes(monkeypatch):
    calls = []
    monkeypatch.setattr(stock.yf, "Ticker", calls.append)
    assert stock._fetch_stock_ohlcv_and_valuation("76101") == ([], {}, "")
    assert not calls


def test_cents_do_not_disappear():
    assert panel.format_signed_ntd(-0.49) == ("虧 -0.49 元", "sm-dn")
    assert panel.format_signed_ntd(0.01) == ("盈 +0.01 元", "sm-up")
    assert panel.format_signed_ntd(-0.0) == ("平 0 元", "")
