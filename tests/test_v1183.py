"""V11.8.3 回歸測試：行動籌碼室自選卡 StreamlitWidgetAlreadyInstantiatedError。

線上錯誤：mobile_chip_hub.py 在「台股代號」輸入框建立後改寫 st.session_state["mc_quick_code_input"]。
"""
from __future__ import annotations

import ast
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WIDGETS = {"text_input", "number_input", "selectbox", "multiselect", "radio", "checkbox", "toggle", "slider",
           "select_slider", "text_area", "date_input", "time_input", "segmented_control", "pills", "data_editor"}


def test_no_widget_state_written_after_widget_in_same_function():
    """靜態檢查：同一函式內，元件建立之後不得再直接改寫該元件 key 的 session_state."""
    problems = []
    for path in sorted(ROOT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf8"))
        for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.Module))]:
            created = {}
            for node in ast.walk(fn):
                if isinstance(node, ast.Call):
                    name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                    if name in WIDGETS or name.startswith("_safe_"):
                        for kw in node.keywords:
                            if kw.arg == "key" and isinstance(kw.value, ast.Constant):
                                created.setdefault(kw.value.value, node.lineno)
            for node in ast.walk(fn):
                if isinstance(node, ast.Assign):
                    for t in node.targets:
                        if (isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant)
                                and "session_state" in ast.unparse(t.value) and t.slice.value in created
                                and node.lineno > created[t.slice.value]):
                            problems.append(f"{path.name}:{node.lineno} {t.slice.value}")
    assert problems == []


def _app(tmp_path, monkeypatch, live):
    from streamlit.testing.v1 import AppTest

    work = tmp_path / "app"
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns("tests", ".git", "__pycache__", "review", ".hypothesis"))
    monkeypatch.chdir(work)
    at = AppTest.from_file(str(work / "app.py"), default_timeout=240)
    at.session_state["main_mode"] = "mobile_chip_live"
    at.session_state["v11_live_auto"] = live
    at.run()
    assert not at.exception
    return at


@pytest.mark.slow
@pytest.mark.parametrize("live", [False, True])
def test_pick_watchlist_card_then_manual_switch(tmp_path, monkeypatch, live):
    at = _app(tmp_path, monkeypatch, live)
    sel = at.session_state["mc_selected_code"]
    at.button(key="rd_watch").click().run()
    assert not at.exception and at.session_state["reader_view"] == "自選股"
    card = next(b for b in at.button if (b.key or "").startswith("v11_wl_pick_") and not b.key.endswith("_" + sel))
    target = card.key.rsplit("_", 1)[1]
    card.click().run()
    assert not at.exception, [e.message for e in at.exception]          # 原版：cannot be modified after the widget ... is instantiated
    assert at.session_state["mc_selected_code"] == target
    assert at.session_state["reader_view"] == "個股"
    assert next(t for t in at.text_input if t.key == "mc_quick_code_input").value == target

    next(t for t in at.text_input if t.key == "mc_quick_code_input").set_value("2603").run()
    next(b for b in at.button if b.key == "v11_btn_switch").click().run()
    assert not at.exception
    assert at.session_state["mc_selected_code"] == "2603"
    assert at.session_state["mc_quick_code_input"] == "2603"


# ---------------------------------------------------------------- 日 K 清理：單列缺值或浮點誤差不應讓整檔放棄
def _history_frame(n=80, nan_rows=(), glitch_row=None):
    import pandas as pd
    from datetime import date, timedelta
    idx, rows, d = [], [], date(2026, 12, 11)
    while len(idx) < n:
        if d.weekday() < 5:
            idx.append(pd.Timestamp(d))
        d -= timedelta(days=1)
    idx = list(reversed(idx))
    for i, _ in enumerate(idx):
        c = 100 + i * 0.3
        rows.append(dict(Open=c - 0.2, High=c + 0.5, Low=c - 0.6, Close=c, Volume=1000.0 + i))
    df = pd.DataFrame(rows, index=pd.DatetimeIndex(idx))
    for r in nan_rows:
        df.iloc[r, df.columns.get_loc("Close")] = float("nan")
    if glitch_row is not None:   # 最低價比開盤價高 1e-9（資料源四捨五入）
        df.iloc[glitch_row, df.columns.get_loc("Low")] = df.iloc[glitch_row]["Open"] + 1e-9
    return df


@pytest.mark.parametrize("nan_rows,glitch,ok,dropped", [
    ((), None, True, 0),
    ((40,), None, True, 1),          # 單列缺值：略過該列（V11.8.2-Codex 整檔放棄）
    ((), 30, True, 0),               # 浮點誤差：照常分析
    (tuple(range(10, 20)), None, False, None),   # 缺值 10/80 > 5%：拒絕
])
def test_fetch_cleans_isolated_bad_rows(monkeypatch, nan_rows, glitch, ok, dropped):
    import sys
    import yfinance as yf
    sys.path.insert(0, str(ROOT))
    import stock_analysis_v117 as S

    frame = _history_frame(nan_rows=nan_rows, glitch_row=glitch)
    monkeypatch.setattr(yf.Ticker, "history", lambda self, *a, **k: frame.copy())
    monkeypatch.setattr(yf.Ticker, "info", property(lambda self: {}))
    bars, val, sym = S._fetch_stock_ohlcv_and_valuation("2330")
    assert bool(bars) is ok
    if ok:
        assert sym == "2330.TW" and val["dropped_rows"] == dropped
        assert S.valid_daily_bars(bars)


def test_gross_errors_still_rejected():
    import sys
    sys.path.insert(0, str(ROOT))
    import stock_analysis_v117 as S
    row = dict(date="2026-12-11", open=10, high=11, low=9, close=10, volume=5)
    for bad in (dict(high=9.99), dict(low=10.01), dict(open=0), dict(volume=-1)):
        assert not S.valid_daily_bars([row | bad]), bad
