"""R11 K 棒白話解讀：型態、確認、結構、缺口、掃流動性、圖表型態、圖表資料。全部合成資料、離線。"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from desk_ui import kbar


def B(o, h, l, c, d=0):
    return dict(open=o, high=h, low=l, close=c, volume=1000, date=f"26/{1 + d // 28:02d}/{1 + d % 28:02d}")


def series(steps):
    """steps：[(開, 高, 低, 收), ...] 依序轉成 bars。"""
    return [B(*s, d=i) for i, s in enumerate(steps)]


def flat(n=12, p=100.0):
    return [(p, p + 1, p - 1, p + (0.2 if i % 2 else -0.2)) for i in range(n)]


def decline(p, n=6, step=2.5):
    out = []
    for _ in range(n):
        out.append((p, p + 0.5, p - step - 0.5, p - step))
        p -= step
    return out, p


# ---------- 單根與兩根 ----------
@pytest.mark.parametrize(("bar", "prev", "trend", "code"), [
    ((100, 101.2, 94, 101), None, "down", "hammer"),
    ((100, 101.2, 94, 101), None, "up", "hanging"),
    ((100, 106, 99.8, 100.8), None, "up", "shooting_star"),
    ((100, 106, 99.8, 100.8), None, "down", "inv_hammer"),
    ((100, 103, 97, 100.05), None, "flat", "doji"),
    ((100, 100.1, 94, 100.05), None, "flat", "dragonfly"),
    ((100, 106, 99.95, 100.05), None, "flat", "gravestone"),
    ((100, 110, 100, 110), None, "flat", "marubozu_up"),
    ((99, 106, 98.5, 105), (104, 104.5, 99.5, 100), "down", "bull_engulf"),
    ((105, 105.5, 98, 99), (100, 104.5, 99.5, 104), "up", "bear_engulf"),
])
def test_classify(bar, prev, trend, code):
    b = dict(o=bar[0], h=bar[1], l=bar[2], c=bar[3])
    p = None if prev is None else dict(o=prev[0], h=prev[1], l=prev[2], c=prev[3])
    assert kbar.classify(b, p, trend) == code


def test_colours_follow_taiwan_red_up():
    assert "紅" in kbar.CANDLES["marubozu_up"][0] and "綠" in kbar.CANDLES["marubozu_dn"][0]
    assert {"hammer", "bull_engulf"} <= kbar.BULLISH and {"shooting_star", "bear_engulf"} <= kbar.BEARISH


# ---------- 位置與確認 ----------
def _hammer_case(next_bar):
    d, p = decline(100.0)
    steps = flat() + d + [(p, p + 0.3, p - 6, p + 0.2)] + ([next_bar(p)] if next_bar else [])
    return kbar.analyze(series(steps)), len(flat()) + len(d)


def test_hammer_at_low_is_confirmed_by_close_above_its_high():
    res, i = _hammer_case(lambda p: (p + 0.2, p + 3, p, p + 2.8))
    m = next(m for m in res["marks"] if m["i"] == i)
    assert m["code"] in ("hammer", "dragonfly") and m["tone"] == "bull" and m["confirm"] == "confirmed"
    assert m["important"] and "位置對了" in m["text"]


def test_hammer_fails_when_next_close_breaks_its_low():
    res, i = _hammer_case(lambda p: (p, p + 0.5, p - 8, p - 7))
    assert next(m for m in res["marks"] if m["i"] == i)["confirm"] == "failed"


def test_pending_when_no_follow_through_yet():
    res, i = _hammer_case(None)
    m = next(m for m in res["marks"] if m["i"] == i)
    assert m["confirm"] == "pending" and "才算確認" in m["text"]


# ---------- 結構、位移、缺口、掃流動性 ----------
def test_structure_labels_and_bull_state():
    steps, p = [], 100.0
    for leg in range(4):          # 上 6 根、下 3 根，高低點都墊高
        for _ in range(6):
            steps.append((p, p + 2.2, p - 0.3, p + 2)); p += 2
        for _ in range(3):
            steps.append((p, p + 0.3, p - 2.2, p - 2)); p -= 2
    steps += [(p, p + 2.2, p - 0.3, p + 2)] * 1
    res = kbar.analyze(series(flat() + steps))
    labels = [s["label"] for s in res["swings"] if s["label"]]
    assert "HH" in labels and "HL" in labels and res["structure"] == "bull"


def test_displacement_breakout_vs_slow_grind():
    base = flat(8) + [(100, 103, 99.5, 101)] + flat(6)        # 中間留一個轉折高 103
    grind = base + [(101.5 + k * 0.6, 102.6 + k * 0.6, 101.2 + k * 0.6, 102.3 + k * 0.6) for k in range(3)]
    res = kbar.analyze(series(grind))
    ev = [e for e in res["events"] if e["label"].startswith("突破前高")]
    if ev:
        assert "慢慢磨" in ev[0]["label"]
    assert ev
    strong = base + [(100, 112, 99.8, 111.5)]
    res2 = kbar.analyze(series(strong))
    ev2 = [e for e in res2["events"] if e["label"].startswith("突破前高")]
    assert ev2 and "有位移" in ev2[0]["label"]


def test_fvg_zone_and_inverse():
    steps = flat(15) + [(100, 101, 99.6, 100.8), (101, 110, 100.9, 109.5), (109.5, 112, 104, 111)]
    res = kbar.analyze(series(steps))
    z = res["fvg"][0]
    assert z["kind"] == "bull" and z["role"] == "support" and z["lo"] == 101 and z["hi"] == 104
    res2 = kbar.analyze(series(steps + [(110, 110.5, 99, 99.5)]))   # 收盤打穿缺口下緣
    assert any(z["inverse"] and z["role"] == "resist" for z in res2["fvg"]) or not res2["fvg"]


def test_liquidity_sweep_low_then_reclaim():
    d, p = decline(110.0, 4)
    steps = flat(10, 110.0) + d + [(p, p + 4, p - 0.2, p + 3.5)] * 1 + [(p + 3.5, p + 5, p + 3, p + 4.5)] * 2
    steps += [(p + 4, p + 4.3, p - 2, p + 2)]          # 盤中破前低、收盤站回
    res = kbar.analyze(series(steps))
    assert any(e["label"] == "掃低收回" and e["tone"] == "bull" for e in res["events"])


# ---------- 圖表型態 ----------
def _w_bottom(final_close):
    steps, p = flat(12, 120.0), 120.0
    for _ in range(6):
        steps.append((p, p + 0.5, p - 3, p - 2.5)); p -= 2.5     # 跌到 105
    steps.append((p, p + 0.5, p - 2, p + 0.2))                  # 第一個低點 103
    for _ in range(5):
        steps.append((p, p + 2.2, p - 0.3, p + 2)); p += 2      # 反彈到 115（頸線約 117）
    for _ in range(5):
        steps.append((p, p + 0.3, p - 2.2, p - 2)); p -= 2      # 回到 105
    steps.append((p, p + 0.5, p - 1.8, p + 0.3))                # 第二個低點約 103.2
    for _ in range(4):
        steps.append((p, p + 2.2, p - 0.3, p + 2)); p += 2
    steps.append((p, final_close + 1, p - 0.2, final_close))
    return kbar.analyze(series(steps))


def test_double_bottom_forming_then_broken():
    forming = _w_bottom(114.0)
    pat = next(p for p in forming["patterns"] if p["code"] == "double_bottom")
    assert pat["status"] == "forming" and "等突破" in pat["text"]
    broken = _w_bottom(124.0)
    pat2 = next(p for p in broken["patterns"] if p["code"] == "double_bottom")
    assert pat2["status"] == "broken" and any("雙底頸線" in lv["label"] for lv in broken["levels"])


def test_bearish_patterns_never_suggest_shorting():
    text = " ".join(t for pair in kbar._PATTERN_TEXT.values() for t in pair)
    assert "放空" not in text and "做空" not in text and "空單" not in text
    assert "不進場" in kbar._PATTERN_TEXT["double_top"][1]


# ---------- 摘要、資料量、JSON ----------
def _random(seed, n=120):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, n)))
    o = np.r_[c[0], c[:-1]] * (1 + rng.normal(0, 0.004, n))
    h = np.maximum(o, c) * (1 + abs(rng.normal(0, 0.008, n)))
    lo = np.minimum(o, c) * (1 - abs(rng.normal(0, 0.008, n)))
    dates = pd.bdate_range(end="2026-12-18", periods=n).strftime("%y/%m/%d")
    return [dict(open=o[i], high=h[i], low=lo[i], close=c[i], volume=1, date=dates[i]) for i in range(n)]


@pytest.mark.parametrize("seed", range(25))
def test_summary_is_complete_json_safe_and_not_cluttered(seed):
    res = kbar.analyze(_random(seed))
    json.dumps(res, allow_nan=False)
    sm = res["summary"]
    assert sm["tone"] in ("bull", "bear", "neutral") and sm["lines"][0].startswith("① 方向")
    assert sm["lines"][1].startswith("② 結構") and sm["next"].startswith("下一步")
    drawn = [m for m in res["marks"] if m["i"] >= 60 and (m["important"] or m["i"] >= 117)]
    assert len(drawn) <= 12 and len(res["fvg"]) <= 3 and len(res["patterns"]) <= 2


def test_bad_or_short_input_is_safe():
    assert kbar.analyze([])["ok"] is False
    rows = _random(1)
    rows[50]["high"] = float("nan")
    rows[51]["low"] = rows[51]["high"] + 5
    json.dumps(kbar.analyze(rows), allow_nan=False)
    assert "★待核對" in kbar.analyze(rows[:5])["summary"]["lines"][0]


def test_brief_is_one_short_line():
    for seed in range(10):
        line = kbar.brief(_random(seed))
        assert len(line) <= 40 and "\n" not in line


def test_chart_payload_carries_kbar():
    from desk_ui import payload
    rows = _random(3, 150)
    df = pd.DataFrame(rows).rename(columns={"volume": "volume_lots"})
    for w in (5, 20, 60):
        df[f"ma{w}"] = df.close.rolling(w).mean()
    data = payload(df, {}, "收盤 13:30:00", name="示範", symbol="9999.TW")
    assert data["kbar"]["ok"] and len(data["bars"]) == 120
    assert all(0 <= m["i"] < 120 for m in data["kbar"]["marks"])
    json.dumps(data, allow_nan=False)


def test_chart_script_draws_overlay_and_explains_tapped_bar():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "desk_ui" / "chart.js").read_text(encoding="utf8")
    assert "function kOverlay(" in js and "btn('kb','1','K棒標記'" in js and "s.guide==='kbar'" in js
    assert "台股紅漲綠跌" in js and "不是買賣建議" in js


def test_report_preopen_checklist_and_kbar_note():
    import daily_warroom_report as W
    us = {"IXIC": dict(ok=True, price=1, pct=0.8), "VIX": dict(ok=True, price=22.5, pct=1.0),
          "WTX": dict(ok=True, price=1, pct=-0.3)}
    line = W.preopen_line(us)
    assert "收漲→台股易開高" in line and "超過 20" in line and "夜盤收黑" in line and "試撮" in line
    assert "★待核對" in W.preopen_line({})


# ---------- 模組 47 補強（依 Gemini 核對：旗形 5 步、真假破結構、前一根 K、POI、SMC 三步） ----------
def _flag(final, vol_flag=500.0):
    steps = flat(12)
    rows = series(steps)
    p = 100.0
    for k in range(6):                          # 旗桿：6 根急漲、量大
        rows.append(B(p, p + 4.2, p - 0.2, p + 4, len(rows))); rows[-1]["volume"] = 3000; p += 4
    for k in range(5):                          # 旗面：小幅回檔、縮量
        rows.append(B(p, p + 0.4, p - 1.4, p - 1, len(rows))); rows[-1]["volume"] = vol_flag; p -= 1
    rows.append(B(p, final + 0.3, p - 0.2, final, len(rows))); rows[-1]["volume"] = 2500
    return kbar.analyze(rows)


def test_flag_five_steps_with_stop_and_measured_target():
    res = _flag(126.0)
    pat = next(p for p in res["patterns"] if p["code"] == "bull_flag")
    assert pat["status"] == "broken"
    for key in ("①找旗桿", "②畫旗子", "掉超過旗桿一半就不算", "③看成交量：✓ 旗面量比旗桿少", "④等突破：✓ 收盤站上旗子上緣",
                "倍（放量", "⑤停損和目標", "把旗桿往上再量一次", "先等它站上去，再決定要不要買", "步驟都對，也可能賠"):
        assert key in pat["text"], key
    assert "③看成交量：✗" in next(p for p in _flag(126.0, vol_flag=5000)["patterns"] if p["code"] == "bull_flag")["text"]


def test_flag_upper_line_slopes_down_and_breakout_uses_it():
    res = _flag(121.5)                         # 低於旗桿頂 124.2，但高於往下斜的旗子上緣
    f = res["flag"]
    assert f and f["up1"] < f["up0"] and f["lo1"] < f["up1"]
    assert f["status"] == "broken" and f["target"] == pytest.approx(f["up1"] + (f["top"] - f["pole_lo"]), abs=0.02)
    forming = _flag(117.0)["flag"]
    assert forming and forming["status"] == "forming"


def test_flag_is_drawn_on_chart():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "desk_ui" / "chart.js").read_text(encoding="utf8")
    assert "const fl=K.flag" in js and "'旗桿'" in js and "'停損'" in js and "'目標'" in js


def test_true_break_needs_big_body_and_left_gap():
    base = flat(8) + [(100, 103, 99.5, 101)] + flat(6)
    res = kbar.analyze(series(base + [(100.5, 112, 100.3, 111.5), (111.5, 114, 110, 113.5)]))
    ev = next(e for e in res["events"] if e["label"].startswith("突破前高"))
    assert "真的破結構" in ev["text"] and res["smc"]["mss"]


def test_previous_candle_sweep_high_is_no_chase_warning():
    rows = series(flat(15) + [(100, 104, 99.8, 103.5), (103.6, 105.5, 102, 102.4)])
    res = kbar.analyze(rows)
    ev = [e for e in res["events"] if e["label"] in ("掃前K高收回", "假突破")]
    assert ev and ev[0]["tone"] == "bear"
    assert any("絕不開盤追高" in e["text"] or "不追高" in e["text"] for e in ev)


def test_summary_always_explains_k_pattern_and_smc():
    for seed in range(12):
        lines = kbar.analyze(_random(seed))["summary"]["lines"]
        joined = "\n".join(lines)
        assert "③ 最新 K 棒" in joined and "④ 圖表型態" in joined and "⑥ SMC 聰明錢" in joined
        assert "掃流動性" in joined and "結構突破" in joined and "回踩缺口" in joined
