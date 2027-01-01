"""R18.1：還原股價的位數誤差不可影響「同價」判斷。全部用合成資料。"""
import numpy as np
import pandas as pd
import pytest

from desk_ui import classic, classic_job


def _raw(seed=None, n=260, divs=(80, 170)):
    """不還原日線＋還原收盤；seed 給還原收盤加上行情源等級的位數誤差。"""
    r = np.random.RandomState(7)
    close = np.round(100 + np.cumsum(r.choice([-1, -.5, 0, .5, 1], n)), 1).clip(40)
    open_ = np.round(close + r.choice([-.5, 0, .5], n), 1)
    high, low = np.maximum(open_, close) + r.choice([0, .5], n), np.minimum(open_, close) - r.choice([0, .5], n)
    k = np.ones(n)
    for d in divs:
        k[:d] *= .97
    adj = close * k
    if seed is not None:
        adj = adj * (1 + np.random.RandomState(seed).uniform(-2e-7, 2e-7, n))
    ix = pd.bdate_range("2025-01-01", periods=n)
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Adj Close": adj, "Volume": 1e6}, index=ix)


def _naive(df):
    k = df["Adj Close"] / df.Close
    return df.assign(**{x: df[x] * k for x in ("Open", "High", "Low", "Close")}).drop(columns="Adj Close")


def test_same_raw_price_stays_equal_within_a_dividend_period():
    raw, out = _raw(1), classic.adjusted(_raw(1))
    assert "Adj Close" not in out and out.Volume.equals(raw.Volume)
    k = out.Close / raw.Close
    assert k.round(12).nunique() == 3                       # 兩次除權息＝三段，每段只有一個係數
    for a, b in ((0, 80), (80, 170), (170, 260)):
        for v, g in raw.iloc[a:b].groupby("Close"):
            assert out.Close.loc[g.index].nunique() == 1, v
    assert np.allclose(out.Close, raw["Adj Close"], rtol=3e-6)


@pytest.mark.parametrize("key", list(classic.STRATEGIES))
def test_signals_do_not_depend_on_rounding_noise(key):
    got = [classic.signals(classic.prepare(classic.adjusted(_raw(s))), key) for s in (1, 2, 3)]
    for g in got[1:]:
        assert g["entry"].equals(got[0]["entry"]) and g["exit"].equals(got[0]["exit"])


def test_old_way_was_unstable():
    """確認測試抓得到原本的問題：逐日相除時，同一段行情的突破次數會跟著誤差改變。"""
    n = {int(classic.signals(classic.prepare(_naive(_raw(s))), "donchian")["entry"].sum()) for s in range(1, 9)}
    assert len(n) > 1


def test_small_real_dividend_is_kept_and_plain_frames_pass_through():
    df = _raw(divs=())
    df.loc[df.index[:100], "Adj Close"] *= 1 - 1e-4          # 殖利率 0.01% 的除息仍是真的
    out = classic.adjusted(df)
    assert (out.Close / df.Close).round(9).nunique() == 2
    plain = df.drop(columns="Adj Close")
    assert classic.adjusted(plain) is plain and classic.adjusted(None) is None
    gap = _raw()
    gap.iloc[50, gap.columns.get_loc("Adj Close")] = np.nan   # 缺一天：那天剔除，前後不受影響
    fixed = classic.prepare(classic.adjusted(gap))
    assert len(fixed) == len(gap) - 1 and (fixed.Close.iloc[:50] / gap.Close.iloc[:50]).round(12).nunique() == 1


def test_fetch_uses_stable_adjustment(monkeypatch):
    import yfinance as yf
    seen = {}

    class T:
        def __init__(self, sym): seen["sym"] = sym
        def history(self, **k):
            seen.update(k)
            return _raw(5)
    monkeypatch.setattr(yf, "Ticker", T)
    df = classic_job.fetch("2330.TW")
    assert seen["auto_adjust"] is False and df.equals(classic.prepare(classic.adjusted(_raw(5))))


def test_close_exactly_on_middle_band_counts_as_back():
    """收盤剛好等於 20 日平均：不論價格乘上什麼係數，都算回到中軌。"""
    base = np.array([10.1, 10.3] * 15 + [10.2] * 1)
    base[-20:] = [10.1, 10.3] * 9 + [10.2, 10.2]
    hit = set()
    for k in np.linspace(.9, 1, 60):
        c = pd.Series(base * k, index=pd.bdate_range("2026-01-01", periods=len(base)))
        df = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * .99, "Close": c, "Volume": 1.0})
        hit.add(bool(classic.signals(df, "bollinger")["exit"].iloc[-1]))
    assert hit == {True}
