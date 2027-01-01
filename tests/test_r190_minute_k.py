"""R19.0 個股1分K：資料整理、即時報價彙整、來源標示、只呈現行情。合成資料，不連網。"""
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import minute_k as K

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-12-30"


def at(h, m, s=0, day=DAY):
    return datetime.fromisoformat(day).replace(hour=h, minute=m, second=s, tzinfo=K.TAIPEI)


def frame(n=271, day=DAY, base=100.0, seed=1):
    r = np.random.default_rng(seed)
    c = base * np.cumprod(1 + r.normal(0, .001, n))
    o = np.r_[base, c[:-1]]
    v = np.full(n, 5000.0)
    v[0] = 0
    if n > 270:
        v[270] = 0
    i = pd.DatetimeIndex([at(9, 0, day=day) + timedelta(minutes=k) for k in range(n)]).tz_convert("UTC")
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.0005, "Low": np.minimum(o, c) * .9995, "Close": c, "Volume": v}, index=i)


def quote(h, m, s, price, lots, hi=None, lo=None, **kw):
    return dict(is_trading=True, date_str=DAY.replace("-", ""), time=f"{h:02d}:{m:02d}:{s:02d}", match_price=price, lots=lots, high=hi or price,
                low=lo or price, yesterday_close=99.0) | kw


def test_yahoo_bars_are_cleaned():
    f = frame()
    f.iloc[5, f.columns.get_loc("High")] = 1                                   # 高低顛倒
    f.iloc[6, f.columns.get_loc("Close")] = np.nan
    b = K.yahoo_days(f, at(18, 0))[DAY]
    assert len(b) == 269 and 5 not in b and 6 not in b and b[0]["lots"] is None and b[270]["lots"] is None and b[1]["lots"] == 5
    part = K.yahoo_days(f, at(9, 30, 20))[DAY]
    assert max(part) == 29                                                     # 09:30 那分鐘還沒走完
    assert K.yahoo_days(None, at(10, 0)) == {} and K.yahoo_days(f.tz_localize(None), at(10, 0)) == {}


def test_recorder_builds_minutes_from_quotes():
    r = K.Recorder()
    now = at(10, 2, 30)
    r.add("2330.TW", quote(10, 0, 5, 100, 1000, 101, 99), now)
    r.add("2330.TW", quote(10, 0, 40, 100.5, 1030, 101, 99), now)
    r.add("2330.TW", quote(10, 0, 40, 100.5, 1030, 101, 99), now)              # 重複
    r.add("2330.TW", quote(10, 0, 20, 90, 1010, 101, 90), now)                 # 較舊
    b = r.add("2330.TW", quote(10, 1, 10, 100.2, 1050, 102, 99), now)          # 兩筆之間創新高 102
    assert b[60] == dict(o=100, h=100.5, l=100, c=100.5, lots=30, live=True)
    assert b[61]["h"] == 102 and b[61]["lots"] == 20 and b[61]["c"] == 100.2


def test_recorder_does_not_invent_volume_over_gaps():
    r, now = K.Recorder(), at(10, 30)
    r.add("2330.TW", quote(10, 0, 5, 100, 1000), now)
    b = r.add("2330.TW", quote(10, 20, 5, 105, 9000, 110, 95), now)
    assert sorted(b) == [60, 80] and b[80]["lots"] is None and b[80]["h"] == 105   # 中間 19 分鐘留白


@pytest.mark.parametrize("q", [None, quote(10, 0, 0, 100, 1, date_str="20261229"), quote(10, 0, 0, 100, 1, is_trading=False), quote(10, 59, 0, 100, 1),
                               quote(10, 0, 0, 0, 1)])
def test_recorder_ignores_unusable_quotes(q):
    assert K.Recorder().add("2330.TW", q, at(10, 30)) == {}


def test_recorder_is_bounded_and_drops_old_days():
    r = K.Recorder(limit=2)
    for s in ("1.TW", "2.TW", "3.TW"):
        r.add(s, quote(10, 0, 5, 100, 10), at(10, 1))
    assert list(r.data) == ["2.TW", "3.TW"]
    assert r.add("3.TW", None, at(9, 5, day="2026-12-31")) == {} and "3.TW" not in r.data


def test_merge_prefers_yahoo_and_only_appends():
    bar = lambda live: dict(o=1, h=1, l=1, c=1, lots=1, live=live)
    m = K.merge({0: bar(False), 2: bar(False)}, {1: bar(True), 2: bar(True), 3: bar(True)})
    assert {k: v["live"] for k, v in m.items()} == {0: False, 2: False, 3: True}


