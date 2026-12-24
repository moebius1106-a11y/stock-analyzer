"""R14.0：六種經典策略。全部用合成資料與暫存資料夾，不連網。"""
import ast
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import classic as C, classic_job as J, classic_page as P

ROOT = Path(__file__).resolve().parents[1]
FREE = dict(risk=9, position=.95, group=9, exposure=9, slots=1, volume=1e9, day=-9, week=-9, month=-9, emergency=-9)


def bars(rows, end="2026-12-24", vol=5e6):
    ix = pd.bdate_range(end=end, periods=len(rows))
    return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=ix).assign(Volume=vol)


def walk(seed, n=600, drift=0.0004, s=.018):
    r = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(np.clip(r.normal(drift, s, n), -.095, .095)))
    o = np.r_[100, c[:-1]] * np.exp(r.normal(0, s / 3, n))
    return bars(np.c_[o, np.maximum(o, c) * 1.006, np.minimum(o, c) * .994, c])


@pytest.fixture(scope="module")
def frames():
    return {f"S{i}": C.prepare(walk(i)) for i in range(14)}


@pytest.mark.parametrize("key", C.STRATEGIES)
def test_no_lookahead(key):
    """砍掉未來資料，過去的訊號一個都不能變。"""
    f = C.prepare(walk(5))
    a, b = C.signals(f, key), C.signals(f.iloc[:400], key)
    for col in ("entry", "exit"):
        assert (a[col].iloc[:400] == b[col]).all()
    assert np.allclose(a["stop_dist"].iloc[:400], b["stop_dist"], equal_nan=True)


@pytest.mark.parametrize("key", C.STRATEGIES)
def test_past_result_does_not_change_when_days_are_added(frames, key):
    cut = frames["S0"].index[-40]
    long = C.simulate(frames, key, start="2025-06-02")["equity"]
    short = C.simulate({k: f[f.index <= cut] for k, f in frames.items()}, key, start="2025-06-02")["equity"]
    assert np.allclose(long.loc[:cut], short)


@pytest.mark.parametrize("key", C.STRATEGIES)
def test_accounting_limits_and_no_day_trade(frames, key):
    meta = {k: (k, f"g{i % 3}", False) for i, k in enumerate(frames)}
    r = C.simulate(frames, key, start="2025-01-02", meta=meta)
    held = sum(h["shares"] * h["close"] for h in r["holdings"])
    assert r["cash"] >= 0 and r["cash"] + held == pytest.approx(r["equity"].iloc[-1])
    cost_in = sum(h["shares"] * h["entry_px"] * (1 + C.FEE) for h in r["holdings"])
    assert r["cash"] == pytest.approx(r["capital"] + sum(t["pnl"] for t in r["trades"]) - cost_in)
    assert all(t["exit"] > t["entry"] and t["shares"] >= 1 for t in r["trades"])
    assert r["exposure"] <= C.LIMITS["exposure"] + .05 and len(r["holdings"]) <= C.LIMITS["slots"]


def _flat(n=70, p=100.0):
    return [(p, p + 1, p - 1, p)] * n


def _gap(after):
    return C.prepare(bars(_flat() + [(95, 97, 94, 96)] + after))          # 前一日低點 99；跳空 5%、收紅、未回補


def test_gap_entry_target_stop_and_hold():
    f = _gap([(96, 97, 95, 96), (97, 99.5, 96, 99)])
    r = C.simulate({"x": f}, "gap", start=f.index[70], limits=FREE)
    t = r["trades"][0]
    assert t["entry"] == f.index[71] and t["exit"] == f.index[72] and t["reason"] == "缺口回補"
    assert t["entry_px"] == pytest.approx(96 * (1 + C.SLIP)) and t["exit_px"] == pytest.approx(99 * (1 - C.SLIP))
    net = t["exit_px"] * (1 - C.FEE - C.TAX) / (t["entry_px"] * (1 + C.FEE)) - 1
    assert t["pct"] == pytest.approx(net)
    f = _gap([(96, 97, 95, 96), (93, 99.5, 92, 95)])                       # 同日又跌破停損又到目標：先算停損，且以開盤價成交
    t = C.simulate({"x": f}, "gap", start=f.index[70], limits=FREE)["trades"][0]
    assert t["reason"] == "停損" and t["exit_px"] == pytest.approx(93 * (1 - C.SLIP))
    f = _gap([(96, 97, 95, 96)] * 12)
    t = C.simulate({"x": f}, "gap", start=f.index[70], limits=FREE)["trades"][0]
    assert t["reason"] == "持有期滿" and t["hold"] == 10


