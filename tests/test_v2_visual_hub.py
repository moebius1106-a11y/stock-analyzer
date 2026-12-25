"""R13.8 全站股票查詢 3 秒體檢與量化視覺化引擎（desk_ui/visual_hub.py）離線單元測試。"""
from __future__ import annotations

from pathlib import Path
import re

import pandas as pd

from desk_ui import visual_hub as vh

ROOT = Path(__file__).resolve().parents[1]


def test_visual_hub_html_components_light_and_dark():
    from desk_ui import external_score as xs

    ind = {
        "sma": {"score": -1, "value": "2,147.25 / 2,280.25"},
        "macd": {"score": 1, "value": "-36.56（訊號 -23.12）"},
        "rsi": {"score": 0, "value": "47.4"},
        "obv": {"score": 2, "value": "近 5 日 +17.9%（-198,312 張）"},
    }
    cats = {"趨勢類": -0.33, "動能類": 0.33, "波動與風險類": 0.0, "成交量與資金類": 0.5}
    rules = [
        {"name": "突破月線", "triggered": True, "badge": "量能確認", "note": "站上 20MA"},
        {"name": "低檔背離", "triggered": False, "note": "尚未觸發"},
    ]
    exp = {"risk_score": 55, "light": "🟡 黃燈", "posture": "謹慎", "cash_band": "30%～35%", "tw_ftd": "正常", "updated_at": "2026-12-24"}
    turb_ok = {"has_data": True, "turbulence_score": 1.4, "regime_label": "溫和震盪", "annualized_vol_5d_pct": 18.2, "annualized_vol_60d_pct": 15.1}

    for dark in (False, True):
        sc = vh.stock_scorecard_html(label="2330 台積電", score=82, close=2120, stop_loss=1980, target_price=2330, ma20=2050, dark=dark)
        assert "cl-needle" in sc and "2,120.00" in sc and "1,980.00" in sc and "月線之上" in sc
        sc_na = vh.stock_scorecard_html(label="測試", score=None, close=100, stop_loss=None, target_price=None, no_stop=True, dark=dark)
        assert "★待核對" in sc_na

        ip = vh.indicator_score_panel_html(7.0, 3.3, ind, overnight_score=21.8, paused=False, dark=dark)
        assert "偏多指標 <b>2</b>" in ip and "偏空指標 <b>1</b>" in ip
        assert "+7.0" in ip and "53.5" not in ip and "美股隔夜" in ip and "方向不明，先觀望" in ip

        cw = vh.category_weights_html(cats, xs.CATEGORIES, dark=dark)
        assert "趨勢類" in cw and "動能類" in cw and "波動與風險類" in cw and "成交量與資金類" in cw and "貢獻" in cw

        ib = vh.indicators_bar_html(ind, {"sma": "均線", "macd": "MACD", "rsi": "RSI", "obv": "OBV"}, dark=dark)
        assert "均線" in ib and "cl-meter-fill" in ib
        assert "2,147.25 / 2,280.25" in ib and "-36.56" in ib and "近 5 日 +17.9%" in ib and "（訊" not in ib
        rr = vh.risk_ruler_html(100.0, 92.0, 94.0, 116.0, dark=dark)
        assert "固定停利 (+16%)" in rr and "固定停損 (-8%)" in rr
        rc = vh.rule_cards_html(rules, kind="entry", dark=dark)
        assert "已觸發" in rc and "量能確認" in rc

        tg = vh.turbulence_gauge_html("台股亂流", turb_ok, dark=dark)
        assert "1.40" in tg and "cl-needle" in tg
        assert "★待核對" in vh.turbulence_gauge_html("離線", {"has_data": False}, dark=dark)

        cb = vh.circuit_breaker_bars_html(-1.5, -3.0, -4.0, dark=dark)
        assert "單日回撤警戒" in cb and "單月回撤警戒" in cb

        tr = vh.top_risk_gauge_html(exp, dark=dark)
        assert "55 / 100" in tr and "cl-needle" in tr
        dp = vh.discipline_progress_html(4, 6, dark=dark)
        assert "4 / 6" in dp

    assert vh.REFRESH_REVISION == "11120-r152"


