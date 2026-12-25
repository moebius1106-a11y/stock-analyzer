"""R11.4：12/22 盤中全站巡檢修正。離線、合成資料。"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_tnx_feature_is_not_multiplied_twice():
    import next_day_forecast as nd
    us = [{"symbol": "TSM", "pct": 0.84, "bar_time": "x"}, {"symbol": "SOXX", "pct": -0.82, "bar_time": "x"},
          {"symbol": "NQ=F", "pct": 1.0, "bar_time": "x"},
          {"symbol": "^TNX", "unit": "%", "diff": 3.1, "pct": 0.0, "bar_time": "x"}]   # diff 已是 bps
    fn = getattr(nd._fetch_forecast_snapshot, "__wrapped__", nd._fetch_forecast_snapshot)
    snap = fn(1, us)
    assert abs(snap["features"]["tnx_bp"] - 3.1) < 1e-9          # 舊版 310


def test_timeouts_do_not_trigger_long_cooldown():
    import market_live
    g = market_live.MisGate()
    for _ in range(3):
        g.report(False, "證交所連線逾時", blocked=False)
    assert g.state()["cooling"] is False                       # 舊版第 2 次逾時就冷卻 30 秒
    g.report(False, "證交所連線逾時", blocked=False)
    st_ = g.state()
    assert st_["cooling"] is True and st_["cool_left"] <= 15
    g.cool_until = 0
    g.report(True)
    assert g.soft == 0 and g.acquire(0)


def test_blocked_still_cools_down():
    import market_live
    g = market_live.MisGate()
    g.report(False, "HTTP 429", blocked=True)
    assert g.state()["cooling"] is True and g.state()["cool_left"] >= 25


def test_batch_uses_fewer_requests():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    assert "LIVE_BATCH_CHUNK = 55" in src and "batch_fn=fetch_twse_realtime_batch_live" in src
    assert "min(4.0, remaining*.7)" in src


def test_news_junk_filter():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    pat = re.search(r'junk = re\.compile\(r"(.+?)"\)', src).group(1)
    junk = re.compile(pat)
    assert junk.search("Corgi Bloomberg 3000 ETF (OOOO) 表現記錄 - Yahoo 財經")
    assert junk.search("SS SPDR Bloomberg 0-3 Year Euro (SEUAD.XD) 風險 - Yahoo 財經")
    assert not junk.search("彭博新聞午間分享 你會想知道的五件事 - Yahoo 財經")
    assert not junk.search("台積電ADR(TSM)大漲")


def test_wiring():
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert 'main_v.get("tone") in ("bad", "warn") and not is_downtrend' in app      # 下單卡不再給進場區間
    assert "以主結論為準：" in app and "改用零股" in app
    hub = (ROOT / "mobile_chip_hub.py").read_text(encoding="utf8")
    assert "盤中，但這一輪沒有從證交所取得五檔" in hub and "total_lots']:+,.0f}張" in hub
    nd = (ROOT / "next_day_forecast.py").read_text(encoding="utf8")
    assert "樣本外解釋力" in nd
    guide = (ROOT / "desk_ui" / "guide.py").read_text(encoding="utf8")
    assert "示意圖，數字不是即時行情" in guide and "67 檔" not in guide
    rep = (ROOT / "daily_warroom_report.py").read_text(encoding="utf8")
    assert "R15.5 一鍵戰報｜" in rep and "Top8 ✕" in rep
    assert "已過期，不是本週行情" in (ROOT / "macro_weekly_radar.py").read_text(encoding="utf8")
    assert "範例持股（不是您的帳戶）" in (ROOT / "ai_research_agents.py").read_text(encoding="utf8")


def test_futures_roll_window():
    from datetime import date
    import next_day_forecast as nd
    assert nd.futures_roll_window(date(2026, 12, 18)) and nd.futures_roll_window(date(2026, 12, 22))
    assert not nd.futures_roll_window(date(2026, 12, 23)) and not nd.futures_roll_window(date(2026, 12, 10))
    assert nd.futures_roll_window(date(2027, 3, 19)) and not nd.futures_roll_window(date(2027, 1, 5))


def test_sim_monitor_reads_twquant_v28_status():
    import sim_monitor_panel as sm
    data = {"time": "2026-12-22T12:16:53+08:00", "simulation": True,
            "books": {"real10_dt": {"label": "10 張真實規則帳", "track": "dt", "cash": 200000000000,
                                    "net_realized": -12345, "unrealized": 500, "positions": 1, "fills": 2, "rejects": 0}},
            "futures": {"equity": 500000000, "net_realized": 0, "halt_new": False},
            "recent": [{"kind": "FETCH_ERROR"}] * 3}
    v = sm.parse_auto_status_v28(data)
    row = v["rows"][0]
    assert row["現金（元）"] == 2_000_000_000 and row["已實現淨損益（元）"] == -123.45 and row["軌道"] == "當沖"
    assert v["fut_equity"] == 5_000_000 and v["kinds"]["FETCH_ERROR"] == 3
    bad = dict(data, books={"x": {"label": "x", "cash": None, "net_realized": 0, "unrealized": 0}})
    assert sm.parse_auto_status_v28(bad) is None and sm.parse_auto_status_v28({"plan": "A"}) is None


def _ratio(a, b):
    def lum(h):
        h = h.lstrip("#")
        r, g, bb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(bb)
    hi, lo = sorted([lum(a), lum(b)], reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_light_theme_text_colours_meet_aa():
    from desk_ui import entry, verdict
    pal = entry._pal(False)
    for k in ("ink", "sub", "mut", "up", "dn", "warn"):
        assert _ratio(pal[k], pal["card"]) >= 4.5, k
    for word, light, dark in verdict.TONE.values():
        assert _ratio(light, "#FFFFFF") >= 4.5 and _ratio(dark, "#0D1626") >= 4.5
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert ".tw-down { color: #047857;" in app
    rd = (ROOT / "research_desk.py").read_text(encoding="utf8")
    assert "#22c55e !important" not in rd and "#94a3b8 !important" not in rd


def test_discipline_gate_labels_and_roll_notes():
    tm = (ROOT / "tradermonty_suite.py").read_text(encoding="utf8")
    assert 'st.checkbox("✅' not in tm and "尚未勾選確認" in tm
    app = (ROOT / "app.py").read_text(encoding="utf8")
    assert "季月期貨換月週" in app and "換月週，漲跌含價差" in app
    assert '中..."' not in app
