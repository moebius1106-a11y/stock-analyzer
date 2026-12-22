"""使用者回報（2026-12-15，金像電 2368 案例）的修正驗收。合成資料、離線。

回報內容：
1. 不同模組 RSI／MACD 數字不一致。
2. 「分析師目標價 1,456.7 元、Strong Buy」沒有來源與日期，且和「禁止做多」結論打架。
3. 停損價 468 元（現價約 619 元，距離約 24%）太遠。
"""
from __future__ import annotations

import ast
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import stock_analysis_v117 as sa

ROOT = Path(__file__).resolve().parents[1]
TPE = timezone(timedelta(hours=8))
APP = ast.parse((ROOT / "app.py").read_text(encoding="utf8"))


def _ns(*names, extra=None):
    nodes = []
    for n in APP.body:
        if isinstance(n, ast.FunctionDef) and n.name in names:
            n.decorator_list = []
            nodes.append(n)
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in names for t in n.targets):
            nodes.append(n)
    ns = {"pd": pd, "np": np, "math": math, "datetime": datetime, "TAIPEI_TZ": TPE, "GLOBAL_STOCK_NAMES": {}}
    ns.update(extra or {})
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), ns)
    return ns


def _safe_float(val, default=0.0):
    try:
        v = float(val)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


# ── 3. 停損距離上限 ──

@pytest.fixture(scope="module")
def stop():
    return _ns("cap_stop_loss", "MAX_STOP_PCT", extra={"safe_float": _safe_float})


@pytest.mark.parametrize("close,raw,expected,capped", [
    (619.0, 468.0, 557.1, True),        # 回報案例：24.4% → 改用 10% 上限
    (640.0, 600.0, 600.0, False),       # 6.25% 在上限內，不變
    (100.0, 90.0, 90.0, False),         # 剛好 10%
    (100.0, 89.99, 90.0, True),
    (100.0, 98.5, 98.5, False),
])
def test_stop_cap(stop, close, raw, expected, capped):
    got, atr_stop, flag = stop["cap_stop_loss"](close, raw)
    assert got == pytest.approx(expected) and atr_stop == raw and flag is capped
    assert (close - got) / close <= stop["MAX_STOP_PCT"] / 100 + 1e-12


def test_stop_cap_invalid_close(stop):
    assert stop["cap_stop_loss"](0, 50) == (50.0, 50.0, False)


def test_analysis_uses_capped_stop_and_returns_flags():
    fn = next(n for n in APP.body if isinstance(n, ast.FunctionDef)
              and any(isinstance(x, ast.Constant) and x.value == "stop_capped" for x in ast.walk(n)))
    src = ast.unparse(fn)
    assert "cap_stop_loss(close, stop_loss)" in src
    assert "'atr_stop': atr_stop" in src and "'stop_capped': stop_capped" in src


# ── 2. 分析師目標價：來源、日期、與結論衝突的說明；不再當 60 日波段目標 ──

def test_target_60d_never_uses_analyst_target():
    fn = next(n for n in APP.body if isinstance(n, ast.FunctionDef)
              and any(isinstance(x, ast.Name) and x.id == "target_60d" for x in ast.walk(n)))
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "target_60d" for t in node.targets):
            assert "analyst" not in ast.unparse(node.value)
        if isinstance(node, ast.If) and "target_60d" in ast.unparse(node):
            assert "target_mean" not in ast.unparse(node.test)


def test_analyst_note_has_source_time_and_conflict_warning():
    ns = _ns("analyst_note", "ANALYST_SOURCE")
    data = {"source": ns["ANALYST_SOURCE"], "fetched_at": "2026-12-15 18:40", "target_mean": 1456.7}
    up = ns["analyst_note"](data, False)
    assert "Yahoo Finance" in up and "2026-12-15 18:40" in up and "12 個月預估" in up
    assert "不建議做多" not in up
    down = ns["analyst_note"](data, True)
    assert "跌破月線" in down and "方向不同" in down
    assert "★待核對" in ns["analyst_note"]({}, True)  # 沒有擷取時間就標待核對，不捏造


