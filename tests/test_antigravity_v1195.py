"""v11.9.5 mobile review seeds. Synthetic data only; no network or credentials."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import mobile_chip_hub as hub

SRC = (Path(__file__).resolve().parents[1] / "mobile_chip_hub.py").read_text(encoding="utf8")


@pytest.mark.parametrize("bids,asks,want", [
    ([(100.0, 0)], [], "量能待核對"),
    ([(100.0, 0)], [(100.5, 0)], "量能待核對"),
    ([(100.0, 9)], [(100.5, 1)], "買盤強勢 90.0%"),
])
def test_book_volume_guard(monkeypatch, bids, asks, want):
    shown = []
    monkeypatch.setattr(hub, "st", SimpleNamespace(markdown=lambda h, **k: shown.append(h)))
    monkeypatch.setattr(hub, "_is_dark_theme", lambda: False)
    hub._render_orderbook_depth(bids, asks)
    assert want in shown[-1]


def test_history_calls_carry_market_pin():
    calls = [n for n in ast.walk(ast.parse(SRC))
             if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_checked_history"]
    assert calls and all(len(c.args) == 2 for c in calls)


@pytest.mark.parametrize("pinned,resolved,kept", [
    (False, "6488.TWO", True), (True, "6488.TWO", False), (True, "6488.TW", True),
])
def test_unpinned_fallback(monkeypatch, pinned, resolved, kept):
    monkeypatch.setattr(hub, "_load_symbol_history_pack",
                        lambda s: {"resolved_ticker": resolved, "defense_price": 330.0})
    assert ("defense_price" in hub._checked_history("6488.TW", pinned)) is kept


@pytest.mark.parametrize("day,expected", [("20261216", 88.0), ("20261217", None)])
def test_last_bar_same_day_only(day, expected):
    df = pd.DataFrame({"date": ["26/12/15", "26/12/16"], "close": [90.0, 91.0]})
    q = {"date_str": day, "is_trading": True, "match_price": 88.0}
    assert hub._live_price_for_last_bar(df, q) == expected


# --- A0: Ported 7 independent cases from v11.9.3 -> v11.9.4 round ---


def test_a0_lifecycle_live_afterhours_crossday_ref_daily_fail_recover(monkeypatch):
    """A0/A1: Verify live -> wrong-time -> afterhours -> crossday -> ref-only -> daily -> fail -> recover."""
    from datetime import datetime
    from streamlit.testing.v1 import AppTest
    import chip_views as cv
    import stock_analysis_v117 as sa

    bars = pd.DataFrame(
        {
            "date": ["26/12/11", "26/12/14", "26/12/15"],
            "open": [990.0, 995.0, 1000.0],
            "high": [1002.0, 1005.0, 1010.0],
            "low": [988.0, 992.0, 998.0],
            "close": [995.0, 1000.0, 1005.0],
            "volume_lots": [10000.0, 11000.0, 12000.0],
        }
    )
    hist_pack = {
        "resolved_ticker": "2330.TW",
        "df": bars,
        "last_close": 1005.0,
        "prev_close": 1000.0,
        "defense_price": 980.0,
        "target_price": 1060.0,
        "spark": [995.0, 1000.0, 1005.0],
        "ma5": 1000.0,
        "ma20": 990.0,
    }
    stage_box = {"live": None, "hist": hist_pack, "now": datetime(2026, 12, 15, 10, 30, 0, tzinfo=hub.TAIPEI_TZ)}

    class _FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return stage_box["now"]

    def _status_fn(q):
        now = stage_box["now"]
        if not sa.regular_trade(q, now):
            return f"⚪ 僅參考價／非撮合 · {q.get('date_str', '')} {q.get('time', '')}"
        same_day = q.get("date_str") == now.strftime("%Y%m%d")
        if same_day and "09:00:00" <= now.strftime("%H:%M:%S") <= "13:30:00":
            return f"🟢 盤中即時撮合 · {q.get('time', '')}"
        return f"⚪ 盤後結算 · {q.get('date_str', '')} {q.get('time', '')}"

    monkeypatch.setattr(hub, "datetime", _FakeDT)
    monkeypatch.setattr(hub, "_fetch_twse_t86_latest_map", lambda: ({}, "2026/12/15"))
    monkeypatch.setattr(hub, "_fetch_intraday_bar_tape", lambda yf_tk: [])
    monkeypatch.setattr(hub, "_fetch_sector_heatmap_snapshot", lambda: [])
    monkeypatch.setattr(hub, "_load_symbol_history_pack", lambda sym: stage_box["hist"])
    monkeypatch.setattr(cv, "latest", lambda today, kind: (None, {}))
    monkeypatch.setattr(hub, "_test_stage_fetch_v1195", lambda sym: stage_box["live"], raising=False)
    monkeypatch.setattr(hub, "_test_status_fn_v1195", _status_fn, raising=False)

    app = AppTest.from_string(
        'import mobile_chip_hub as h\n'
        'h.render_mobile_chip_hub_mode(\n'
        '    fetch_twse_realtime_fn=h._test_stage_fetch_v1195,\n'
        '    stock_names={"2330.TW": "台積電"},\n'
        '    tw_favorites=["2330.TW"],\n'
        '    quote_status_fn=h._test_status_fn_v1195,\n'
        ')\n',
        default_timeout=60,
    )

    def run_stage(live_q, hist_p, now_dt, live_auto=True):
        stage_box["live"] = live_q
        stage_box["hist"] = hist_p
        stage_box["now"] = now_dt
        app.session_state["mc_last_tick_pull_ts"] = 0.0
        app.session_state["v11_live_auto"] = live_auto
        app.run()
        assert not app.exception
        return "\n".join(m.value for m in app.markdown)

    live_q = dict(
        code="2330", name="台積電", market="tse", date_str="20261215", time="10:30:00",
        match_price=1020.0, yesterday_close=1005.0, lots=500, is_trading=True,
        bid_prices=[1019.0], bid_vols=[100], ask_prices=[1020.0], ask_vols=[80],
    )
    md = run_stage(live_q, hist_pack, datetime(2026, 12, 15, 10, 30, 5, tzinfo=hub.TAIPEI_TZ), live_auto=True)
    assert "1,020.00" in md and 'class="v11-pulse-dot"' in md and "介面更新" in md
    assert app.session_state["mc_watchlist"][0]["spark_prices"][-1] == 1020.0

    bad_time_q = {**live_q, "time": "13:30:01", "match_price": 1099.0}
    md = run_stage(bad_time_q, hist_pack, datetime(2026, 12, 15, 13, 35, 0, tzinfo=hub.TAIPEI_TZ), live_auto=True)
    assert app.session_state["mc_watchlist"][0]["spark_prices"][-1] == 1005.0
    assert 'class="v11-pulse-dot"' not in md

    after_q = {**live_q, "time": "13:30:00", "match_price": 1015.0}
    md = run_stage(after_q, hist_pack, datetime(2026, 12, 15, 20, 49, 27, tzinfo=hub.TAIPEI_TZ), live_auto=True)
    assert "1,015.00" in md and 'class="v11-pulse-dot"' not in md and 'class="v11-pulse-idle"' in md

    md = run_stage(after_q, hist_pack, datetime(2026, 12, 16, 8, 30, 0, tzinfo=hub.TAIPEI_TZ), live_auto=True)
    assert 'class="v11-pulse-dot"' not in md

    ref_q = {**live_q, "is_trading": False, "match_price": 1012.0, "date_str": "20261215", "time": "08:50:00"}
    md = run_stage(ref_q, hist_pack, datetime(2026, 12, 15, 8, 50, 5, tzinfo=hub.TAIPEI_TZ), live_auto=True)
    assert app.session_state["mc_watchlist"][0]["spark_prices"][-1] == 1005.0
    assert 'class="v11-pulse-dot"' not in md

    md = run_stage(None, hist_pack, datetime(2026, 12, 15, 14, 0, 0, tzinfo=hub.TAIPEI_TZ), live_auto=False)
    assert "1,005.00" in md and "日線收盤參考" in md and "26/12/15" in md

    md = run_stage(None, {}, datetime(2026, 12, 15, 14, 5, 0, tzinfo=hub.TAIPEI_TZ), live_auto=False)
    assert "★待核對" in md and "行情待核對" in md
    assert app.session_state["mc_watchlist"][0]["price"] is None

    md = run_stage(live_q, hist_pack, datetime(2026, 12, 15, 10, 31, 0, tzinfo=hub.TAIPEI_TZ), live_auto=True)
    assert "1,020.00" in md and 'class="v11-pulse-dot"' in md


def test_a0_unpinned_history_fallback_preserved_in_cockpit(monkeypatch):
    """A0: _render_live_cockpit preserves unpinned .TW -> .TWO history pack."""
    import time
    from streamlit.testing.v1 import AppTest

    bars = pd.DataFrame(
        {
            "date": ["26/12/14", "26/12/15"],
            "open": [340.0, 345.0],
            "high": [348.0, 355.0],
            "low": [338.0, 344.0],
            "close": [345.0, 350.0],
            "volume_lots": [1500.0, 1800.0],
        }
    )
    monkeypatch.setattr(hub, "_fetch_twse_t86_latest_map", lambda: ({}, "★待核對"))
    monkeypatch.setattr(hub, "_fetch_intraday_bar_tape", lambda yf_tk: [])
    monkeypatch.setattr(hub, "_fetch_sector_heatmap_snapshot", lambda: [])
    monkeypatch.setattr(
        hub,
        "_load_symbol_history_pack",
        lambda sym: {
            "resolved_ticker": "6488.TWO",
            "df": bars,
            "last_close": 350.0,
            "prev_close": 345.0,
            "defense_price": 330.0,
            "target_price": 380.0,
            "spark": [345.0, 350.0],
        },
    )
    app = AppTest.from_string(
        'import mobile_chip_hub as h\n'
        'h.render_mobile_chip_hub_mode(\n'
        '    fetch_twse_realtime_fn=lambda s: None,\n'
        '    stock_names={},\n'
        '    tw_favorites=["6488.TW"],\n'
        ')\n',
        default_timeout=60,
    )
    app.session_state["v11_live_auto"] = False
    app.session_state["mc_selected_code"] = "6488"
    app.session_state["mc_watchlist"] = [
        {
            "code": "6488",
            "yf_ticker": "6488.TW",
            "market_pinned": False,
            "name": "6488",
            "price": 350.0,
            "pct_change": 1.45,
            "tags": [],
            "spark_prices": [345.0, 350.0],
            "status_label": "⚪ 日線收盤參考",
        }
    ]
    app.session_state["mc_last_tick_pull_ts"] = time.monotonic() + 60.0
    app.run()
    assert not app.exception
    md = "\n".join(m.value for m in app.markdown)
    assert "防線 330.0" in md and "上緣 380.0" in md


def test_a0_explicit_market_conflict_switch_and_fetch_count(monkeypatch):
    """A0: Explicit .TW/.TWO vs stock_names conflict, market switch, repeat switch fetch count during failure."""
    from streamlit.testing.v1 import AppTest

    calls: list[str] = []

    def spy_fetch(sym: str):
        calls.append(sym)
        return None

    monkeypatch.setattr(hub, "_fetch_twse_t86_latest_map", lambda: ({}, "★待核對"))
    monkeypatch.setattr(hub, "_fetch_intraday_bar_tape", lambda yf_tk: [])
    monkeypatch.setattr(hub, "_fetch_sector_heatmap_snapshot", lambda: [])
    monkeypatch.setattr(hub, "_load_symbol_history_pack", lambda sym: {})
    monkeypatch.setattr(hub, "_test_spy_fetch_v1195", spy_fetch, raising=False)

    app = AppTest.from_string(
        'import mobile_chip_hub as h\n'
        'h.render_mobile_chip_hub_mode(\n'
        '    fetch_twse_realtime_fn=h._test_spy_fetch_v1195,\n'
        '    stock_names={"0050": "元大台灣50", "0050.TW": "元大台灣50", "6488.TWO": "環球晶"},\n'
        '    tw_favorites=["0050.TW"],\n'
        ')\n',
        default_timeout=60,
    )
    app.session_state["v11_live_auto"] = False
    app.session_state["mc_selected_code"] = "BAD_OLD"
    app.session_state["mc_watchlist"] = [
        {"code": "BAD_OLD", "yf_ticker": "BAD_OLD.TW"},
        {"code": "2314", "yf_ticker": "2314.TW"},
        {"code": "0050", "yf_ticker": "0050.TW", "name": "元大台灣50"},
    ]
    app.run()
    assert not app.exception
    assert app.session_state["mc_selected_code"] == "0050"
    assert [r["code"] for r in app.session_state["mc_watchlist"]] == ["0050"]
    after_init_calls = len(calls)
    assert after_init_calls >= 1

    # Failure rerun within 8s must NOT trigger repeated forced fetch
    app.run()
    assert not app.exception
    assert len(calls) == after_init_calls

    # Repeat switch to same already-attempted symbol (even when price is None) must NOT force refetch
    app.text_input(key="mc_quick_code_input").set_value("0050")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception
    assert len(calls) == after_init_calls

    # Explicit .TWO switch must pin market, clear name bleed, and refetch
    app.text_input(key="mc_quick_code_input").set_value("0050.TWO")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception
    row0 = next(r for r in app.session_state["mc_watchlist"] if r["code"] == "0050")
    assert row0["yf_ticker"] == "0050.TWO" and row0["market_pinned"] is True
    assert row0["name"] == "0050"
    assert len(calls) > after_init_calls

    # Explicit .TW conflicting with stock_names["6488.TWO"]
    app.text_input(key="mc_quick_code_input").set_value("6488.TW")
    app.button(key="v11_btn_switch").click().run()
    assert not app.exception
    row6488 = next(r for r in app.session_state["mc_watchlist"] if r["code"] == "6488")
    assert row6488["yf_ticker"] == "6488.TW" and row6488["market_pinned"] is True
    assert row6488["name"] == "6488"


def test_a0_tick_tape_volume_delta_and_interruption(monkeypatch):
    """A0: Smaller cumulative lots / interruption clear delta and re-baseline cleanly."""
    state = {}
    monkeypatch.setattr(hub, "st", SimpleNamespace(session_state=state))
    base = dict(code="2330", date_str="20261215", time="10:00:00", lots=100,
                market="tse", is_trading=True, match_price=1000.0)
    hub._record_live_tick_delta("2330", base)
    hub._record_live_tick_delta("2330", {**base, "time": "10:00:10", "lots": 120})
    hub._record_live_tick_delta("2330", {**base, "time": "10:00:20", "lots": 115})
    assert [r["vol"] for r in state["mc_tick_tape"]["2330"]] == [20]
    hub._record_live_tick_delta("2330", None)
    assert state["mc_tick_tape"].get("2330", []) == []
    hub._record_live_tick_delta("2330", {**base, "time": "10:01:00", "lots": 200})
    assert state["mc_tick_tape"].get("2330", []) == []
    hub._record_live_tick_delta("2330", {**base, "time": "10:01:10", "lots": 230})
    assert [r["vol"] for r in state["mc_tick_tape"]["2330"]] == [30]


def test_a0_orderbook_one_sided_and_zero_volume():
    """A0: Orderbook handles empty, one-sided (bids only), and zero-volume without false 100% sell pressure."""
    from streamlit.testing.v1 import AppTest

    app0 = AppTest.from_string(
        'import mobile_chip_hub as h\nh._render_orderbook_depth(bids=[(100.0, 0)], asks=[])\n',
        default_timeout=30,
    ).run()
    assert not app0.exception
    md0 = "\n".join(m.value for m in app0.markdown)
    assert "量能待核對" in md0 and "賣壓偏重" not in md0

    app1 = AppTest.from_string(
        'import mobile_chip_hub as h\nh._render_orderbook_depth(bids=[(100.0, 250)], asks=[])\n',
        default_timeout=30,
    ).run()
    assert not app1.exception
    md1 = "\n".join(m.value for m in app1.markdown)
    assert "買盤強勢 100.0%" in md1 and "委買合計 250 張" in md1 and "委賣合計 0 張" in md1

    app2 = AppTest.from_string(
        'import mobile_chip_hub as h\nh._render_orderbook_depth(bids=[], asks=[])\n',
        default_timeout=30,
    ).run()
    assert not app2.exception
    assert "★待核對" in "\n".join(m.value for m in app2.markdown)


def test_a0_long_name_themes_and_calc_ticker_restore(monkeypatch):
    """A0/A1: Long name renders cleanly in light/dark themes with tooltip & status color; calc restores cleanly."""
    from datetime import date, timedelta
    from streamlit.testing.v1 import AppTest
    import chip_research as cr
    import chip_views as cv

    for dark, expected_status_col in ((False, "#334155"), (True, "#CBD5E1")):
        monkeypatch.setattr(hub, "_is_dark_theme", lambda d=dark: d)
        app = AppTest.from_string(
            'import mobile_chip_hub as h\n'
            'h.inject_mobile_v11_css()\n'
            'h._render_watchlist_cards(\n'
            '    [{"code": "2887Z1", "name": "台新辛特別股長名稱測試標的甲乙丙", "price": 361.5, '
            '"pct_change": 1.54, "tags": ["站穩防線"], "spark_prices": [355.0, 361.5], "status_label": "🟢 盤中即時撮合"}],\n'
            '    selected_code="2887Z1",\n'
            ')\n',
            default_timeout=30,
        ).run()
        assert not app.exception
        md = "\n".join(m.value for m in app.markdown)
        assert f".v11-wl-status {{ font-size: 0.78rem; color: {expected_status_col};" in md
        assert 'class="v11-wl-status"' in md
        assert 'title="台新辛特別股長名稱測試標的甲乙丙 (2887Z1)"' in md
        assert "flex-shrink: 0" in md

    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 16))
    days = [date(2026, 11, 2) + timedelta(days=i) for i in range(40) if (date(2026, 11, 2) + timedelta(days=i)).weekday() < 5][:25]
    bars = pd.DataFrame(
        {
            "date": pd.to_datetime(days),
            "open": [100.0 + i for i in range(25)],
            "high": [102.0 + i for i in range(25)],
            "low": [99.0 + i for i in range(25)],
            "close": [101.0 + i for i in range(25)],
            "volume_lots": [1000.0 for _ in range(25)],
        }
    )
    monkeypatch.setattr(cv, "_test_bars_v1195", lambda: bars, raising=False)
    app_c = AppTest.from_string(
        'import streamlit as st\nimport chip_views as u\n'
        'code = st.session_state.get("_c", "2330")\n'
        'u.chart_panel(code, {"resolved_ticker": f"{code}.TW", "df": u._test_bars_v1195()})\n',
        default_timeout=30,
    )
    app_c.session_state["_c"] = "2330"
    app_c.run()
    app_c.checkbox(key="c45_calc").set_value(True).run()
    app_c.number_input(key="c45_cost_2330").set_value(100.0).run()
    app_c.number_input(key="c45_qty_2330").set_value(2000).run()
    app_c.session_state["_c"] = "2317"
    app_c.run()
    assert app_c.number_input(key="c45_cost_2317").value == 0.0
    app_c.number_input(key="c45_cost_2317").set_value(200.0).run()
    app_c.number_input(key="c45_qty_2317").set_value(500).run()
    app_c.session_state["_c"] = "2330"
    app_c.run()
    assert not app_c.exception
    assert app_c.number_input(key="c45_cost_2330").value == 0.0
    assert app_c.number_input(key="c45_qty_2330").value == 0


def test_a0_cross_check_rsi15_macd34_and_daily_k_threshold():
    """A0: Independent 15-bar Wilder RSI, 34-bar MACD, and 19 vs 20 missing-1 daily K threshold."""
    import numpy as np
    import stock_analysis_v117 as sa

    closes = [100.0 + (i % 7) * 1.5 - (i % 3) * 0.8 + i * 0.25 for i in range(40)]
    bars = [dict(date=f"2026-09-{i+1:02d}", open=c - 0.3, high=c + 1.0, low=c - 1.0, close=c, volume=1000.0) for i, c in enumerate(closes)]

    diffs = np.diff(closes[:15])
    avg_g = float(np.where(diffs > 0, diffs, 0.0).mean())
    avg_l = float(np.where(diffs < 0, -diffs, 0.0).mean())
    ind_rsi_15 = 100.0 - 100.0 / (1.0 + avg_g / avg_l)
    s15 = sa.compute_series(bars[:15])
    assert s15["rsi"][-2] is None and abs(ind_rsi_15 - s15["rsi"][-1]) == 0.0

    def ema_sma(vals, span):
        k = 2.0 / (span + 1.0)
        out = [None] * len(vals)
        out[span - 1] = float(np.mean(vals[:span]))
        for i in range(span, len(vals)):
            out[i] = vals[i] * k + out[i - 1] * (1.0 - k)
        return out

    e12, e26 = ema_sma(closes[:34], 12), ema_sma(closes[:34], 26)
    dif = [a - b if (a is not None and b is not None) else None for a, b in zip(e12, e26)]
    sig_34 = float(np.mean([x for x in dif if x is not None][:9]))
    hist_34 = dif[33] - sig_34
    s34 = sa.compute_series(bars[:34])
    assert s34["macd_sig"][-2] is None and s34["macd_hist"][-2] is None
    assert abs(dif[33] - s34["macd"][-1]) == 0.0
    assert abs(sig_34 - s34["macd_sig"][-1]) == 0.0
    assert abs(hist_34 - s34["macd_hist"][-1]) == 0.0

    for n, expected in [(19, False), (20, True)]:
        df = pd.DataFrame(
            dict(Open=20.0, High=21.0, Low=19.0, Close=20.0, Volume=2000.0),
            index=pd.date_range("2026-09-01", periods=n, freq="B"),
        )
        df.loc[df.index[5], "Volume"] = float("nan")
        got = sa.checked_daily_frame(df)
        assert (got is not None) is expected
        if expected:
            assert len(got) == n - 1


# --- A1/A2/A3: New v11.9.5 cases ---


def test_a1_dark_plotly_chart_preserves_bright_axis_ticks(monkeypatch):
    """A1: Dark mode Plotly chart uses theme=None and explicit #E5E7EB tickfont color."""
    captured = {}
    monkeypatch.setattr(hub, "_is_dark_theme", lambda: True)
    monkeypatch.setattr(hub, "_safe_segmented_control", lambda *a, **kw: "成交張數動能")
    monkeypatch.setattr(
        hub,
        "st",
        SimpleNamespace(
            plotly_chart=lambda fig, **kw: captured.update(fig=fig, kw=kw),
            info=lambda *a, **kw: None,
        ),
    )
    df = pd.DataFrame(
        {
            "date": ["26/12/14", "26/12/15", "26/12/16"],
            "open": [340.0, 345.0, 350.0],
            "high": [348.0, 355.0, 360.0],
            "low": [338.0, 344.0, 348.0],
            "close": [345.0, 350.0, 355.0],
            "volume_lots": [1500.0, 1800.0, 1600.0],
        }
    )
    hub._render_aligned_chip_chart(df, defense_price=330.0, live_price=None)
    assert captured["kw"].get("theme") is None
    assert captured["fig"].layout.xaxis.tickfont.color == "#E5E7EB"
    assert captured["fig"].layout.yaxis.tickfont.color == "#E5E7EB"