def test_entry_day_is_never_sold():
    f = _gap([(96, 97, 90, 91), (91, 92, 90, 91)])                         # 進場當天就跌破停損：隔天才能賣
    t = C.simulate({"x": f}, "gap", start=f.index[70], limits=FREE)["trades"][0]
    assert t["entry"] == f.index[71] and t["exit"] == f.index[72]


def test_locked_limit_prices_do_not_fill():
    f = _gap([(105.6, 105.6, 105.6, 105.6), (106, 107, 105, 106)])
    assert not C.simulate({"x": f}, "gap", start=f.index[70], limits=FREE)["trades"]
    f = _gap([(96, 97, 95, 96), (86.4, 86.4, 86.4, 86.4), (80, 81, 79, 80)])  # 跌停鎖死賣不掉，隔天才出
    t = C.simulate({"x": f}, "gap", start=f.index[70], limits=FREE)["trades"][0]
    assert t["exit"] == f.index[73] and t["exit_px"] == pytest.approx(80 * (1 - C.SLIP))


def test_trailing_stop_only_moves_up():
    f = C.prepare(bars([(100 - i * .2,) * 1 + (100.5 - i * .2, 99.5 - i * .2, 100 - i * .2) for i in range(70)]
                       + [(90 + i * 2, 92 + i * 2, 89 + i * 2, 91 + i * 2) for i in range(15)] + [(118 - i * 3, 119 - i * 3, 115 - i * 3, 116 - i * 3) for i in range(8)]))
    r = C.simulate({"x": f}, "trailing", start=f.index[68], limits=FREE)
    t = r["trades"][0]
    assert t["reason"] == "移動停損" and t["exit_px"] > t["entry_px"]


def test_emergency_stop_flattens_and_stays_off(frames):
    r = C.simulate(frames, "macd", start="2025-01-02", limits={"emergency": -.01})
    assert r["halted"] and not r["plan"] and "緊急停止" in r["halts"][-1]["label"]
    day = r["halts"][-1]["day"]
    after = r["equity"].loc[day:].iloc[3:]
    assert not r["holdings"] and after.nunique() == 1 and not [t for t in r["trades"] if t["entry"] > day]


def test_weekly_breaker_lasts_the_whole_week(frames):
    r = C.simulate(frames, "donchian", start="2025-01-02", limits={"week": -.004, "day": -9, "month": -9})
    weeks = {}
    for h in r["halts"]:
        if "單週" in h["label"]:
            weeks[h["day"].isocalendar()[:2]] = h["day"]
    assert weeks and len(weeks) == sum("單週" in h["label"] for h in r["halts"])
    for t in r["trades"]:
        hit = weeks.get(t["entry"].isocalendar()[:2])
        assert hit is None or t["entry"] <= hit


@pytest.mark.parametrize("day", ["2026-12-18", "2026-12-19", "2026-12-24", "2026-12-26"])
def test_manual_stop_works_on_trading_days_and_holidays(frames, day):
    ev = [{"date": day, "action": "stop"}]
    for key in C.STRATEGIES:
        r = C.simulate(frames, key, start="2025-01-02", events=ev)
        assert r["halted"] and not r["plan"] and not [t for t in r["trades"] if t["entry"] > pd.Timestamp(day)]
        assert all(h["out"] for h in r["holdings"])
    back = C.simulate(frames, "macd", start="2025-01-02", events=ev[:0] + [{"date": "2025-03-03", "action": "stop"}, {"date": "2025-03-10", "action": "resume"}])
    assert not [t for t in back["trades"] if pd.Timestamp("2025-03-03") < t["entry"] <= pd.Timestamp("2025-03-10")]
    assert [t for t in back["trades"] if t["entry"] > pd.Timestamp("2025-03-10")]


