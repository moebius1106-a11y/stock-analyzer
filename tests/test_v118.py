"""V11.8 回歸測試：模組 44（stock_analysis_v117.py）。離線、只用合成資料。

執行：python -m pytest -q tests/test_v118.py
"""
from __future__ import annotations

import random
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import stock_analysis_v117 as S  # noqa: E402


def _bars(n=300, seed=7):
    r = random.Random(seed)
    p, out = 600.0, []
    for _ in range(n):
        o = p * (1 + r.gauss(0, 0.004))
        c = o * (1 + r.gauss(0.0005, 0.015))
        out.append(dict(open=o, high=max(o, c) * (1 + abs(r.gauss(0, 0.006))),
                        low=min(o, c) * (1 - abs(r.gauss(0, 0.006))), close=c,
                        volume=float(r.randint(10_000, 90_000))))
        p = c
    return out


def _wilder(x: pd.Series, n: int) -> pd.Series:
    """標準 Wilder 平滑：以第 1..n 筆（第 0 筆無前一日）平均為種子."""
    out = pd.Series(np.nan, index=x.index)
    out.iloc[n] = x.iloc[1:n + 1].mean()
    for i in range(n + 1, len(x)):
        out.iloc[i] = (out.iloc[i - 1] * (n - 1) + x.iloc[i]) / n
    return out


def _reference(bars):
    df = pd.DataFrame(bars)
    C, H, L = df.close, df.high, df.low
    d = C.diff()
    rsi = 100 - 100 / (1 + _wilder(d.clip(lower=0), 14) / _wilder((-d).clip(lower=0), 14))
    tr = pd.concat([H - L, (H - C.shift()).abs(), (L - C.shift()).abs()], axis=1).max(axis=1)
    up, dn = H.diff(), -L.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0))
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0))
    atr = _wilder(tr, 14)
    pdi, mdi = 100 * _wilder(pdm, 14) / atr, 100 * _wilder(mdm, 14) / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi)
    adx = pd.Series(np.nan, index=dx.index)
    first = dx.first_valid_index() + 13
    adx.iloc[first] = dx.iloc[first - 13:first + 1].mean()
    for i in range(first + 1, len(dx)):
        adx.iloc[i] = (adx.iloc[i - 1] * 13 + dx.iloc[i]) / 14
    return {"rsi": rsi, "atr": atr, "pdi": pdi, "mdi": mdi, "adx": adx}


# ---------------------------------------------------------------- 指標正確性
@pytest.mark.parametrize("seed", [1, 7, 42])
def test_wilder_indicators_match_standard_definition(seed):
    bars = _bars(seed=seed)
    got = S.compute_series(bars)
    ref = _reference(bars)
    for key, rv in ref.items():
        mv = pd.Series([np.nan if x is None else x for x in got[key]], dtype=float)
        both = mv.notna() & rv.notna()
        assert both.sum() > 200, key
        assert (mv[both] - rv[both]).abs().max() < 1e-6, key   # 原版 ADX 最後一根誤差 14%、前段 11 點


def test_ten_indicator_score_scale_is_consistent():
    rows, score = S.evaluate_ten_indicators(S.compute_series(_bars()))
    assert len(rows) == 10 and -100 <= score <= 100
    assert abs(score - round(sum(r["分數"] for r in rows) * 100 / 74, 1)) < 0.11


# ---------------------------------------------------------------- 葛蘭碧
def _granville(close, key):
    bars = [dict(open=c, high=c + 0.5, low=c - 0.5, close=c, volume=1000.0) for c in close]
    g = S.evaluate_granville_8(S.compute_series(bars), "sma20", 8.0)
    return [x["title"][:3] for x in g[key] if x["triggered"]], g["summary"]


def test_granville_single_event_counted_once():
    buy, summary = _granville([100 + i * 0.5 for i in range(30)] + [104.0, 113.0], "buy")
    assert len(buy) == 1 and "觸發 1 項" in summary            # 原版：規則1＋規則2 同時觸發
    sell, summary = _granville([130 - i * 0.5 for i in range(30)] + [126.0, 115.0], "sell")
    assert len(sell) == 1 and "觸發 1 項" in summary            # 原版：規則5＋規則6 同時觸發


def test_granville_rule2_on_established_uptrend():
    close = [100 + i * 1.0 for i in range(40)]
    close[-2] = close[-3] - 12  # 均線持續上揚中，昨收急跌破均線，今收站回
    close[-1] = close[-3] + 1
    buy, _ = _granville(close, "buy")
    assert buy == ["規則2"]


# ---------------------------------------------------------------- 殖利率單位（Yahoo dividendYield 已改為百分比）
@pytest.mark.parametrize("info,price,expected", [
    ({"dividendRate": 18.0, "dividendYield": 1.8}, 1000.0, 1.8),       # 年配息 ÷ 股價
    ({"trailingAnnualDividendYield": 0.0185}, None, 1.85),              # 小數欄位 ×100
    ({"dividendYield": 0.32}, None, 0.32),                              # 已是百分比，不再 ×100
    ({"dividendYield": 250.0}, None, None),                             # 異常值 → ★待核對
    ({}, 500.0, None),
])
def test_dividend_yield_units(info, price, expected):
    assert S.dividend_yield_pct(info, price) == expected


# ---------------------------------------------------------------- 資料新舊
def test_data_age_days():
    assert S.data_age_days("2026-12-11", date(2026, 12, 13)) == 2
    assert S.data_age_days("2026-10-16", date(2026, 12, 13)) == 58
    assert S.data_age_days("not-a-date", date(2026, 12, 13)) is None


# ---------------------------------------------------------------- dataviz：紅／綠只代表漲跌
def test_chart_colours_keep_up_down_semantics():
    src = (ROOT / "stock_analysis_v117.py").read_text(encoding="utf8")
    k_line = next(l for l in src.splitlines() if 'name="K值"' in l)
    atr_line = next(l for l in src.splitlines() if 'name="ATR"' in l and "Scatter" in l)
    for line in (k_line, atr_line):
        assert "#DC2626" not in line and "#059669" not in line
    assert '"當季 EPS"' not in src and "近四季 EPS（TTM）" in src


def test_restricted_codes_match_watchlist_rules():
    import quant_enhancer as Q
    assert S.RESTRICTED_CODES | S.ISOLATED_CODES == set(Q.RESTRICTED_CODES)


# ---------------------------------------------------------------- 整站（離線）
@pytest.mark.slow
def test_new_mode_offline_no_exception(tmp_path, monkeypatch):
    import shutil
    from streamlit.testing.v1 import AppTest

    work = tmp_path / "app"
    work.mkdir()
    for script in ROOT.glob("*.py"):
        shutil.copyfile(script, work / script.name)
    monkeypatch.chdir(work)
    at = AppTest.from_file(str(work / "app.py"), default_timeout=240)
    at.session_state["main_mode"] = "stock_analysis_v117"
    at.run()
    assert not at.exception
    import re
    assert any("深度個股技術分析" in m.value and re.search(r"V11\.8(\.\d+)? 模組 44", m.value) for m in at.markdown)  # 不綁定小版號
    labels = [g.label for g in getattr(at, "button_group", [])] if hasattr(at, "button_group") else []
    assert "技術圖表顯示項目" in labels or any(c.label == "SMA" for c in at.checkbox)