def test_a2_quote_reject_cycle_valid_rejected_recovered(monkeypatch):
    """A2: Valid -> rejected (None) -> recovered clears live price/tape/orderbook, falls back to daily close, restarts delta."""
    from datetime import datetime
    from streamlit.testing.v1 import AppTest
    import stock_analysis_v117 as sa

    bars = pd.DataFrame(
        {
            "date": ["26/12/14", "26/12/15"],
            "open": [995.0, 1000.0],
            "high": [1005.0, 1010.0],
            "low": [992.0, 998.0],
            "close": [1000.0, 1005.0],
            "volume_lots": [10000.0, 12000.0],
        }
    )
    hist_pack = {
        "resolved_ticker": "2330.TW",
        "df": bars,
        "last_close": 1005.0,
        "prev_close": 1000.0,
        "defense_price": 980.0,
        "target_price": 1060.0,
        "spark": [1000.0, 1005.0],
    }
    now_dt = datetime(2026, 12, 15, 10, 35, 0, tzinfo=hub.TAIPEI_TZ)

    class _FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return now_dt

    box = {"q": None}
    names = {"2330.TW": "台積電"}
    monkeypatch.setattr(hub, "datetime", _FakeDT)
    monkeypatch.setattr(hub, "_fetch_twse_t86_latest_map", lambda: ({}, "2026/12/15"))
    monkeypatch.setattr(hub, "_fetch_intraday_bar_tape", lambda yf_tk: [])
    monkeypatch.setattr(hub, "_fetch_sector_heatmap_snapshot", lambda: [])
    monkeypatch.setattr(hub, "_load_symbol_history_pack", lambda sym: hist_pack)
    monkeypatch.setattr(hub, "_test_a2_fetch", lambda sym: box["q"], raising=False)
    monkeypatch.setattr(
        hub,
        "_test_a2_status",
        lambda q: "🟢 盤中即時撮合" if sa.regular_trade(q, now_dt) else "⚪ 盤後結算",
        raising=False,
    )
    monkeypatch.setattr(hub, "_test_a2_names", names, raising=False)

    app = AppTest.from_string(
        'import mobile_chip_hub as h\n'
        'h.render_mobile_chip_hub_mode(\n'
        '    fetch_twse_realtime_fn=h._test_a2_fetch,\n'
        '    stock_names=h._test_a2_names,\n'
        '    tw_favorites=["2330.TW"],\n'
        '    quote_status_fn=h._test_a2_status,\n'
        ')\n',
        default_timeout=60,
    )

    def pull(q):
        box["q"] = q
        app.session_state["mc_last_tick_pull_ts"] = 0.0
        app.session_state["v11_live_auto"] = False
        app.run()
        assert not app.exception
        return "\n".join(m.value for m in app.markdown)

    # 1. Valid two ticks -> accumulates delta of 50 lots and shows orderbook
    q1 = dict(
        code="2330", name="台積電", market="tse", date_str="20261215", time="10:29:00",
        match_price=1020.0, high=1025.0, low=1010.0, yesterday_close=1005.0, lots=500,
        is_trading=True, bid_prices=[1019.0], bid_vols=[100], ask_prices=[1020.0], ask_vols=[80],
    )
    pull(q1)
    md_valid = pull({**q1, "time": "10:29:30", "lots": 550})
    assert "1,020.00" in md_valid and "委買合計 100 張" in md_valid
    assert [r["vol"] for r in app.session_state["mc_tick_tape"]["2330"]] == [50]

    # 2. Rejected (None) -> clears live price, tape, orderbook; falls back to daily close 1005.00; names unchanged
    md_rej = pull(None)
    assert "1,005.00" in md_rej and "1,020.00" not in md_rej
    assert "日線收盤參考" in md_rej and "委買合計 100 張" not in md_rej
    assert app.session_state["mc_tick_tape"].get("2330", []) == []
    assert names == {"2330.TW": "台積電"}

    # 3. Recovered -> first tick re-baselines (no bogus delta), second tick accumulates fresh delta
    pull({**q1, "time": "10:30:00", "lots": 600, "match_price": 1022.0})
    assert app.session_state["mc_tick_tape"].get("2330", []) == []
    md_rec = pull({**q1, "time": "10:30:30", "lots": 640, "match_price": 1022.0})
    assert "1,022.00" in md_rec
    assert [r["vol"] for r in app.session_state["mc_tick_tape"]["2330"]] == [40]


