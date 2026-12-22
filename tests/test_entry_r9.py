"""R9：進場條件檢核與指標教室。合成日線、離線。"""
from __future__ import annotations

import math
import re

import pandas as pd
import pytest

from desk_ui import entry, guide


def _df(closes, *, vol=1000.0, last=None):
    rows = []
    prev = closes[0]
    for i, c in enumerate(closes):
        o = prev
        rows.append({"date": f"26/{1 + i // 28:02d}/{1 + i % 28:02d}", "open": o, "high": max(o, c) * 1.004,
                     "low": min(o, c) * 0.996, "close": c, "volume_lots": vol})
        prev = c
    if last:
        rows[-1].update(last)
    return pd.DataFrame(rows)


def _by(res):
    return {it["key"]: it for it in res["items"]}


def test_short_history_is_pending_not_guessed():
    assert entry.analyze(_df([100 + i for i in range(20)])) is None
    assert "★待核對" in entry.checklist_html({}, "x", None)


def test_downtrend_blocks_new_positions():
    res = entry.analyze(_df([300 * (0.995 ** i) for i in range(260)]))
    assert _by(res)["trend"]["state"] == entry.BAD
    assert res["verdict"][0] == entry.BAD and "不新增部位" in res["verdict"][1]


def test_steep_rally_says_do_not_chase():
    closes = [100 * (1.001 ** i) for i in range(230)] + [125 * (1.025 ** i) for i in range(15)]
    res = entry.analyze(_df(closes))
    assert _by(res)["trend"]["state"] == entry.OK
    assert _by(res)["position"]["state"] == entry.WARN and "拉高不追" in _by(res)["position"]["explain"]
    assert res["verdict"][0] == entry.WARN and "拉高不追" in res["verdict"][1]
    assert _by(res)["rsi"]["state"] == entry.WARN and "可以一直待在 70 以上" in _by(res)["rsi"]["explain"]


def test_healthy_pullback_in_uptrend_can_pass():
    base = [100 * (1.002 ** i) for i in range(230)]
    wave = [base[-1] * (1 + 0.012 * math.sin(i / 2.2)) * (1.0015 ** i) for i in range(30)]
    res = entry.analyze(_df(base + wave))
    by = _by(res)
    assert by["trend"]["state"] == entry.OK and by["cost"]["state"] in (entry.OK, entry.BAD)
    good, total = res["score"]
    assert 0 <= good <= total <= 7
    assert res["defense"] is None or res["defense"] < res["price"]
    if res["defense"]:
        assert 0 < res["risk"] < 0.5


@pytest.mark.parametrize("ohlc,trend,code,state", [
    ((99, 100.2, 95, 100.0), "down", "hammer", entry.OK),
    ((99, 100.2, 95, 100.0), "up", "hanging", entry.WARN),
    ((100, 110, 100, 100.05), "up", "gravestone", entry.WARN),
    ((100, 100, 90, 99.95), "down", "dragonfly", entry.OK),
    ((100, 105, 95, 100.1), "flat", "doji", entry.INFO),
    ((100, 110, 99.9, 110), "flat", "marubozu_up", entry.OK),
    ((110, 110.1, 100, 100), "flat", "marubozu_dn", entry.BAD),
    ((100, 103, 97, 101), "flat", "spinning", entry.INFO),
])
def test_candle_shape_and_position(ohlc, trend, code, state):
    got, st, text = entry.classify_candle(*ohlc, trend)
    assert (got, st) == (code, state), text


def test_checklist_html_is_honest_escaped_and_taiwan_coloured():
    res = entry.analyze(_df([300 * (0.995 ** i) for i in range(260)]))
    html = entry.checklist_html({}, "a", res)
    assert "不是買賣建議" in html and "不做空、不當沖、不使用融資融券槓桿" in html
    assert 'aria-label="進場條件檢核：' in html and "<script" not in html
    assert "#037d58".upper() in html.upper()                        # 不符合用綠（台股跌色）
    for banned in ("保證", "必漲", "穩賺", "放空", "融券賣出", "當沖進場"):
        assert banned not in html
    res["items"][0]["explain"] = "<b>x</b>"
    assert "<b>x</b>" not in entry.checklist_html({}, "b", res)


def test_checklist_replays_only_when_conclusion_changes():
    res = entry.analyze(_df([300 * (0.995 ** i) for i in range(260)]))
    s = {}
    a = entry.checklist_html(s, "k", res)
    assert a == entry.checklist_html(s, "k", res)
    res2 = dict(res, price=res["price"] + 1)
    assert "lm-done-b" in entry.checklist_html(s, "k", res2)


def test_lessons_cover_five_indicators_and_ten_candles_in_tw_colours():
    html = guide.lessons_html(False)
    assert len(guide.INDICATORS) == 5 and len(guide.LESSON_CANDLES) == 10
    for name, *_ in guide.LESSON_CANDLES:
        assert name in html
    assert "紅漲綠跌" in html and "#C8233F" in html and "#037D58" in html
    assert "指標＋支撐壓力＋價格行為" in html
    assert "@supports (animation-timeline: view())" in html and "<script" not in html


def test_hub_and_guide_wiring():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    hub = (root / "mobile_chip_hub.py").read_text(encoding="utf8")
    app = (root / "app.py").read_text(encoding="utf8")
    assert "_entry.checklist_html(st.session_state, f\"ec_{sel_code}\", _entry.analyze(frame)" in hub
    assert "_guide.lessons_html(_sop_dark)" in app
    assert "進場條件檢核" in guide.STEPS[2]["look"]
    assert re.search(r"desk_ui\.entry", app)


# ---------- R9.1：線上實際狀況（日線約 126 根、跌破 50 日 EMA） ----------

def _live_like():
    up = [2000 * (1.004 ** i) for i in range(90)]
    down = [up[-1] * (0.992 ** i) for i in range(1, 37)]
    return _df(up + down)


def test_below_50_ema_is_never_called_chasing_high():
    res = entry.analyze(_live_like())
    by = _by(res)
    assert len(_live_like()) == 126
    assert by["position"]["state"] == entry.WARN and "跌破 50 日 EMA" in by["position"]["value"]
    assert "拉高不追" not in res["verdict"][1] and "趨勢向上" not in res["verdict"][1]
    assert res["verdict"][1] in ("跌破 50 日 EMA：支撐轉弱，先觀望", "趨勢向下：不新增部位")


def test_short_history_uses_labelled_120_ema_proxy():
    res = entry.analyze(_live_like())
    trend = _by(res)["trend"]
    assert trend["value"].startswith("120 日 EMA") and "日線僅 126 根，以 120 日 EMA 代替" in trend["explain"]
    assert res["score"][1] == 7


def test_under_120_bars_trend_is_pending_and_verdict_never_claims_uptrend():
    closes = [100 * (1.001 ** i) for i in range(60)] + [106 * (1.025 ** i) for i in range(20)]
    res = entry.analyze(_df(closes))
    assert _by(res)["trend"]["state"] == entry.NA
    assert "趨勢向上" not in res["verdict"][1]
    assert res["verdict"][1] in ("位置偏高：拉高不追", "訊號分歧：先觀望")
    assert res["verdict"][0] != entry.OK                       # 沒有長期趨勢就不給「條件多數符合」
