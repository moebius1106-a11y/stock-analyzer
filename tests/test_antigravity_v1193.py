"""Independent regression checks for Antigravity. Offline, self-contained."""
from datetime import date

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import chip_research as cr
import chip_views as ui
import mobile_chip_hub as hub


@pytest.mark.parametrize("ticker,show", [
    ("0050.TW", True), ("0050", True), ("0050.TW.TWO", False), ("2330.TW", False),
])
def test_a1_valid_only_for_same_stock(monkeypatch, ticker, show):
    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 15))
    prices = pd.Series([100, 95, 97, 96, 90], dtype="uint8")
    df = pd.DataFrame({
        "date": ["26/12/09", "26/12/10", "26/12/11", "26/12/14", "26/12/15"],
        "open": prices, "close": prices, "low": [80]*5, "high": [110]*5, "volume_lots": [1]*5,
    })
    monkeypatch.setattr(ui, "_qa_frame", {"df": df, "resolved_ticker": ticker}, raising=False)
    at = AppTest.from_string(
        'import chip_views as v\nv.chart_panel("0050", v._qa_frame)', default_timeout=30
    ).run()
    assert not at.exception
    if show:
        assert len(at.get("plotly_chart")) == 1
        assert at.dataframe[0].value.iloc[0]["收盤與扣抵價差"] == -10
    else:
        assert not at.get("plotly_chart") and not at.dataframe and not at.checkbox
        assert any("待核對" in w.value for w in [*at.warning, *at.info, *at.error])


@pytest.mark.parametrize("token", ["2314.TW", "0050.tw.two", "", "NOT_A_CODE"])
def test_a2_no_forbidden_or_ambiguous_switch(token):
    code, error = hub._validate_switch_code(token, "0050")
    assert code is None and error and "0050" in error


def test_a3_known_market_and_watchlist_order():
    names = {"6488.TWO": "示範甲", "0050.TW": "示範乙"}
    items = hub._build_initial_watchlist(["2314", "6488", "0050.tw", "6488.TWO"], names)
    assert [(x["code"], x["yf_ticker"]) for x in items[:2]] == [
        ("6488", "6488.TWO"), ("0050", "0050.TW")
    ]
    assert len(items) == len({x["code"] for x in items})
    assert not any(x["code"] in hub.RESTRICTED_CODES for x in items)