def test_analyst_consensus_returns_source_and_fetch_time():
    fn = next(n for n in APP.body if isinstance(n, ast.FunctionDef) and n.name == "fetch_analyst_consensus")
    dicts = [d for d in ast.walk(fn) if isinstance(d, ast.Dict)]
    keys = [{k.value for k in d.keys if isinstance(k, ast.Constant)} for d in dicts]
    returned = [k for k in keys if "has_data" in k]
    assert len(returned) == 2 and all({"source", "fetched_at"} <= k for k in returned)


def test_ui_shows_analyst_note_in_both_panels():
    src = (ROOT / "app.py").read_text(encoding="utf8")
    assert src.count('"📎 " + analyst_note(an_data') == 2
    assert "對齊機構目標價" not in src


# ── 1. 指標一致性：價格基準與演算法 ──

class _FakeTicker:
    calls = []

    def __init__(self, raw, adjusted):
        self.raw, self.adjusted = raw, adjusted

    def history(self, period="1y", auto_adjust=True, **kw):
        _FakeTicker.calls.append(auto_adjust)
        return (self.adjusted if auto_adjust else self.raw).copy()


def _bars(n=250, seed=7):
    rng = np.random.default_rng(seed)
    close = 600 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    idx = pd.date_range("2025-12-01", periods=n, freq="B", tz=TPE)
    df = pd.DataFrame({"Open": close * 0.995, "High": close * 1.01, "Low": close * 0.99,
                       "Close": close, "Volume": rng.integers(1_000, 5_000, n) * 1000.0}, index=idx)
    return df


def _fetch_and_calc(raw, adjusted, live=None):
    _FakeTicker.calls.clear()

    class YF:
        @staticmethod
        def Ticker(t):
            return _FakeTicker(raw, adjusted)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            d = raw.index[-1].to_pydatetime() + timedelta(days=1, hours=10)
            return d.astimezone(tz) if tz else d

    ns = _ns("fetch_and_calc", "wilder_smooth", extra={"yf": YF, "datetime": Clock, "fetch_twse_realtime": lambda t: live})
    return ns["fetch_and_calc"]("2368.TW")


def test_fetch_uses_unadjusted_prices():
    raw = _bars()
    adjusted = raw.copy()
    adjusted.loc[adjusted.index[:150], ["Open", "High", "Low", "Close"]] *= 0.97  # 假想除息還原
    df = _fetch_and_calc(raw, adjusted)
    assert _FakeTicker.calls == [False]
    assert df["Close"].tolist() == pytest.approx(raw["Close"].tolist())


def test_live_bar_on_unadjusted_history_has_no_fake_gap():
    # 合成最後日為週四，下一個交易日為週五，當地 10:00 正常成交。
    raw = _bars(249)
    adjusted = raw.copy()
    adjusted[["Open", "High", "Low", "Close"]] *= 0.95  # 還原後整段比原始價低 5%
    last = raw["Close"].iloc[-1]
    next_day = (raw.index[-1] + pd.Timedelta(days=1)).strftime("%Y%m%d")
    live = {"match_price": float(last), "is_trading": True, "date_str": next_day, "time": "10:00:00",
            "open": float(last), "high": float(last), "low": float(last), "volume": 1e6}
    df = _fetch_and_calc(raw, adjusted, live)
    assert len(df) == len(raw) + 1 and df.index[-1].strftime("%Y%m%d") == next_day
    change = df["Close"].iloc[-1] / df["Close"].iloc[-2] - 1
    assert abs(change) < 1e-9  # 平盤即時價不應被誤算成 +5.3% 的跳空


