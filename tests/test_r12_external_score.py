"""R12 外部站公式：合成資料、不連網。"""
from datetime import date, timedelta

import numpy as np
import pytest

import stock_analysis_v117 as sa
from desk_ui import external_score as xs


def _bars(n=270, seed=1, drift=0.0):
    r = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(r.normal(drift, 0.015, n)))
    d0 = date(2026, 12, 22)
    return [dict(date=(d0 - timedelta(days=n - 1 - i)).isoformat(), open=x * 0.998, high=x * 1.01, low=x * 0.99, close=x,
                 volume=float(v)) for i, (x, v) in enumerate(zip(c, r.integers(1000, 9000, n)))]


def test_window_is_400_calendar_days():
    b = _bars(500)
    w = xs.window(b)
    assert w[-1] == b[-1] and w[0]["date"] == "2025-11-17"


def test_technical_score_weights_match_published_case():
    # 2026/12/22 台積電十項給分 → 外部站技術 7.5；隔夜 21.89 → 最終 10.38、中立等待
    sc = dict(sma=-1, macd=1, adx=-1, rsi=0, kd=1, cci=1, bbands=0, atr=0, obv=2, mfi=-1)
    ind = {k: {"score": v} for k, v in sc.items()}
    t, cats = xs.technical_score(ind)
    assert t == 7.5 and cats["趨勢類"] == pytest.approx(-1 / 3)
    assert xs.conflicts(ind) == {"sma", "adx", "mfi"}
    r = xs.decide(t, 21.89, None, [])
    assert (r["final"], r["label"], r["position"]) == (10.38, "中立等待", 0.0)


@pytest.mark.parametrize("key,final,failed,label,pos", [
    (0, 40, [], "偏多觀察", 1.0), (0, 40, ["x"], "偏多但不宜追價", 0.5), (0, 66, [], "強力買進訊號", 1.0),
    (1, 40, [], "偏多觀察", 0.7), (1, 37, ["x"], "偏多但不宜追價", 0.35), (1, 66, [], "偏多觀察", 0.7),
    (2, 36, [], "偏多但不宜追價", 0.2), (3, 10, [], "市場風險過高，暫停新增部位", 0.0), (3, 80, [], "市場風險過高，暫停新增部位", 0.0),
    (3, -40, [], "偏空觀察", 0.0), (0, -34.9, [], "中立等待", 0.0), (0, -66, [], "強力賣出訊號", 0.0)])
def test_decision_table(key, final, failed, label, pos):
    v = dict(zip(("key", "label", "threshold", "ratio", "chase"), xs.VIX_LEVELS[key]), change=0.0)
    r = xs.decide(final, final, v, failed)
    assert (r["label"], r["position"]) == (label, pos)


def test_overnight_needs_all_three_indices():
    up = [100 + i * 0.1 for i in range(70)]
    c = {"^GSPC": up, "^NDX": up, "^SOX": up}
    one = xs.index_score(up)
    assert xs.overnight_score(c, "一般產業") == pytest.approx(one, abs=0.02) and one > 25
    assert xs.overnight_score({**c, "^SOX": []}, "一般產業") is None and xs.index_score(up[:59]) is None


def test_vix_state_percentile_and_streak():
    base = [10 + (i % 100) * 0.1 for i in range(300)]
    s = xs.vix_state(base[:-3] + [12, 11, 10.5])
    assert s["key"] == "normal"
    assert xs.vix_state(base[:-4] + [10.0, 10.1, 10.2, 10.3])["key"] == "cautious"      # 連漲 3 天升一級
    assert xs.vix_state(base[:-1] + [50])["key"] == "extreme" and xs.vix_state(base[:200]) is None


def test_granville_direction_uses_five_day_slope():
    c = [100 + i for i in range(40)]
    g = xs.granville(c, [1] * 40, 20, 8)
    assert g["hits"] == [3] and g["slope"] == 5
    assert xs.granville(c[::-1], [1] * 40, 20, 50)["hits"] == [7]
    assert xs.granville(c, [1] * 40, 60, 12) is None