def test_group_and_average():
    b = K.yahoo_days(frame(), at(18, 0))[DAY]
    g = K.group(b, 3)
    assert len(g) == 91 and g[0]["o"] == b[0]["o"] and g[0]["c"] == b[2]["c"] and g[0]["h"] == max(b[i]["h"] for i in range(3)) and g[0]["lots"] == 10
    assert g[270] == b[270] and K.group(b, 1) is b
    v = K.vwap(b)
    want = sum((x["h"] + x["l"] + x["c"]) / 3 * x["lots"] for x in b.values() if x["lots"]) / sum(x["lots"] for x in b.values() if x["lots"])
    assert v[0] is None and v[270] == pytest.approx(want)


def test_facts_report_first_break_and_extremes():
    flat = lambda p, lots=10: dict(o=p, h=p, l=p, c=p, lots=lots, live=False)
    b = {m: flat(100 + (m % 2)) for m in range(5)} | {m: flat(100.5) for m in range(5, 30)} | {30: flat(102, 90), 31: flat(99)}
    f = K.facts(b)
    text = [t for _, t in f["events"]]
    assert (30, "第一次收在前 5 分鐘高點 101 之上") in f["events"] and (31, "第一次收在前 5 分鐘低點 100 之下") in f["events"]
    assert (30, "單分鐘最大量 90 張") in f["events"] and (30, "當天高點 102") in f["events"] and [m for m, _ in f["events"]] == sorted(m for m, _ in f["events"])
    assert not any(w in "".join(text) for w in ("買", "賣", "進場", "停損", "空單"))
    assert K.facts({}) == {} and K.span(b, 200, 240) is None


def test_quality_compares_with_official():
    b = K.yahoo_days(frame(), at(18, 0))[DAY]
    hi, lo = max(x["h"] for x in b.values()), min(x["l"] for x in b.values())
    ok = " ".join(K.quality(b, quote(13, 30, 0, 100, 2000, hi, lo), DAY, at(18, 0)))
    bad = " ".join(K.quality(b, quote(13, 30, 0, 100, 2000, hi * 1.01, lo), DAY, at(18, 0)))
    assert "與證交所一致" in ok and "不同" in bad and "以證交所為準" in bad and "集合競價" in ok
    late = " ".join(K.quality({m: x for m, x in b.items() if m < 40}, None, DAY, at(10, 0)))
    assert "慢約 21 分鐘" in late


def test_csv_marks_sources():
    b = {0: dict(o=1, h=1, l=1, c=1, lots=None, live=False), 1: dict(o=1, h=1, l=1, c=1, lots=2, live=True)}
    t = K.to_csv(b, DAY, "2330").decode("utf-8-sig").splitlines()
    assert t[1].endswith("1,1,1,1,,Yahoo 1 分 K") and t[2].endswith("2,證交所報價彙整") and "09:01" in t[2]


APP = """
import streamlit as st
from desk_ui import minute_k as K
K.render(lambda s: st.session_state.get("q"), lambda c: c + (".TWO" if c == "6223" else ".TW"), {"1234.TW": "測試"}, dark=%s)
"""


@pytest.mark.parametrize("dark", [True, False])
def test_page(monkeypatch, dark):
    days = K.yahoo_days(frame(), at(18, 0)) | K.yahoo_days(frame(day="2026-12-29", seed=2), at(18, 0))
    seen = []
    monkeypatch.setattr(K, "fetch", lambda s: seen.append(s) or days)
    a = AppTest.from_string(APP % dark, default_timeout=60)
    a.session_state["q"] = quote(13, 30, 0, 101.5, 2000)
    a.run()
    t = "\n".join(x.value for x in [*a.markdown, *a.caption, *a.warning])
    assert not a.exception and "個股1分K" in t and "不給買賣點" in t and "09:00–10:30" in t and "12:00–13:00" in t and "證交所報價 13:30:00" in t
    assert "★待核對" not in t and "nan" not in t.lower() and a.selectbox(key="mk_day").options == ["12/30", "12/29"]
    a.selectbox(key="mk_day").set_value("2026-12-29").run()
    t = "\n".join(x.value for x in a.markdown)
    assert not a.exception and "Yahoo 1 分 K，12/29 13:30" in t and seen


def test_missing_data_is_said(monkeypatch):
    monkeypatch.setattr(K, "fetch", lambda s: {})
    a = AppTest.from_string(APP % False, default_timeout=60).run()
    assert not a.exception and "讀不到" in a.warning[0].value


def test_it_only_shows_the_market():
    src = (ROOT / "desk_ui/minute_k.py").read_text(encoding="utf-8")
    for bad in ("requests", "shioaji", "write_text", "api_key", "做空", "放空", "verdict"):
        assert bad not in src


def test_no_negative_zero():
    assert K.signed(-0.001) == "0.00%" and K.signed(-1.234) == "-1.23%" and K.signed(.005) in ("0.00%", "+0.01%")
