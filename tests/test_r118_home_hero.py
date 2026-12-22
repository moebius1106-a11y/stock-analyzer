"""R11.8 首頁大盤目標價與回檔機率：合成資料、不連網。"""
from datetime import date
from pathlib import Path

from desk_ui import daily_levels as dl
from test_r115_daily_levels import _frame
from test_r117_day_levels import EVE, NOON


def _r(now):
    return dl.compute(_frame(start=38000.0), now=now, index=True)


def test_pull_probabilities_match_history():
    f = _frame(start=38000.0)
    r = dl.compute(f, now=EVE, index=True)
    t = f.tail(60)
    for x, p in r["pull_prob"].items():
        assert abs(p - (((t["high"] - t["close"]) / t["high"] * 100) >= x).mean() * 100) < 1e-9
    v = list(r["pull_prob"].values())
    assert v == sorted(v, reverse=True)


def test_hero_intraday_and_after_close():
    a, b = _r(NOON), _r(EVE)
    h = dl.hero_html(a, dict(price=38000.0, time="12:00:00", status="盤中"))
    assert "大盤今日目標價與回檔機率（12/22）" in h and "盤中" in h and "不是保證" in h
    assert f"{a['levels']['R1']:,.0f}" in h and f"機率 {a['rates']['S1']:.0f}%" in h
    h = dl.hero_html(b)
    assert "大盤下一交易日目標價與回檔機率（12/23）" in h and f"今日 {a['levels']['R1']:,.0f}：" in h


def test_preopen_missing_and_loading():
    r = dl.compute(_frame(start=38000.0).iloc[:-1], now=NOON.replace(hour=8), index=True)
    h = dl.hero_html(r)
    assert "大盤今日" in h and "觸及" not in h
    assert "★待核對" in dl.hero_html(None) and "載入中" in dl.hero_html(None, loading=True)


def test_next_session_skips_holiday_and_weekend():
    assert dl.next_session(date(2026, 12, 22)) == date(2026, 12, 23)
    assert dl.next_session(date(2026, 12, 24)) == date(2026, 12, 28)      # 12/25 休市＋週末


def test_lean_text():
    assert "高於碰到上檔" in dl.lean_text({"R1": 37, "S1": 53})
    assert "高於跌到回檔" in dl.lean_text({"R1": 60, "S1": 40}) and "相近" in dl.lean_text({"R1": 50, "S1": 53})


def test_home_only_and_above_navigation():
    app = (Path(dl.__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    i = app.index("    _home_index_hero()\n")
    assert app.rindex('main_mode == "mobile_chip_live":', 0, i) > app.index("_market_strip = st.empty()") and i < app.index("_NAV_GROUPS = {")