def test_visual_hub_all_plotly_charts_and_empty_safety():
    ind = {"ma": {"score": 2, "value": "多頭"}, "kd": {"score": -1, "value": "死叉"}}
    names = {"ma": "均線趨勢", "kd": "KD 隨機"}
    scr_df = pd.DataFrame([
        {"代號": "2330", "名稱": "台積電", "本益比(PE)": 14.5, "殖利率(%)": 4.2, "外資近5日(張)": 8500, "外資連買(日)": 4},
        {"代號": "2317", "名稱": "鴻海", "本益比(PE)": 12.0, "殖利率(%)": 5.1, "外資近5日(張)": -3200, "外資連買(日)": 0},
    ])
    sens = [
        {"WACC \\ g": "8.0%", "2.0%": 1250, "2.5%": 1350, "3.0%": 1480},
        {"WACC \\ g": "9.0%", "2.0%": 1080, "2.5%": 1150, "3.0%": 1240},
    ]
    dcf_items = [
        {"code": "2330", "name": "台積電", "dcf_status": "OK", "upside_pct": 18.5},
        {"code": "2454", "name": "聯發科", "dcf_status": "OK", "upside_pct": -6.2},
    ]
    leaders = [{"ticker": "2330.TW", "canslim_score": 88, "is_stage2": True}, {"ticker": "2317.TW", "canslim_score": 65, "is_stage2": False}]
    ratios = {"RSP_vs_SPY_市場廣度": 1.2, "HYG_vs_LQD_信用風險偏好": -0.6}
    atr_rows = [{"標的代碼": "2330.TW", "ATR 波動佔比(%)": 2.4, "建議防插針警示下緣": 1990}]
    bt_lab = {
        "has_data": True,
        "in_sample": {"cum_ret_pct": 14.0, "max_drawdown_pct": -7.5},
        "out_of_sample": {"cum_ret_pct": 9.5, "max_drawdown_pct": -5.2},
        "full_period": {"cum_ret_pct": 24.8, "max_drawdown_pct": -7.5},
    }
    exit_plan = {"ok": True, "symbol": "2330.TW", "price": 2120, "ma10": 2080, "ma20": 2040, "stop_15atr": 2030, "stop_20atr": 1995, "main_stop": 1980}
    div_df = pd.DataFrame([{"標的": "0056", "總分": 82}, {"標的": "00878", "總分": 78}])
    stress = {"has_data": True, "cash_ntd": 300000, "holdings_breakdown": [{"name": "台積電", "value_ntd": 450000, "beta": 1.25}]}
    jdf = pd.DataFrame([{"標的代碼": "2330.TW", "淨損益(元)": 12000}, {"標的代碼": "2454.TW", "淨損益(元)": -5000}])
    rounds = pd.DataFrame([{"day": "12/22", "net": 3200}, {"day": "12/23", "net": -1100}])
    vp = pd.DataFrame([{"成交價": 100.0, "成交股數": 50000}, {"成交價": 101.0, "成交股數": 120000}])

    for dark in (False, True):
        assert vh.plotly_10_indicators_fig(ind, names, dark=dark) is not None
        assert vh.plotly_risk_ruler_fig(100.0, 92.0, 94.0, 116.0, dark=dark) is not None
        assert vh.plotly_screener_quadrant_fig(scr_df, dark=dark) is not None
        assert vh.plotly_screener_foreign_top_fig(scr_df, dark=dark) is not None
        assert vh.plotly_dcf_heatmap_fig(sens, 1100.0, dark=dark) is not None
        assert vh.plotly_dcf_upside_fig(dcf_items, dark=dark) is not None
        assert vh.plotly_canslim_top_fig(leaders, dark=dark) is not None
        assert vh.plotly_macro_regime_ratios_fig(ratios, dark=dark) is not None
        assert vh.plotly_atr_buffer_fig(atr_rows, dark=dark) is not None
        assert vh.plotly_is_oos_backtest_fig(bt_lab, dark=dark) is not None
        assert vh.plotly_exit_ladder_fig(exit_plan, dark=dark) is not None
        assert vh.plotly_vol_compare_fig(22.0, 18.0, 15.0, dark=dark) is not None
        assert vh.plotly_dividend_rank_fig(div_df, dark=dark) is not None
        assert vh.plotly_portfolio_donut_fig(stress, dark=dark) is not None
        assert vh.plotly_stress_impact_fig(stress, dark=dark) is not None
        assert vh.plotly_journal_pnl_fig(jdf, dark=dark) is not None
        assert vh.plotly_next_day_bell_fig(0.004, 0.012, (-0.008, 0.016), dark=dark) is not None
        assert vh.plotly_sim_equity_fig(rounds, "net", dark=dark) is not None
        assert vh.plotly_volume_profile_fig(vp, dark=dark) is not None

    # Empty / None safety
    assert vh.plotly_10_indicators_fig({}, {}) is None
    assert vh.plotly_screener_quadrant_fig(pd.DataFrame()) is None
    assert vh.plotly_dcf_heatmap_fig([]) is None
    assert vh.plotly_canslim_top_fig([]) is None
    assert vh.plotly_next_day_bell_fig(0.0, 0.0, (0.0, 0.0)) is None
    assert vh.plotly_volume_profile_fig(pd.DataFrame()) is None
    assert not re.search(r"border-left\s*:\s*[2-9](?:\.\d+)?px\s+solid", (ROOT / "desk_ui" / "visual_hub.py").read_text(encoding="utf-8"))
