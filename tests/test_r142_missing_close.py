"""R14.2：Yahoo 缺最近收盤日時用官方日報補；補不到就停止計算。合成資料，不連網。"""
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

import market_live as ml
from desk_ui import classic_job as J
from tests.test_claude_feedback_v1193 import _ns, _safe_float
from tests.test_r122_wave1 import APP, app_func

TPE = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 25, 3, 40, tzinfo=TPE)          # 休市日凌晨，最近收盤日是 12/24
DAY = date(2026, 12, 24)


def daily(end="2026-12-23", n=120, last=2065.0, tz="Asia/Taipei"):
    ix = pd.bdate_range(end=end, periods=n, tz=tz)
    c = np.linspace(1900, last, n)
    return pd.DataFrame(dict(Open=c, High=c + 10, Low=c - 10, Close=c, Volume=3e7), index=ix)


GOOD = {"2330.TW": (2100, 2140, 2095, 2120, 3e7, 2065)}


@pytest.mark.parametrize("tz", ["Asia/Taipei", "UTC", None])
def test_fill_adds_exactly_one_official_bar(tz):
    f = daily(tz=tz)
    out, day = ml.fill_official(f, "2330.TW", NOW, bars=GOOD)
    assert day == DAY and len(out) == len(f) + 1 and out.Close.iloc[-1] == 2120 and out.High.iloc[-1] == 2140
    pd.testing.assert_frame_equal(out.iloc[:-1], f, check_freq=False)
    assert ml.missing_close(f, NOW) == DAY and ml.missing_close(out, NOW) is None


@pytest.mark.parametrize("bars", [
    {}, {"2317.TW": GOOD["2330.TW"]},
    {"2330.TW": (2100, 2140, 2095, 2120, 3e7, 2040)},                  # 參考價接不上（除權息）
    {"2330.TW": (2100, 2110, 2095, 2120, 3e7, 2065)},                  # 收盤高於最高價
    {"2330.TW": (2100, 2140, 2095, 2120, 0, 2065)},                    # 沒有成交
    {"2330.TW": (2100, None, 2095, 2120, 3e7, 2065)},
    {"2330.TW": (2100, float("nan"), 2095, 2120, 3e7, 2065)},
])
def test_unverified_bar_is_never_used(bars):
    f = daily()
    out, day = ml.fill_official(f, "2330.TW", NOW, bars=bars)
    assert day is None and out is f


def test_more_than_one_missing_day_or_complete_frame_is_untouched():
    for end in ("2026-12-22", "2026-12-24"):
        f = daily(end=end)
        assert ml.fill_official(f, "2330.TW", NOW, bars=GOOD) == (f, None) or ml.fill_official(f, "2330.TW", NOW, bars=GOOD)[1] is None


def test_sources_by_market(monkeypatch):
    sheet = dict(day="2026-12-24", stocks={"2330.TW": (2120, 2065)}, bars={"2330.TW": dict(Open=2100, High=2140, Low=2095, Close=2120, Volume=3e7)})
    monkeypatch.setattr(ml, "_closing_sheet", lambda d: sheet)
    monkeypatch.setattr(ml, "_closing_otc", lambda d: {"6488": (500.0, 520.0, 495.0, 510.0, 1e6, 10.0)})
    assert ml.fill_official(daily(), "2330.TW", NOW)[1] == DAY
    out, day = ml.fill_official(daily(last=500.0 + 0), "6488.TWO", NOW)
    assert day == DAY and out.Close.iloc[-1] == 510
    monkeypatch.setattr(ml, "_closing_sheet", lambda d: {**sheet, "day": "2026-12-23"})
    assert ml.fill_official(daily(), "2330.TW", NOW)[1] is None
    monkeypatch.setattr(ml, "_closing_sheet", lambda d: {})
    assert ml.fill_official(daily(), "2330.TW", NOW)[1] is None


def test_otc_only_asks_tpex():
    urls = []
    J.official_day(DAY, get=lambda u: urls.append(u) or {}, markets=("tpex",))
    assert len(urls) == 1 and "tpex" in urls[0]


def fetch(raw, bars, now=NOW, ticker="2330.TW"):
    class YF:
        class Ticker:
            def __init__(self, t): pass
            def history(self, **k): return raw.copy()

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None): return now.astimezone(tz) if tz else now
    old = ml.fill_official
    ml.fill_official = lambda f, s, n: old(f, s, n, bars=bars)
    try:
        return _ns("fetch_and_calc", "wilder_smooth", extra={"yf": YF, "datetime": Clock, "fetch_twse_realtime": lambda t: None,
                                                              "safe_float": _safe_float})["fetch_and_calc"](ticker)
    finally:
        ml.fill_official = old


def test_diagnosis_uses_official_close_and_recomputes():
    raw = daily()
    raw.loc[pd.Timestamp("2026-12-24", tz="Asia/Taipei")] = [2100, 2140, 2095, np.nan, 3e7]     # Yahoo 給了日期但沒有收盤
    for r in (daily(), raw):
        df = fetch(r, GOOD)
        assert df.Close.iloc[-1] == 2120 and df.attrs["official_close"] == "2026-12-24"
        assert df.MA20.iloc[-1] == pytest.approx(df.Close.iloc[-20:].mean())
        assert app_func("missing_close_text", datetime=datetime)("2330.TW", df, NOW) == ""


def test_diagnosis_stops_when_close_is_missing():
    df = fetch(daily(), {})
    text = app_func("missing_close_text", datetime=datetime)
    t = text("2330.TW", df, NOW)
    assert "official_close" not in df.attrs and "★待核對" in t and "12/24" in t and "12/23" in t and "已停止計算" in t
    assert "2065" not in t
    assert text("NVDA", df, NOW) == "" and text("2330.TW", None, NOW) == ""


def test_intraday_hole_is_detected():
    """盤中：今天的即時價接上了，但前一個交易日缺漏，仍要停止。"""
    f = daily(end="2026-12-23")
    f.loc[pd.Timestamp("2026-12-28", tz="Asia/Taipei")] = [2100, 2140, 2095, 2130, 1e7]
    assert ml.missing_close(f, datetime(2026, 12, 28, 10, tzinfo=TPE)) == DAY


def test_wiring():
    assert "or missing_close_text(cur_t, df_stk)" in APP
    assert APP.count("if missing_close_text(code, df_stk):") == 2
