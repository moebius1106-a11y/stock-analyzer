"""R11.6 大盤目標價、戰報 Top8 與全清單總表：合成日 K，不連網、不寫 data/。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import daily_warroom_report as dw
import market_live as ml
from desk_ui import daily_levels as dl
from test_r115_daily_levels import _frame

TPE = timezone(timedelta(hours=8))
NOON = datetime(2026, 12, 22, 12, 0, tzinfo=TPE)


def _bars(f):
    d = f.rename(columns=str.capitalize).set_index(pd.to_datetime(f["date"], format="%y/%m/%d"))
    return dw._dl_bars(d)


def test_vector_levels_equal_scalar():
    f = _frame(n=100, start=95.0)          # 跨 100 元升降單位邊界
    h, l, c = (f[k].to_numpy() for k in ("high", "low", "close"))
    v = dl._levels_vec(h, l, c, False, 0.10)
    for i in range(len(f)):
        s = dl._bounded(dl.pivots(h[i], l[i], c[i]), c[i], False)
        assert all(abs(v[k][i] - s[k]) < 1e-9 for k in s)


def test_index_has_no_tick_or_limit_and_uses_official_bar():
    f = _frame(start=38000.0)
    hist = f.iloc[:-1]                      # 日線尚無今天
    b = hist.iloc[-1]
    px = b["close"] * 0.98
    idx = dict(day="2026-12-22", price=px, prev=b["close"], open=b["close"], high=b["close"] * 1.001, low=px * 0.995)
    r = dl.index_result(hist, idx, NOON)
    assert r["target_day"] == "今日" and str(r["base_day"]) == "2026-12-21" and not r["adjusted"]
    assert r["levels"]["R1"] == round(2 * (b["high"] + b["low"] + b["close"]) / 3 - b["low"], 2)
    assert abs(r["today"]["pull"] - (1 - px / (b["close"] * 1.001)) * 100) < 1e-9
    out = dl.html(r)
    assert "大盤今日參考點位" in out and "個股進出場以各自" in out


def test_old_index_snapshot_is_not_merged_as_today():
    f = _frame(start=38000.0).iloc[:-1]
    r = dl.index_result(f, dict(day="2026-12-21", price=1.0, prev=1.0, open=1, high=1, low=1), NOON)
    assert r["today"] is None and r["prev_close"] == pytest.approx(f["close"].iloc[-1])


def test_missing_previous_session_is_pending():
    f = _frame().iloc[:-2]                  # 最後一根是 12/18，缺 12/21
    assert dl.compute(f, now=NOON) is None
    assert "★待核對" in dl.index_lines(None)[0] and "★待核對" in dl.brief(None)


def test_after_close_without_official_bar_is_provisional():
    f = _frame()
    assert dl.compute(f, now=NOON.replace(hour=13, minute=45))["provisional"]
    assert not dl.compute(f, now=NOON.replace(hour=14, minute=5))["provisional"]


def test_ex_dividend_reference_scales_levels():
    f = _frame()
    b = f.iloc[-2]
    ref = b["close"] * 0.95
    r = dl.compute(f, now=NOON, prev_ref=ref)
    exp = dl._bounded(dl.pivots(b["high"] * 0.95, b["low"] * 0.95, ref), ref, False)
    assert r["adjusted"] and r["levels"] == pytest.approx(exp)
    assert any("除權息" in x for x in dl.summary_lines(r))


def test_swing_text_states_real_sample_count():
    r = dl.compute(_frame(), now=NOON)
    txt = "".join(dl.summary_lines(r))
    assert "過去一年" not in txt and f"過去 {r['swing']['days']} 個交易日中位數" in txt


def test_row_table_and_brief():
    f = _frame()
    row = dict(code="2330", name="台積電", ok=True, live=True, close=float(f["close"].iloc[-1]), dl_bars=_bars(f),
               live_prev=float(f["close"].iloc[-2]), live_ohl=tuple(f[k].iloc[-1] for k in ("open", "high", "low")))
    res = dl.row_result(row, NOON)
    assert res["levels"] == dl.compute(f, now=NOON)["levels"] and res["today"]
    assert dl.brief(res).startswith("R1 ") and "回檔" in dl.brief(res)
    rows = [row, dict(code="1111", name="缺", ok=False), dict(code="2314", name="台揚", restricted=True)]
    t = dl.table(rows, {"2330": res})
    assert list(t["代號"]) == ["2330", "1111"] and t["狀態"].iloc[1] == "★待核對" and pd.isna(t["R1"].iloc[1])


def test_emerging_and_leveraged_limits():
    f = _frame()
    f.loc[f.index[-2], ["high", "low"]] = [f["close"].iloc[-2] * 1.3, f["close"].iloc[-2] * 0.9]
    base = dict(name="x", ok=True, live=False, close=1.0, dl_bars=_bars(f))
    c = f["close"].iloc[-2]
    r2 = lambda **k: dl.row_result({**base, **k}, NOON)["levels"]["R2"] / c
    assert r2(code="2330") <= 1.10 < r2(code="00631L") <= 1.20 < r2(code="7777", type="興櫃")


def test_decode_index_carries_day_range():
    row = dict(ch="t00.tw", ex="tse", c="t00", d="20261222", t="12:00:00", z="100", y="99", o="99.5", h="101", l="98")
    now = NOON + timedelta(seconds=5)
    got = ml.decode_index({"rtcode": "0000", "msgArray": [row]}, now)
    assert (got["open"], got["high"], got["low"]) == (99.5, 101.0, 98.0)
    row.pop("o")
    assert "open" not in ml.decode_index({"rtcode": "0000", "msgArray": [row]}, now)


def test_wiring():
    root = Path(dl.__file__).resolve().parents[1]
    rep, app = ((root / n).read_text(encoding="utf-8") for n in ("daily_warroom_report.py", "app.py"))
    assert "五之三" in rep and "_dl.brief(dl_rows.get(it['code']))" in rep and rep.count("_dl.index_lines(dl_index)") == 2
    assert "_market_levels()" in app and '"desk_ui.daily_levels", "desk_ui.verdict"' in app


def test_hundred_rows_are_fast():
    from time import perf_counter
    f = _frame(n=125)
    row = dict(code="2330", ok=True, live=False, close=1.0, dl_bars=_bars(f))
    t = perf_counter()
    for _ in range(100):
        dl.row_result(row, NOON)
    assert perf_counter() - t < 3


def test_day_label():
    r = dl.compute(_frame(), now=NOON)
    assert dl.day_label({"a": r, "b": None}) == "今日適用，依 2026-12-21 日 K" and dl.day_label({}) == "★待核對"
