"""R8：盤勢脈動面板。合成資料、離線。"""
from __future__ import annotations

import re
from pathlib import Path

from desk_ui import pulse

ROOT = Path(__file__).resolve().parents[1]


def _dash(**kw):
    d = {"twii_price": 38437.38, "twii_chg": 170.15, "twii_pct": 0.44, "twii_high": 38500.0, "twii_low": 38200.0,
         "twii_open": 38300.0, "ex_fin_price": 31000.0, "ex_fin_pct": 0.30, "otc_price": 260.0, "otc_pct": 0.84,
         "turnover_billion": 1800.0, "bid_lots": 600000, "ask_lots": 400000, "avg_bid_lots": 3.1, "avg_ask_lots": 2.7,
         "up_count": 600, "down_count": 300, "flat_count": 100, "limit_up": 12, "limit_down": 2,
         "market_phase": "🟢 盤中即時連線證交所撮合中", "data_time": "2026-12-18 10:15:00"}
    d.update(kw)
    return d


def test_components_are_transparent_and_bounded():
    comp = pulse.components(_dash())
    assert round(comp["breadth"][0], 1) == 66.7 and "上漲家數占漲跌家數 67%" in comp["breadth"][1]
    assert comp["force"][0] == 60.0
    assert round(comp["position"][0], 1) == 79.1
    assert comp["small"][0] == 60.0 and "+0.40" in comp["small"][1]
    s, _ = pulse.score(_dash())
    expected = (66.667 * .35 + 60 * .25 + 79.126 * .25 + 60 * .15)
    assert abs(s - expected) < 0.05
    extreme = pulse.components(_dash(twii_price=99999, otc_pct=40.0))
    assert extreme["position"][0] == 100.0 and extreme["small"][0] == 100.0


def test_missing_data_redistributes_or_withholds_score():
    s, comp = pulse.score(_dash(bid_lots=None, ask_lots=None, otc_price=0))
    assert set(comp) == {"breadth", "position"}
    assert abs(s - (66.667 * .35 + 79.126 * .25) / .60) < 0.05
    none, comp = pulse.score(_dash(up_count=None, bid_lots=None, otc_price=0, twii_high=0))
    assert none is None and len(comp) < 2
    html = pulse.pulse_html({}, _dash(up_count=None, bid_lots=None, otc_price=0, twii_high=0))
    assert "★待核對" in html and "資料不足兩項" in html


def test_projection_only_intraday_after_15_minutes():
    assert pulse.projected_turnover(_dash(), 75) == 1800 / (75 / 270)
    assert pulse.projected_turnover(_dash(), 10) is None
    assert pulse.projected_turnover(_dash(market_phase="🟡 收盤結算中"), 200) is None
    assert pulse.projected_turnover(_dash(turnover_billion=0), 100) is None
    html = pulse.pulse_html({}, _dash(), minutes_since_open=75)
    assert "依目前速度推估全日約 6,480 億（推估，非實際）" in html


def test_panel_answers_each_question_with_source_and_time():
    html = pulse.pulse_html({}, _dash())
    for q in ("簡易盤勢分數", "上漲是普遍還是少數？", "買盤還是賣盤積極？", "指數在今天區間的哪裡？",
              "權值股還是中小型強？", "量能夠不夠？"):
        assert q in html
    assert "資料來源：證交所 MIS 大盤統計 · 資料時間 2026-12-18 10:15:00" in html
    assert "不是預測" in html and "<script" not in html
    assert "漲停 12 家　跌停 2 家" in html and 'aria-valuenow="60"' in html


def test_updates_animate_only_when_values_change():
    s = {}
    first = pulse.pulse_html(s, _dash())
    assert "lm-flash" not in first and first == pulse.pulse_html(s, _dash())
    moved = pulse.pulse_html(s, _dash(up_count=650, twii_price=38450.0))
    assert "lm-flash-up-b" in moved
    css = moved.split("@media (prefers-reduced-motion:no-preference){", 1)
    assert len(css) == 2 and "transition" not in css[0].split("<style>")[1]
    assert "@starting-style" in css[1]


def test_taiwan_colours_and_escaping():
    html = pulse.pulse_html({}, _dash(market_phase="<b>x</b>", data_time="<i>t</i>"))
    assert "<b>x</b>" not in html and "&lt;i&gt;t&lt;/i&gt;" in html
    down = pulse.pulse_html({}, _dash(twii_chg=-50.0, twii_pct=-0.2))
    assert "#037d58" in down.split("指數在今天區間的哪裡？", 1)[1].split("</section>")[0]


def test_live_watch_wires_pulse_fragment():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    assert "@st.fragment(run_every=15)" in src and "def _market_pulse():" in src
    assert "_pulse.pulse_html(st.session_state, fetch_twse_market_dashboard()" in src
    assert re.search(r"@st\.cache_data\(ttl=15[^)]*\)\s*\ndef fetch_twse_market_dashboard", src.replace("\r", ""))