def test_rsi_macd_match_module_44_on_same_bars():
    raw = _bars()
    df = _fetch_and_calc(raw, raw)
    bars = [{"date": i.strftime("%Y-%m-%d"), "open": r.Open, "high": r.High, "low": r.Low,
             "close": r.Close, "volume": r.Volume} for i, r in raw.iterrows()]
    series = sa.compute_series(bars)
    assert df["RSI14"].iloc[-1] == pytest.approx(series["rsi"][-1], abs=0.01)
    assert df["DIF"].iloc[-1] == pytest.approx(series["macd"][-1], abs=0.01)
    assert df["MACD"].iloc[-1] == pytest.approx(series["macd_sig"][-1], abs=0.01)
    assert df["OSC"].iloc[-1] == pytest.approx(series["macd_hist"][-1], abs=0.01)


def test_parameter_disclosure_in_both_modules():
    ns = _ns("indicator_basis_note", "INDICATOR_PARAMS")
    note = ns["indicator_basis_note"](_bars(30))
    assert "RSI(14" in note and "MACD(12, 26, 9" in note and "未還原" in note and "2026-" in note
    assert "★待核對" in ns["indicator_basis_note"](pd.DataFrame())
    assert "KD(9, 3, 3)" in sa.INDICATOR_BASIS_NOTE and "未還原" in sa.INDICATOR_BASIS_NOTE
    src = (ROOT / "stock_analysis_v117.py").read_text(encoding="utf8")
    assert 'auto_adjust=False' in src and "INDICATOR_BASIS_NOTE + f" in src


# ── 依 superpowers:systematic-debugging 補查：同一根因的其他不一致 ──

def test_atr_matches_module_44_wilder():
    raw = _bars()
    df = _fetch_and_calc(raw, raw)
    bars = [{"date": i.strftime("%Y-%m-%d"), "open": r.Open, "high": r.High, "low": r.Low,
             "close": r.Close, "volume": r.Volume} for i, r in raw.iterrows()]
    series = sa.compute_series(bars)
    assert df["ATR14"].iloc[-1] == pytest.approx(series["atr"][-1], rel=1e-9)
    assert df["ATR14"].iloc[:14].isna().all() and pd.notna(df["ATR14"].iloc[14])
    assert df["ATR14"].iloc[14] == pytest.approx(series["atr"][14], rel=1e-12)


def test_analyst_bonus_not_added_when_breakdown():
    fn = next(n for n in APP.body if isinstance(n, ast.FunctionDef)
              and any(isinstance(x, ast.Constant) and x.value == "stop_capped" for x in ast.walk(n)))
    src = ast.unparse(fn)
    i_bonus = src.index("analyst_bonus = 0")
    i_total = src.index("total_score = int(tech_part + fund_part + analyst_bonus)")
    i_break = src.index("analyst_bonus_blocked")
    assert i_bonus < i_break < i_total


def test_module44_flags_far_atr_stop():
    src = (ROOT / "stock_analysis_v117.py").read_text(encoding="utf8")
    assert "ATR 停損距離" in src


# ── 依 cloudflare security-audit（guidance mode）：外部名稱進入 HTML 卡片 ──

@pytest.mark.parametrize("bad", ['<img src=x onerror=alert(1)>', '台積"電', "a'b", "x`y", "a>b"])
def test_quote_name_with_markup_is_not_trusted(bad):
    import json as _json

    class R:
        status_code = 200

        @staticmethod
        def json():
            return {"msgArray": [{"c": "2330", "ex": "tse", "n": bad, "d": "20261215", "t": "10:00:00",
                                  "z": "1000", "y": "990", "v": "1"}]}

    ns = _ns("fetch_twse_realtime", "normalize_ticker", "twse_quote_status",
             extra={"safe_float": _safe_float, "GLOBAL_STOCK_NAMES": {"2330": "台積電"},
                    "requests": type("Q", (), {"get": staticmethod(lambda *a, **k: R())})})
    out = ns["fetch_twse_realtime"]("2330.TW")
    assert out["name"] == "台積電" and ns["GLOBAL_STOCK_NAMES"] == {"2330": "台積電"}
    assert bad not in _json.dumps(out, ensure_ascii=False)