def test_bad_rows_are_dropped_not_filled():
    f = walk(1, 100)
    f.iloc[10, 3], f.iloc[20, 0], f.iloc[30, 1] = np.nan, 0, 1
    assert len(C.prepare(f)) == 97 and C.prepare(f.iloc[:50]) is None and C.prepare(None) is None


def test_buy_and_hold_and_verdict():
    f = C.prepare(bars([(100, 101, 99, 100)] * 70 + [(100, 121, 99, 120)]))
    e = C.buy_and_hold({"x": f}, f.index[60])
    assert e.iloc[-1] / C.CAPITAL == pytest.approx(1.2 * (1 - C.SLIP) * (1 - C.FEE - C.TAX) / ((1 + C.SLIP) * (1 + C.FEE)))
    good, seg = dict(ret=30, mdd=10), [dict(ret=5)] * 3
    assert C.verdict(good, seg, dict(n=30), dict(ret=20), [dict(ret=4)] * 3)["ok"]
    for s, g, n, b in ((dict(ret=19, mdd=10), seg, 30, 4), (dict(ret=30, mdd=15), seg, 30, 4), (good, seg, 29, 4), (good, seg, 30, 6), (dict(ret=None, mdd=None), seg, 30, 4)):
        assert not C.verdict(s, g, dict(n=n), dict(ret=20), [dict(ret=b)] * 3)["ok"]