def test_indicators_need_61_bars_and_render_handles_short_history(monkeypatch):
    b = _bars(40)
    assert xs.indicators(b, sa.compute_series(b)) is None
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(sa, "is_date_stale", lambda *a: (False, 0))
    monkeypatch.setattr(sa, "_fetch_stock_cached", lambda s: (b, {}, s))
    monkeypatch.setattr(sa, "_fetch_overnight_cached", lambda *a: (None, None))
    at = AppTest.from_string("import stock_analysis_v117 as m\nm.render_stock_analysis_v117_mode()", default_timeout=30)
    at.session_state["v117_last_code"] = "2330"
    at.run()
    assert not at.exception and any("不足以計算" in w.value for w in at.warning)


def test_page_shows_external_score(monkeypatch):
    from streamlit.testing.v1 import AppTest
    b = _bars(270, 3)
    vix = xs.vix_state([10 + (i % 100) * 0.1 for i in range(299)] + [12.0])
    monkeypatch.setattr(sa, "is_date_stale", lambda *a: (False, 0))
    monkeypatch.setattr(sa, "_fetch_stock_cached", lambda s: (b, {}, s))
    monkeypatch.setattr(sa, "_fetch_overnight_cached", lambda *a: (21.89, vix))
    monkeypatch.setattr(sa, "official_valuation", lambda v, c, p: dict(v, source="x", val_day=""))
    monkeypatch.setattr(sa, "enrich_timing_with_public_data", lambda t, c: t)
    at = AppTest.from_string("import stock_analysis_v117 as m\nm.render_stock_analysis_v117_mode()", default_timeout=30)
    at.session_state["v117_last_code"] = "2330"
    at.run()
    assert not at.exception
    w = xs.window(b)
    t, _ = xs.technical_score(xs.indicators(w, sa.compute_series(w)))
    m = {x.label: x.value for x in at.metric}
    assert m["個股技術分數"] == f"{t:+.1f}" and m["最終方向分數"] == f"{t * .8 + 21.89 * .2:+.1f}"
    assert m["VIX 風險狀態"].startswith("正常") and len(at.dataframe[0].value) == 10


def test_module_is_pure_and_reloaded():
    from pathlib import Path
    root = Path(xs.__file__).resolve().parents[1]
    src = Path(xs.__file__).read_text(encoding="utf-8")
    assert "import requests" not in src and "yfinance" not in src
    assert '"desk_ui.external_score"' in (root / "app.py").read_text(encoding="utf-8")


def test_page_discloses_failed_backtest(monkeypatch):
    from streamlit.testing.v1 import AppTest
    b = _bars(270, 3)
    monkeypatch.setattr(sa, "is_date_stale", lambda *a: (False, 0))
    monkeypatch.setattr(sa, "_fetch_stock_cached", lambda s: (b, {}, s))
    monkeypatch.setattr(sa, "_fetch_overnight_cached", lambda *a: (90.0, xs.vix_state([10 + (i % 100) * 0.1 for i in range(299)] + [12.0])))
    monkeypatch.setattr(sa, "official_valuation", lambda v, c, p: dict(v, source="x", val_day=""))
    monkeypatch.setattr(sa, "enrich_timing_with_public_data", lambda t, c: t)
    at = AppTest.from_string("import stock_analysis_v117 as m\nm.render_stock_analysis_v117_mode()", default_timeout=30)
    at.session_state["v117_last_code"] = "2330"
    at.run()
    assert not at.exception
    assert any("這套公式未通過回測" in w.value for w in at.warning) and "不是買賣訊號" in at.info[0].value
    m = {x.label: x for x in at.metric}
    assert "未通過回測" in m["建議部位（佔標準部位）"].delta and "未通過回測" in m["建議部位金額"].delta
    assert any("-3.4%" in x.value and "+60.7%" in x.value for x in at.markdown)
