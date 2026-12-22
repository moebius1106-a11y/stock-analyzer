"""Offline integration checks for the stock quote, history and card boundaries."""
import ast
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import chip_research as cr
import chip_views as ui
import mobile_chip_hub as hub

TW = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def functions():
    names = {"twse_quote_status", "twse_display_status", "normalize_ticker",
             "safe_float", "fetch_twse_realtime"}
    nodes = [n for n in ast.parse((ROOT / "app.py").read_bytes()).body
             if isinstance(n, ast.FunctionDef) and n.name in names]
    return compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec")


@pytest.fixture
def api(functions):
    scope = dict(datetime=datetime, TAIPEI_TZ=TW, pd=pd, np=np, math=math, GLOBAL_STOCK_NAMES={})
    exec(functions, scope)

    def fetch(rows, ticker="0050.TW"):
        resp = SimpleNamespace(status_code=200, json=lambda: {"msgArray": rows})
        scope["requests"] = SimpleNamespace(get=lambda *args, **kwargs: resp)
        return scope["fetch_twse_realtime"](ticker)

    return SimpleNamespace(fetch=fetch, names=scope["GLOBAL_STOCK_NAMES"],
                           display=scope["twse_display_status"])


def item(**overrides):
    data = {"c": "0050", "ex": "tse", "n": "合成基金", "z": "100.00", "v": "111",
            "t": "10:20:00", "d": "20261215", "o": "98", "l": "97", "h": "102",
            "b": "99_98_", "a": "101_102_", "y": "97", "f": "7_20_", "g": "15_13_"}
    return {**data, **overrides}


@pytest.mark.parametrize("bad", [
    {"c": "2317"}, {"c": ""}, {"ex": "otc"}, {"ex": "UNKNOWN"}, {"ex": ["tse"]},
    {"v": "-1"}, {"v": "1.2"}, {"v": True}, {"v": "NaN"}, {"v": "oops"},
    {"z": True}, {"z": ["100"]}, {"z": "inf"}, {"g": "8_-1_"}, {"f": "1.7_9_"},
    {"z": "-", "a": "-", "b": "-", "y": "-"},
])
def test_reject_bad_payload_before_name_cache(api, bad):
    assert api.fetch([item(**bad)]) is None
    assert api.names == {}


def test_missing_code_and_empty_response(api):
    record = item()
    del record["c"]
    for rows in ([], [record], None, [None]):
        assert api.fetch(rows) is None
    assert not api.names


@pytest.mark.parametrize("suffix,market,symbol", [("TW", "tse", "0050"), ("TWO", "otc", "2887Z1")])
def test_matched_market_and_legacy_no_exchange(api, suffix, market, symbol):
    record = item(ex=market, c=symbol)
    for include in (True, False):
        if not include:
            del record["ex"]
        result = api.fetch([record], symbol+"."+suffix)
        assert result["market"] == market and result["code"] == symbol
        assert result["volume"] == 111000 and result["lots"] == 111
        assert result["bid_prices"] == [99, 98] and result["bid_vols"] == [15, 13]
        assert result["ask_prices"] == [101, 102] and result["ask_vols"] == [7, 20]


@pytest.mark.parametrize("bid,ask,price", [("99_", "101_", 99), ("-", "101_", 101), ("-", "-", 97)])
def test_reference_price_is_not_a_trade(api, bid, ask, price):
    q = api.fetch([item(z="-", b=bid, a=ask)])
    assert q["match_price"] == price and q["is_trading"] is False
    label = api.display(q, datetime(2026, 12, 15, 10, 21, tzinfo=TW))
    assert "參考價" in label and "盤中即時撮合" not in label


@pytest.mark.parametrize("bad", [None, [], {"date_str": "20261215", "time": "10:20:00", "is_trading": "false"}])
def test_malformed_display_fails_closed(api, bad):
    result = api.display(bad, datetime(2026, 12, 15, 10, 21, tzinfo=TW))
    assert "盤中即時撮合" not in result
    assert "待核對" in result or "參考價" in result


