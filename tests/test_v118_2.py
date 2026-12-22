"""V11.8.2 回歸測試：交易日曆過期判斷、深色圖表、RSI 配色。離線、合成資料。"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import stock_analysis_v117 as S  # noqa: E402


def _contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        h = h.lstrip("#")
        c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    la, lb = sorted([lum(a), lum(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)


# ---------------------------------------------------------------- 交易日曆
@pytest.mark.parametrize("last,today", [
    ("2026-02-11", date(2026, 2, 17)),   # 春節休市中（V11.8.1 誤判 age=6）
    ("2026-02-11", date(2026, 2, 23)),   # 春節後首個交易日早盤（V11.8.1 誤判 age=12）
    ("2027-02-01", date(2027, 2, 11)),   # 2027 春節（V11.8.1 誤判 age=10）
    ("2026-12-11", date(2026, 12, 14)),  # 週五 → 下週一早盤
])
def test_holidays_are_not_reported_as_stale(last, today):
    assert S.is_date_stale(last, today=today)[0] is False


@pytest.mark.parametrize("last,today", [
    ("2026-12-07", date(2026, 12, 14)),  # 缺 12/8–12/11 四個交易日：真的停牌或資料中斷
    ("2026-12-18", date(2026, 12, 13)),  # 未來日期
    ("bad", date(2026, 12, 13)),
])
def test_real_gaps_are_still_stale(last, today):
    assert S.is_date_stale(last, today=today)[0] is True


def test_no_false_stale_anywhere_in_2026_2027():
    d, last, false = date(2026, 1, 5), None, []
    while d <= date(2027, 12, 31):
        if last is not None and S.is_date_stale(last.isoformat(), today=d)[0]:
            false.append(d)
        if d.weekday() < 5 and d.isoformat() not in S.TW_MARKET_CLOSURES:
            last = d
        d += timedelta(days=1)
    assert false == []


def test_years_without_calendar_fall_back_to_calendar_days():
    assert S.missed_trading_days("2028-03-01", today=date(2028, 3, 10)) is None
    assert S.is_date_stale("2028-03-01", today=date(2028, 3, 10))[0] is True   # 9 天 > STALE_DAYS
    assert S.is_date_stale("2028-03-08", today=date(2028, 3, 10))[0] is False


def test_closure_list_is_weekdays_only_and_covers_lunar_new_year():
    assert all(date.fromisoformat(d).weekday() < 5 for d in S.TW_MARKET_CLOSURES)
    assert {"2026-02-16", "2026-02-17", "2027-02-08", "2027-02-09"} <= S.TW_MARKET_CLOSURES


# ---------------------------------------------------------------- 圖表（dataviz）
def test_rsi_colour_passes_contrast_on_both_themes():
    src = (ROOT / "stock_analysis_v117.py").read_text(encoding="utf8")
    line = next(l for l in src.splitlines() if 'name="RSI"' in l and "Scatter" in l)
    colour = line.split('color="')[1][:7]
    assert _contrast(colour, "#FFFFFF") >= 3.0 and _contrast(colour, "#0B1120") >= 3.0, colour


def test_dark_chart_is_not_overridden_by_streamlit_theme():
    src = (ROOT / "stock_analysis_v117.py").read_text(encoding="utf8")
    assert "theme=None" in src
    assert 'paper_bgcolor="#0B1120" if dark else "#FFFFFF"' in src