# ---------------------------------------------------------------- 每日執行
NOW = datetime(2026, 12, 25, 2, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def result():
    w = J.universe()[:14]
    if J.BENCH not in {x[0] for x in w}:
        w = w[:13] + [x for x in J.universe() if x[0] == J.BENCH]
    return J.build({x[0]: C.prepare(walk(i, 700)) for i, x in enumerate(w)}, {"events": []}, NOW, w)


def test_result_is_valid_strict_json(result):
    text = json.dumps(result, ensure_ascii=False, allow_nan=False)
    d = json.loads(text)
    assert P.valid(d) and d["data_date"] == "2026-12-24" and d["window"][0] == "2024-12-24"
    assert not P.valid({**d, "schema": 2}) and not P.valid({**d, "strategies": {}}) and not P.valid(None)


def test_universe_excludes_leverage_and_emerging():
    codes = {w[0] for w in J.universe()}
    assert "00631L" not in codes and "7974" not in codes and J.BENCH in codes


def test_unfinished_day_is_not_a_close():
    f = walk(1, 100)
    assert J.closed_only(f, datetime(2026, 12, 24, 3, tzinfo=timezone.utc)).index[-1] == pd.Timestamp("2026-12-23")
    assert J.closed_only(f, datetime(2026, 12, 24, 7, tzinfo=timezone.utc)).index[-1] == pd.Timestamp("2026-12-24")


def test_too_little_data_is_not_published():
    w = J.universe()[:10]
    with pytest.raises(RuntimeError):
        J.build({w[0][0]: C.prepare(walk(1))}, {"events": []}, NOW, w)


def test_control_fails_safe(tmp_path):
    p = tmp_path / "control.json"
    assert J.read_control(p) == {"events": []}
    for bad in ("{", '{"events":[{"date":"x","action":"stop"}]}', '{"events":[{"date":"2026-12-25","action":"go"}]}', "[]"):
        p.write_text(bad, encoding="utf-8")
        c = J.read_control(p)
        assert c["broken"] and c["events"][-1]["action"] == "stop"
        assert J.apply_action(c, "run", "2026-12-28")["events"][-1]["action"] == "stop"
    c = J.apply_action({"events": []}, "stop", "2026-12-28")
    assert J.apply_action(c, "stop", "2026-12-29") == c
    assert J.apply_action(c, "resume", "2026-12-30")["events"][-1]["action"] == "resume"


def test_stop_is_saved_even_if_prices_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(J, "fetch", lambda sym: None)
    with pytest.raises(RuntimeError):
        J.main(["--out", str(tmp_path), "--control", str(tmp_path / "control.json"), "--action", "stop"])
    assert json.loads((tmp_path / "control.json").read_text(encoding="utf-8"))["events"][-1]["action"] == "stop"
    assert not (tmp_path / "latest.json").exists()


def test_code_cannot_trade():
    text = "".join((ROOT / "desk_ui" / f).read_text(encoding="utf8") for f in ("classic.py", "classic_job.py", "classic_page.py"))
    names = {a.name.split(".")[0] for n in ast.walk(ast.parse(text.replace("from __future__ import annotations", ""))) if isinstance(n, ast.Import) for a in n.names}
    assert not names & {"shioaji", "ccxt", "fubon_neo", "esun_trade"}
    for word in ("place_order", "api_key", "secret"):
        assert word not in text.lower()
    flow = (ROOT / ".github/workflows/classic_strategies.yml").read_text(encoding="utf8")
    assert "secrets." not in flow and "strategy-data" in flow and "--force" not in flow and "HEAD:main" not in flow


# ---------------------------------------------------------------- 頁面
def _page(monkeypatch, d, stop=False, theme="極淨白", late=0):
    monkeypatch.setattr(P, "lag", lambda *a: late)
    monkeypatch.setattr(P, "load", (lambda: d) if d else (lambda: 1 / 0))
    monkeypatch.setattr(P, "load_control", lambda: stop)
    at = AppTest.from_string("from desk_ui.classic_page import render\nrender()", default_timeout=30)
    at.session_state["user_data"] = {"ui_theme": theme}
    return at


def _text(at):
    return "\n".join(x.value for kind in (at.markdown, at.caption, at.warning, at.error) for x in kind)


@pytest.mark.parametrize("theme", ["極淨白", "深空曜石"])
def test_page_renders(monkeypatch, result, theme):
    at = _page(monkeypatch, result, theme=theme).run()
    assert not at.exception
    t = _text(at)
    assert all(s["name"] in t for s in C.STRATEGIES.values()) and "不會下單" in t and "不是買賣建議" in t
    assert t.count("未通過驗證") + t.count(">通過驗證<") >= 6


def test_page_emergency_stop_hides_entries(monkeypatch, result):
    d = json.loads(json.dumps(result))
    d["strategies"]["ema"]["live"]["plan"] = [dict(code="2330", name="台積電", close=100.0, shares=10, stop=95.0, target=None)]
    at = _page(monkeypatch, d).run()
    assert "2330 台積電" in _text(at)
    at.toggle(key="classic_stop").set_value(True).run()
    assert not at.exception and "2330 台積電" not in _text(at) and "緊急停止中" in _text(at)
    at = _page(monkeypatch, d, stop=True).run()
    assert "2330 台積電" not in _text(at) and "每日排程已由站長緊急停止" in _text(at)


def test_page_without_data_is_pending(monkeypatch):
    at = _page(monkeypatch, None).run()
    assert not at.exception and "★待核對：讀不到每日結果" in _text(at)


def test_table_escapes_html():
    assert "<script>" not in P.table(["a"], [["<script>"]]) and "★待核對" in P.table(["a"], [[None], [(None,)]])


def test_stale_plan_is_not_listed(monkeypatch, result):
    d = json.loads(json.dumps(result))
    d["strategies"]["ema"]["live"]["plan"] = [dict(code="2330", name="台積電", close=100.0, shares=10, stop=95.0, target=None)]
    t = _text(_page(monkeypatch, d, late=1).run())
    assert "2330 台積電" not in t and "計畫已經過期" in t


def test_idle_last_segment_does_not_beat_benchmark():
    seg = [dict(ret=5)] * 3
    v = C.verdict(dict(ret=30, mdd=10), seg, dict(n=30), dict(ret=20), [dict(ret=4)] * 3, active=False)
    assert not v["ok"] and [c["ok"] for c in v["checks"]] == [True, False, True, True]


def test_start_dates_are_reported(result):
    for s in result["strategies"].values():
        assert len(s["starts"]) == 4 and s["starts"][0]["ret"] == s["stats"]["ret"]


TWSE = {"stat": "OK", "date": "20261224", "tables": [{"fields": []}, {"fields": ["證券代號", "名稱", "量", "筆", "額", "開", "高", "低", "收盤價"], "data": [
    ["2330", "台積電", "14,879,244", "1", "1", "2,100.00", "2,140.00", "2,095.00", "2,120.00", "<p style= color:red>+</p>", "55.00"],
    ["2412", "中華電", "5,000", "1", "1", "169.5", "171.5", "169", "170", "<p style= color:green>-</p>", "0.50"],
    ["9999", "除息", "5,000", "1", "1", "10", "10", "10", "10", "<p>X</p>", "0.00"], ["8888", "無成交", "0", "0", "0", "--", "--", "--", "--", "<p> </p>", "0.00"]]}]}
TPEX = {"stat": "ok", "date": "20261224", "tables": [{"fields": ["代號", "名稱", "收盤 ", "漲跌", "開盤 ", "最高 ", "最低", "成交股數"], "data": [
    ["6488", "環球晶", "524.00", "+8.00", "538.00", "538.00", "516.00", "2,979,000"], ["6231", "系微", "281", "除權", "289", "299", "269", "1"]]}]}


def test_official_close_parsing():
    from datetime import date
    r = J.official_day(date(2026, 12, 24), lambda u: TWSE if "twse" in u else TPEX)
    assert r["2330"] == (2100, 2140, 2095, 2120, 14879244, 55) and r["2412"][5] == -.5 and r["6488"] == (538, 538, 516, 524, 2979000, 8)
    assert set(r) == {"2330", "2412", "6488"}
    assert J.official_day(date(2026, 12, 25), lambda u: TWSE if "twse" in u else TPEX) == {}      # 日期不符不採用
    assert J.official_day(date(2026, 12, 24), lambda u: 1 / 0) == {}


def test_fill_latest_only_when_prices_connect():
    f = bars(_flat(80), end="2026-12-23")
    row = (101, 103, 100, 102, 5e6, 2)
    out, days = J.fill_latest({"a": f, "b": f, "c": f, "d": None}, NOW, lambda d: {"a": row, "b": (201, 203, 200, 202, 5e6, 2)} if d.day == 24 else {})
    assert days == ["2026-12-24"] and out["a"].Close.iloc[-1] == 102 and len(out["a"]) == 81
    assert len(out["b"]) == len(out["c"]) == 80 and out["d"] is None
    assert len(f) == 80


def test_price_breaks_are_cut_not_repaired():
    f = C.prepare(bars(_flat(80) + _flat(70, 130.0)))
    g, day = J.continuous(f)
    assert day == f.index[80].date().isoformat() and len(g) == 70 and g.Close.iloc[0] == 130
    assert J.continuous(C.prepare(bars(_flat(80) + _flat(20, 130.0))))[0] is None      # 剩太少就不用
    ok = C.prepare(bars(_flat(80) + _flat(5, 110.0)))
    assert J.continuous(ok) == (ok, None) or J.continuous(ok)[1] is None


def test_top_winners():
    t = [dict(code="a", pnl=p, pct=p / 100) for p in (90, 30, -20, 10, -10)]
    b = J.top_winners(t, {"a": ("甲", "", False)})
    assert b["share"] == 130 and b["rows"][0] == "a 甲 +90%"
    assert J.top_winners([dict(code="a", pnl=-1, pct=-.1)], {"a": ("甲",)}) == dict(share=None, rows=[])
