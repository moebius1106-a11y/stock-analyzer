"""R13.3：相對大盤超額報酬缺資料時標★待核對、不計分。合成資料、不連網。"""
import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from desk_ui import daily_levels as dl

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf8")
DAYS = pd.bdate_range("2026-09-01", "2026-12-23")


def f(last, days=DAYS, tz=None):
    c = np.full(len(days), 100.0)
    c[-1] = last
    return pd.DataFrame({"Close": c}, index=days.tz_localize(tz) if tz else days)


def test_normal_value_and_timezone():
    assert dl.excess_return(f(110), f(104, tz="Asia/Taipei"), 20) == pytest.approx(6.0)
    assert dl.excess_return(f(95), f(100), 60) == pytest.approx(-5.0)


@pytest.mark.parametrize("market", [None, f(104).iloc[:0], f(104).iloc[:-1], f(104).drop(DAYS[-21]), f(np.nan), f(0)])
def test_missing_market_is_none(market):
    assert dl.excess_return(f(110), market, 20) is None
    assert dl.excess_return(f(110), market, 20, lambda: {}) is None


def test_short_or_bad_stock_is_none():
    assert dl.excess_return(f(110).iloc[-20:], f(104), 20) is None and dl.excess_return(None, f(104), 20) is None
    assert dl.excess_return(f(np.nan), f(104), 20) is None


def test_a_missing_middle_day_does_not_shift_the_window():
    m = f(104)
    m.iloc[-21, 0] = 80.0                                   # 起始日的大盤收盤
    assert dl.excess_return(f(110), m.drop(DAYS[-5]), 20) == pytest.approx(10 - 30)


def test_official_fills_only_when_needed():
    calls = []

    def official():
        calls.append(1)
        return {"2026-12-23": (1, 1, 1, 104.0)}

    assert dl.excess_return(f(110), f(104).iloc[:-1], 20, official) == pytest.approx(6.0) and calls == [1]
    assert dl.excess_return(f(110), f(103), 20, official) == pytest.approx(7.0) and calls == [1]
    assert dl.excess_return(f(110), f(104).iloc[:-1], 20, lambda: 1 / 0) is None


def test_text():
    assert (dl.excess_text(None), dl.excess_text(0.0), dl.excess_text(-1.234)) == ("★待核對", "+0.00%", "-1.23%")


def _checklist(alpha, has_m60=True):
    """取出頁面真正的計分段落執行。"""
    tree = ast.parse(APP)
    body = next(n.body for n in ast.walk(tree) if isinstance(n, ast.With)
                and any("check_items" == getattr(t, "id", "") for s in n.body if isinstance(s, ast.Assign) for t in s.targets))
    i = next(k for k, s in enumerate(body) if isinstance(s, ast.Assign) and getattr(s.targets[0], "id", "") == "alpha_v")
    out = []
    ns = dict(res={"rel_alpha_20d": alpha, "total_score": 50}, rsi_v=60.0, atr_v=1.0, c_val=100.0, _excess_text=dl.excess_text,
              has_m60=has_m60, has_m20=True, has_vol_m5=True, has_osc=True, has_rsi=True, has_atr=True,
              st=type("S", (), {"markdown": staticmethod(out.append)}))
    ns.update({k: True for k in ("chk_ma_align", "chk_ma20", "chk_ma60", "chk_vol", "chk_macd", "chk_rsi", "chk_k", "chk_atr", "chk_score")})
    exec(compile(ast.Module(body[i:], []), "app", "exec"), ns)
    return out


def test_checklist_does_not_count_missing_items():
    out = _checklist(None)
    assert "`9 / 9 項`" in out[0] and "另有 1 項缺資料不計" in out[0] and "★待核對" in out[-1] and "符合`" not in out[-1]
    assert "`10 / 10 項`" in _checklist(0.0)[0] and "不計" not in _checklist(0.0)[0]
    bad = _checklist(-2.0)
    assert "`9 / 10 項`" in bad[0] and "⚪ 未符" in bad[-1]
    assert "`7 / 7 項`" in _checklist(None, has_m60=False)[0]


def test_no_zero_default_left():
    src = APP + (ROOT / "ai_research_agents.py").read_text(encoding="utf8")
    assert "'rel_alpha_20d', 0.0" not in src and '"rel_alpha_20d", 0.0' not in src and "'rel_alpha_60d', 0.0" not in src
    assert '_safe_float(res.get("rel_alpha_20d"))' not in src


def test_ai_prompt_says_pending():
    from types import SimpleNamespace
    fn = next(n for n in ast.parse(APP).body if getattr(n, "name", "") == "fetch_gemini_qualitative_playbook")
    seen = []
    ns = {"_gemini_playbook_cached": lambda k, m, p, d: (seen.append(p), ("m", "ok"))[1],
          "gemini_client": SimpleNamespace(GeminiError=RuntimeError)}
    exec(compile(ast.Module([fn], []), "app", "exec"), ns)
    for a in (None, 3.15):
        ns[fn.name]("k", "fixed", "T", "tw", 100.0, 60, "多頭", 1.0, False, "平盤", 0.0, "17", True, a, "中立", ())
    assert "(Alpha)：★待核對" in seen[0] and "(Alpha)：+3.15%" in seen[1]
