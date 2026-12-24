"""R13.7 跨市場 10 頁宏觀研究台（週報雷達即時化 ＋ 全 10 頁互動 Plotly 圖表 ＋ FRED 自動備援）離線單元測試。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

import numpy as np
import pandas as pd

from desk_ui import macro_desk_ui as mdui
import macro_weekly_radar as mwr
import research_desk as rd

ROOT = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))


def test_macro_desk_ui_html_components_light_and_dark():
    for dark in (False, True):
        s_live = mdui.live_status_strip_html(9, 9, "2026-12-24", "2026-12-24 10:00 CST", dark=dark)
        assert "9/9 即時連線" in s_live and "2026-12-24" in s_live and "cl-live-dot" in s_live
        s_off = mdui.live_status_strip_html(0, 9, "★待核對", "2026-12-24 10:00 CST", dark=dark)
        assert "離線／★待核對" in s_off

        th = mdui.thermometer_hero_html(
            "⚖️", "中性（震盪精選）", "多空拉鋸", 0,
            breadth_text="6/11", breadth_pct=54.5, vix_price=21.2, updated_at="2026-12-24 10:00 CST", dark=dark,
        )
        assert "cl-needle" in th and "6/11" in th and "21.20" in th

        d_live = mdui.defense_card_html(
            "標普 500", 7120.5, 7000.0, 7037.0, guard_text="🟢 暫守", guard_tone="dn",
            ma20=7080.0, ma60=6950.0, note="測試", dark=dark,
        )
        assert "7,120.5" in d_live and "即時 20MA：7,080.0" in d_live
        d_off = mdui.defense_card_html(
            "標普 500", None, 7000.0, 7037.0, guard_text="⚪ ★待核對", guard_tone="acc", dark=dark,
        )
        assert "★待核對" in d_off and "7,066" not in d_off

        evs = [{"label": "12/25 (五)", "event": "休市", "impact": "休市", "countdown": "明天", "watch": "注意留倉"}]
        ev_html = mdui.upcoming_events_html(evs, dark=dark)
        assert "nh-ec-grid" in ev_html and "明天" in ev_html
        assert "★待核對" in mdui.upcoming_events_html([], dark=dark)

        r52 = mdui.range_52w_bar_html(150.0, 100.0, 200.0, currency="USD", dark=dark)
        assert "50%" in r52
        assert "★待核對" in mdui.range_52w_bar_html(100.0, 100.0, 100.0, dark=dark)

        hc = mdui.data_health_cards_html(
            [{"name": "雷達", "status": "ok", "source": "YF", "detail": "9/9"}, {"name": "FRED", "status": "warn", "source": "備援", "detail": "OK"}],
            dark=dark,
        )
        assert "即時連線" in hc and "部分缺失" in hc

    assert mdui.REFRESH_REVISION == "11120-r142"


def test_macro_desk_ui_plotly_charts_and_empty_guards():
    idx = pd.date_range("2026-10-01", periods=30, freq="B")
    ydf = pd.DataFrame({"10Y美債": np.linspace(4.5, 5.0, 30), "2Y美債": np.linspace(4.2, 4.8, 30), "10Y-2Y利差": np.linspace(0.3, 0.2, 30)}, index=idx)
    sec_df = pd.DataFrame([
        {"類股": "半導體 (SOXX)", "單日%": 1.2, "5日%": 3.5, "20日%": 6.4},
        {"類股": "公用事業 (XLU)", "單日%": -0.4, "5日%": -1.1, "20日%": -2.3},
    ])
    rel_df = pd.DataFrame({"Date": idx, "2330.TW": np.linspace(0, 8, 30), "加權指數": np.linspace(0, 3, 30)})
    bench_rows = [
        {"name": "標普 500", "day_pct": 0.4, "week_pct": 1.2},
        {"name": "WTI 原油", "day_pct": -1.1, "week_pct": -3.4},
    ]
    adr_rows = [{"公司": "台積電", "ADR代碼": "TSM", "折溢價%": 12.5}, {"公司": "中華電", "ADR代碼": "CHT", "折溢價%": -0.8}]

    for dark in (False, True):
        assert mdui.plotly_spx_5d_shock_fig(["12/18", "12/19", "12/22"], [-1.2, 0.5, 0.8], dark=dark) is not None
        assert mdui.plotly_global_9assets_fig(bench_rows, dark=dark) is not None
        assert mdui.plotly_yield_curve_fig(ydf, dark=dark) is not None
        assert mdui.plotly_yield_spread_fig(ydf, dark=dark) is not None
        assert mdui.plotly_sector_rotation_fig(sec_df, "20日%", dark=dark) is not None
        assert mdui.plotly_stock_relative_fig(rel_df, "2330.TW", "加權指數", dark=dark) is not None
        assert mdui.plotly_dual_currency_bar_fig(12000, -3500, 8500, dark=dark) is not None
        assert mdui.plotly_adr_premium_fig(adr_rows, dark=dark) is not None
        assert mdui.plotly_tax_savings_fig(1000.0, dark=dark) is not None

    assert mdui.plotly_spx_5d_shock_fig([], []) is None
    assert mdui.plotly_global_9assets_fig([]) is None
    assert mdui.plotly_yield_curve_fig(pd.DataFrame()) is None
    assert mdui.plotly_sector_rotation_fig(pd.DataFrame()) is None
    assert mdui.plotly_adr_premium_fig([]) is None


def test_tab0_live_events_filter_expired_and_no_stale_1218_rule(monkeypatch):
    now = datetime(2026, 12, 24, 14, 0, tzinfo=TPE)
    evs = mwr.get_live_macro_events(now_dt=now, limit=6)
    assert evs, "2026-12-24 應列出後續聖誕／元旦／1 月總經事件"
    assert all("12/16" not in e["label"] and "12/17" not in e["label"] and "12/18" not in e["label"] for e in evs)
    assert all(e.get("countdown") for e in evs)

    mwr.fetch_global_weekly_radar_snapshot.clear()
    monkeypatch.setattr(
        mwr,
        "_fetch_asset_window_raw",
        lambda sym: {
            "ok": True,
            "symbol": sym,
            "price": 7100.0 if sym == "^GSPC" else 50000.0 if sym == "BTC-USD" else 22.0,
            "day_pct": 0.4,
            "week_pct": 1.1,
            "daily_rets": [-0.3, 0.2, 0.5, 0.3, 0.4],
            "daily_dates": ["12/18", "12/19", "12/22", "12/23", "12/24"],
            "week_streak": 2,
            "ma20": 7050.0,
            "ma60": 6900.0,
            "low20": 6980.0,
            "high20": 7150.0,
            "last_date": "2026-12-24",
        },
    )
    snap = mwr.fetch_global_weekly_radar_snapshot()
    mwr.fetch_global_weekly_radar_snapshot.clear()
    assert snap["live_count"] == snap["total_count"] == 9
    assert snap["latest_trade_date"] == "2026-12-24"
    assert "12/18" not in snap["tw_rule"]
    assert "12/18 – 12/24" in snap["live_period"]


def test_tab2_yield_curve_falls_back_to_yahoo_when_fred_fails(monkeypatch):
    rd._fetch_yield_curve_pack.clear()
    monkeypatch.setattr(rd, "_fetch_fred_series", lambda sid: None)
    idx = pd.date_range("2026-11-01", periods=25, freq="B")
    monkeypatch.setattr(
        rd,
        "_fetch_hist_raw",
        lambda sym, period="1y": pd.DataFrame({"Close": np.full(25, 5.03 if sym == "^TNX" else 4.82)}, index=idx),
    )
    yc = rd._fetch_yield_curve_pack()
    rd._fetch_yield_curve_pack.clear()
    assert yc["ok"] is True and yc["is_fallback"] is True
    assert "Yahoo Finance" in yc["source"]
    assert round(float(yc["ydf"]["10Y-2Y利差"].iloc[-1]), 2) == 0.21


def test_tab7_adr_offline_is_honest_no_fake_33(monkeypatch):
    rd._fetch_adr_premiums.clear()
    monkeypatch.setattr(rd, "_fetch_hist_raw", lambda sym, period="5d": None)
    fx, is_live, rows = rd._fetch_adr_premiums(None)
    rd._fetch_adr_premiums.clear()
    assert fx is None and is_live is False
    assert all(r["折溢價%"] is None for r in rows)


def test_macro_files_follow_quiet_precision_css_contract():
    for rel in ("macro_weekly_radar.py", "research_desk.py", "desk_ui/clarity.css"):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        assert not re.search(r"border-left\s*:\s*[2-9](?:\.\d+)?px\s+solid", txt), rel
    rd_txt = (ROOT / "research_desk.py").read_text(encoding="utf-8")
    assert "本頁所有數據均經即時" not in rd_txt
    assert "#22c55e !important" not in rd_txt and "#94a3b8 !important" not in rd_txt