@pytest.mark.parametrize(
    "extra,expected",
    [
        ({}, 88.0),
        ({"high": 90.0, "low": 85.0}, 88.0),
        ({"high": 85.0, "low": 90.0}, None),      # inverted high < low
        ({"high": 87.0, "low": 80.0}, None),      # match_price > high
        ({"high": 95.0, "low": 89.0}, None),      # match_price < low
        ({"high": float("inf"), "low": 80.0}, None),
    ],
)
def test_a2_last_bar_range_guard(extra, expected):
    """A2: _live_price_for_last_bar acts as a second line of defense against inverted/out-of-range quotes."""
    df = pd.DataFrame({"date": ["26/12/15", "26/12/16"], "close": [90.0, 91.0]})
    q = {"date_str": "20261216", "is_trading": True, "match_price": 88.0, **extra}
    assert hub._live_price_for_last_bar(df, q) == expected


def test_a3_chip_views_four_degraded_scenarios(monkeypatch):
    """A3: Spot-check chip_views.py across missing-day T86/MARGIN, TDCC error, broker no-price, and short MA."""
    from datetime import date, timedelta
    from io import BytesIO
    from streamlit.testing.v1 import AppTest
    import chip_research as cr
    import chip_views as ui

    monkeypatch.setattr(cr, "taipei_today", lambda: date(2026, 12, 16))
    ui.report.clear()
    ui.latest.clear()
    ui.holders.clear()

    # 1. T86 missing day + MARGIN different date
    monkeypatch.setattr(
        ui,
        "report",
        lambda day, kind: (
            {"2330": {"代號": "2330", "名稱": "台積電", "外陸資": 1000, "投信": 0, "自營商": 0, "三大法人": 1000}}
            if (kind == "T86" and day == date(2026, 12, 15))
            else (
                {"2330": {"代號": "2330", "名稱": "台積電", "融資餘額": 100, "融資增減": 5, "融券餘額": 10, "融券增減": 0, "資券互抵": 2, "券資比%": 10.0}}
                if (kind == "MARGIN" and day == date(2026, 12, 14))
                else {}
            )
        ),
    )
    app = AppTest.from_string('import chip_views as u\nu.render("2330", ["2330"], lambda: {}, {"2314"})\n', default_timeout=60)
    app.run()
    assert not app.exception and any("2026-12-15" in c.value and "三大法人買賣超日報" in c.value for c in app.caption)
    app.radio(key="c45_page").set_value("資券變化").run()
    assert not app.exception and any("2026-12-14" in c.value and "融資融券餘額" in c.value for c in app.caption)

    # 2. TDCC imbalance ValueError
    monkeypatch.setattr(ui, "holders", lambda: (_ for _ in ()).throw(ValueError("tdcc mismatch")))
    app.radio(key="c45_page").set_value("股權分散").run()
    assert not app.exception and any("★待核對" in w.value for w in app.warning) and len(app.dataframe) == 0

    # 3. Broker CSV missing 成交價 column
    raw = "日期,代號,分點,買進股數,賣出股數\n2026-12-15,2330,甲,1000,0\n2026-12-15,2330,乙,0,1000\n".encode()
    up = BytesIO(raw)
    up.size = len(raw)
    monkeypatch.setattr(ui.st, "file_uploader", lambda *a, **kw: up)
    app_b = AppTest.from_string('import chip_views as u\nu.broker_panel("2330")\n', default_timeout=60)
    app_b.session_state["c45_days"] = 1
    app_b.run()
    assert not app_b.exception and any("成交價" in i.value and "第 6 欄" in i.value for i in app_b.info)

    # 4. MA insufficient bars
    days = [date(2026, 11, 20) + timedelta(days=i) for i in range(25) if (date(2026, 11, 20) + timedelta(days=i)).weekday() < 5][:15]
    short_df = pd.DataFrame(
        {"date": pd.to_datetime(days), "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0, "volume_lots": 500.0}
    )
    monkeypatch.setattr(ui, "_test_short_v1195", lambda: short_df, raising=False)
    app_m = AppTest.from_string('import chip_views as u\nu.chart_panel("2330", {"resolved_ticker": "2330.TW", "df": u._test_short_v1195()})\n', default_timeout=60)
    app_m.session_state["c45_periods"] = [5, 20, 60]
    app_m.run()
    assert not app_m.exception and any("MA20" in i.value and "MA60" in i.value for i in app_m.info)


def test_a3_cross_check_claude_v1194_inverted_snapshot_keeps_analysis():
    """A3 cross-check: Independently verify Claude's v11.9.4 fix (inverted high<low snapshot does not wipe history)."""
    from test_claude_v1194 import NOW, _calc, _hist, _live

    hist = _hist()
    out = _calc(hist, _live(high=95.0, low=105.0, match_price=100.0), NOW)
    assert out is not None and len(out) == len(hist)
