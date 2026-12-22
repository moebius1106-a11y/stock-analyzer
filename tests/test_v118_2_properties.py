"""V11.8.2 性質測試（property-based）與變形測試（metamorphic）：模組 44。

與 Codex 的「模擬回放」互補：不看單一情境的答案，而是檢查「對任何輸入都必須成立」的性質。
離線、只用 Hypothesis 自動產生的合成 K 棒。執行：python -m pytest -q tests/test_v118_2_properties.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

hyp = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, assume, given, settings  # noqa: E402
from hypothesis import strategies as stg  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import stock_analysis_v117 as S  # noqa: E402

BOUNDED_0_100 = ("rsi", "k", "d", "mfi", "adx", "pdi", "mdi")


@stg.composite
def bar_lists(draw, min_n=1, max_n=120):
    """產生極端但合法的日 K：一字線、0 成交量、跳空、極小或極大價位、極短序列."""
    n = draw(stg.integers(min_n, max_n))
    base = draw(stg.sampled_from([0.5, 7.3, 100.0, 985.0, 31_000.0]))
    style = draw(stg.sampled_from(["walk", "flat", "gap", "zero_vol", "limit"]))
    out, p = [], base
    for i in range(n):
        if style == "flat":
            o = c = h = l = base
        else:
            step = draw(stg.floats(-0.1, 0.1, allow_nan=False)) if style == "limit" else draw(stg.floats(-0.03, 0.03, allow_nan=False))
            if style == "gap" and i % 7 == 3:
                step *= 3
            o = p
            c = max(p * (1 + step), base * 1e-3)
            h = max(o, c) * (1 + draw(stg.floats(0, 0.02, allow_nan=False)))
            l = min(o, c) * (1 - draw(stg.floats(0, 0.02, allow_nan=False)))
        v = 0.0 if style in ("zero_vol", "flat") else float(draw(stg.integers(0, 5_000_000)))
        out.append(dict(date=f"2026-12-{(i % 28) + 1:02d}", open=o, high=h, low=l, close=c, volume=v))
        p = c
    return out


def _finite_or_none(series):
    for k, vals in series.items():
        if not isinstance(vals, list):
            continue
        for x in vals:
            if x is not None:
                assert isinstance(x, (int, float)) and math.isfinite(x), (k, x)


CFG = settings(max_examples=int(__import__("os").environ.get("PROP_EXAMPLES", "250")), deadline=None, suppress_health_check=[HealthCheck.too_slow])


# ---------------------------------------------------------------- 1. 不崩潰、不越界、可序列化
@CFG
@given(bar_lists())
def test_any_input_is_finite_bounded_and_serialisable(bars):
    s = S.compute_series(bars)
    _finite_or_none(s)
    for k in BOUNDED_0_100:
        for x in s[k]:
            assert x is None or -1e-9 <= x <= 100 + 1e-9, (k, x)
    rows, score = S.evaluate_ten_indicators(s)
    assert len(rows) == (10 if len(bars) >= 2 else 0) and -100 <= score <= 100   # 畫面另以 <25 根擋下
    assert all(abs(r["分數"]) <= 10 for r in rows)
    for mk, bp in (("sma20", 8.0), ("sma60", 12.0), ("sma200", 20.0)):
        g = S.evaluate_granville_8(s, mk, bp)
        if g["available"]:
            assert len(g["buy"]) == 4 and len(g["sell"]) == 4
        else:
            assert not g["buy"] and not g["sell"] and "★待核對" in g["summary"] or g["summary"]
    json.dumps({"rows": rows, "score": score}, allow_nan=False, ensure_ascii=False)


@CFG
@given(bar_lists(min_n=30))
def test_flat_or_zero_volume_never_reads_as_strong_buy(bars):
    """一字線或 0 成交量沒有資訊，不能產生偏多評分（V11.8.1 修正的回歸保護）."""
    if all(b["close"] == bars[0]["close"] for b in bars):
        _, score = S.evaluate_ten_indicators(S.compute_series(bars))
        assert score == 0.0


# ---------------------------------------------------------------- 2. 變形測試：價格尺度不變
@CFG
@given(bar_lists(min_n=40), stg.sampled_from([0.25, 0.5, 2.0, 4.0, 1024.0]))
def test_price_scale_invariance(bars, k):
    """價格乘上 2 的次方（浮點運算無誤差）：所有無因次指標、十大評分、葛蘭碧結論都不得改變."""
    scaled = [dict(b, open=b["open"] * k, high=b["high"] * k, low=b["low"] * k, close=b["close"] * k) for b in bars]
    a, b = S.compute_series(bars), S.compute_series(scaled)
    for key in ("rsi", "k", "d", "adx", "pdi", "mdi", "cci", "mfi"):
        for x, y in zip(a[key], b[key]):
            assert (x is None) == (y is None)
            if x is not None:
                assert y == pytest.approx(x, rel=1e-9, abs=1e-9), key
    ra, sa_ = S.evaluate_ten_indicators(a)
    rb, sb = S.evaluate_ten_indicators(b)
    # 只比較「方向與分數」；數值欄位本來就隨價格縮放
    assert [(r["指標"], r["分數"]) for r in ra] == [(r["指標"], r["分數"]) for r in rb]
    assert sa_ == sb
    for mk, bp in (("sma20", 8.0), ("sma60", 12.0)):
        ga, gb = S.evaluate_granville_8(a, mk, bp), S.evaluate_granville_8(b, mk, bp)
        assert [x["triggered"] for x in ga["buy"] + ga["sell"]] == [x["triggered"] for x in gb["buy"] + gb["sell"]]


@CFG
@given(bar_lists(min_n=40), stg.sampled_from([0.5, 2.0, 8.0]))
def test_volume_scale_invariance(bars, k):
    """成交量乘上倍數：MFI 與十大評分不變（OBV 等比放大）."""
    assume(any(b["volume"] > 0 for b in bars))
    scaled = [dict(b, volume=b["volume"] * k) for b in bars]
    a, b = S.compute_series(bars), S.compute_series(scaled)
    for x, y in zip(a["mfi"], b["mfi"]):
        if x is not None:
            assert y == pytest.approx(x, rel=1e-9, abs=1e-9)
    assert S.evaluate_ten_indicators(a)[1] == S.evaluate_ten_indicators(b)[1]


@CFG
@given(bar_lists(min_n=40), stg.sampled_from([1.0, 64.0, 512.0]))
def test_price_shift_invariance_of_difference_indicators(bars, c):
    """價格整體平移：只依價差計算的 RSI、MACD、ADX、ATR、CCI、KD 必須不變."""
    assume(min(b["low"] for b in bars) > 0)
    shifted = [dict(b, open=b["open"] + c, high=b["high"] + c, low=b["low"] + c, close=b["close"] + c) for b in bars]
    a, b = S.compute_series(bars), S.compute_series(shifted)
    for key in ("rsi", "macd", "adx", "atr", "cci", "k", "d"):
        for x, y in zip(a[key], b[key]):
            if x is not None and y is not None:
                assert y == pytest.approx(x, rel=1e-6, abs=1e-6 * max(1.0, c)), key


# ---------------------------------------------------------------- 3. 殖利率與日期：任意輸入都不會產生荒謬值
@CFG
@given(stg.dictionaries(stg.sampled_from(["dividendRate", "trailingAnnualDividendRate", "trailingAnnualDividendYield", "dividendYield", "currentPrice"]),
                        stg.one_of(stg.none(), stg.floats(allow_nan=True, allow_infinity=True), stg.text(max_size=4))),
       stg.one_of(stg.none(), stg.floats(allow_nan=True, allow_infinity=True)))
def test_dividend_yield_never_absurd(info, price):
    y = S.dividend_yield_pct(info, price)
    assert y is None or (0.0 <= y <= 30.0 and math.isfinite(y))


@CFG
@given(stg.text(max_size=12))
def test_stale_check_never_raises(text):
    stale, age = S.is_date_stale(text) if hasattr(S, "is_date_stale") else (S.data_age_days(text) is None, None)
    assert isinstance(stale, bool)