def test_duplicate_close_column_rejected(monkeypatch):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 15))
    df = pd.DataFrame([["26/12/15", 100, 102, 99, 101, 1000, 1]],
                      columns=["date", "open", "high", "low", "close", "close", "volume_lots"])
    with pytest.raises(ValueError):
        cr.price_frame(df)


def test_cached_tape_resets_between_sessions(monkeypatch):
    state = {}
    monkeypatch.setattr(hub, "st", SimpleNamespace(session_state=state))
    def tick(day, time, lots, market="tse"):
        return {"code": "0050", "date_str": day, "time": time, "market": market,
                "lots": lots, "match_price": 100.0, "is_trading": True}
    push = lambda q: hub._record_live_tick_delta("0050", q)
    push(tick("20261214", "10:00:00", 3))
    push(tick("20261214", "10:01:00", 6))
    assert state["mc_tick_tape"]["0050"][0]["vol"] == 3
    push(tick("20261215", "09:05:00", 20))
    assert not state["mc_tick_tape"].get("0050")
    push(tick("20261215", "09:06:00", 21))
    push(tick("20261215", "09:05:00", 24))
    assert [r["vol"] for r in state["mc_tick_tape"]["0050"]] == [1]
    push(tick("20261215", "09:07:00", 42, "otc"))
    assert not state["mc_tick_tape"].get("0050")


def test_wrong_history_never_drives_quote_request(monkeypatch):
    calls = []
    def fake(symbol):
        calls.append(symbol)
        return None
    monkeypatch.setattr(hub, "_fetch_twse_t86_latest_map", lambda: ({}, "待核對"))
    monkeypatch.setattr(hub, "_fetch_sector_heatmap_snapshot", lambda: [])
    monkeypatch.setattr(hub, "_fetch_intraday_bar_tape", lambda _: [])
    monkeypatch.setattr(hub, "_load_symbol_history_pack",
                        lambda _: {"df": None, "resolved_ticker": "3443.TW", "last_close": 123})
    monkeypatch.setattr(hub, "_qa_feed", fake, raising=False)
    app = AppTest.from_string(
        'import mobile_chip_hub as h\nh.render_mobile_chip_hub_mode(h._qa_feed, {}, ["0050.TW"])',
        default_timeout=60,
    )
    app.session_state["v11_live_auto"] = False
    app.run()
    assert not app.exception
    assert "3443.TW" not in calls
    assert all(row["price"] is None for row in app.session_state["mc_watchlist"])
    assert calls.count("0050.TW") == 1


def test_chart_good_bad_recovery(monkeypatch):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 15))
    df = pd.DataFrame({"date": ["26/12/09", "26/12/10", "26/12/11", "26/12/14", "26/12/15"],
                       "open": [100]*5, "high": [102]*5, "low": [99]*5,
                       "close": [101]*5, "volume_lots": [1]*5})
    hp = {"df": df, "resolved_ticker": "0050.TW"}
    monkeypatch.setattr(ui, "_qa_history", hp, raising=False)
    app = AppTest.from_string('import chip_views as v\nv.chart_panel("0050",v._qa_history)',
                              default_timeout=30).run()
    app.checkbox(key="c45_calc").check().run()
    app.number_input(key="c45_cost_0050").set_value(90.0).run()
    app.number_input(key="c45_qty_0050").set_value(2).run()
    assert len(app.metric) == 1
    hp["resolved_ticker"] = "2317.TW"
    app.run()
    assert not app.exception and not app.dataframe and not app.metric and not app.get("plotly_chart")
    assert not app.number_input and not app.checkbox
    hp["resolved_ticker"] = "0050.TW"
    app.run()
    assert not app.exception and not app.warning and len(app.get("plotly_chart")) == 1
