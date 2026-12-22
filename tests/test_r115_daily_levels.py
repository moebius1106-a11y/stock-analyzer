"""R11.5 每日目標價與回檔數據：合成日 K，不連網、不寫 data/。"""
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from desk_ui import daily_levels as dl

TPE = timezone(timedelta(hours=8))


def _frame(n=120, seed=3, start=500.0):
    rng = np.random.default_rng(seed)
    c = start * np.exp(np.cumsum(rng.normal(0, 0.015, n)))
    o = c * (1 + rng.normal(0, 0.004, n))
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.008, n)))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.008, n)))
    d = pd.bdate_range(end="2026-12-22", periods=n)
    return pd.DataFrame({"date": [x.strftime("%y/%m/%d") for x in d], "open": o, "high": h, "low": l,
                         "close": c, "volume": 1000.0})


def test_pivots_formula():
    p = dl.pivots(110, 90, 100)
    assert p == {"P": 100.0, "R1": 110.0, "R2": 120.0, "S1": 90.0, "S2": 80.0}


def test_tick_rounding_and_limits():
    assert dl.tick_size(9.99) == 0.01 and dl.tick_size(49) == 0.05 and dl.tick_size(99) == 0.1
    assert dl.tick_size(499) == 0.5 and dl.tick_size(999) == 1.0 and dl.tick_size(2145) == 5.0
    assert dl.tick_size(60, is_etf=True) == 0.05 and dl.tick_size(40, is_etf=True) == 0.01
    lv = dl._bounded({"R2": 200.0, "S2": 10.0, "R1": 101.37, "S1": 98.63, "P": 100.0}, 100.0, False)
    assert lv["R2"] == 110.0 and lv["S2"] == 90.0          # 不超過漲跌停 ±10%
    assert lv["R1"] == 101.0 and lv["S1"] == 98.7          # 100 元以上升降單位 0.5；上檔往下、下檔往上取整


def test_intraday_uses_previous_completed_bar():
    f = _frame()
    now = datetime(2026, 12, 22, 11, 0, tzinfo=TPE)
    r = dl.compute(f, now=now, live_price=float(f["close"].iloc[-1]))
    assert r["intraday"] and r["target_day"] == "今日"
    b = f.iloc[-2]
    exp = dl._bounded(dl.pivots(b["high"], b["low"], b["close"]), b["close"], False)
    assert r["levels"] == exp and r["today"] is not None
    assert r["samples"] == 60 and 0 <= r["rates"]["R1"] <= 100


def test_after_close_targets_next_day():
    f = _frame()
    r = dl.compute(f, now=datetime(2026, 12, 22, 15, 0, tzinfo=TPE))
    assert not r["intraday"] and r["target_day"] == "下一交易日" and r["today"] is None
    assert str(r["base_day"]) == "2026-12-22"


def test_hit_rates_match_manual_count():
    f = _frame(n=80)
    r = dl.compute(f, now=datetime(2026, 12, 23, 8, 0, tzinfo=TPE), lookback=60)
    assert r["target_day"] == "今日"
    hits = 0
    for i in range(len(f) - 60, len(f)):
        b, d = f.iloc[i - 1], f.iloc[i]
        lv = dl._bounded(dl.pivots(b["high"], b["low"], b["close"]), b["close"], False)
        hits += d["high"] >= lv["R1"]
    assert abs(r["rates"]["R1"] - hits / 60 * 100) < 1e-9


def test_pullback_stats_and_today_deep_flag():
    f = _frame()
    f.loc[f.index[-1], "high"] = f["close"].iloc[-1] * 1.08
    r = dl.compute(f, now=datetime(2026, 12, 22, 12, 0, tzinfo=TPE), live_price=float(f["close"].iloc[-1]))
    assert r["pull_close"]["median"] <= r["pull_close"]["p80"]
    assert r["today"]["pull"] > 6 and r["today"]["deep"]
    assert r["swing"]["current"] is not None and 0 <= r["swing"]["rank"] <= 100


def test_insufficient_or_bad_data_returns_none():
    assert dl.compute(None) is None
    assert dl.compute(pd.DataFrame({"close": [1.0]})) is None
    bad = _frame(n=3)
    bad[["open", "high", "low", "close"]] = -1
    assert dl.compute(bad) is None
    assert "★待核對" in dl.html(None)


def test_html_and_summary_are_long_only_and_disclaimed():
    f = _frame()
    r = dl.compute(f, now=datetime(2026, 12, 22, 12, 0, tzinfo=TPE))
    out = dl.html(r, main_stop=r["levels"]["S1"])
    assert "不是買賣建議" in out and "不做空" in out and "主防守價" in out
    assert "#C8233F" in out and "#037D58" in out             # 紅上綠下
    for bad in ("放空", "融券", "做空進場"):
        assert bad not in "".join(dl.summary_lines(r))
    assert any("低於主防守價" in x for x in dl.summary_lines(r, main_stop=r["levels"]["S1"]))


def test_wired_into_stock_and_diagnosis_pages():
    from pathlib import Path
    root = Path(dl.__file__).resolve().parents[1]
    assert "daily_levels as _dl" in (root / "mobile_chip_hub.py").read_text(encoding="utf-8")
    app = (root / "app.py").read_text(encoding="utf-8")
    assert "daily_levels as _dl" in app and 'mode_type in ("tw", "etf")' in app
