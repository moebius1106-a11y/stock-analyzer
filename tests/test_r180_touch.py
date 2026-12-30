"""R18.0 均線盯盤：資料整理、只觀察不下單、海外比較基準、畫面內容。合成資料，不連網。"""
import json
import re
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import paper_job, paper_page, touch_page as T

ROOT = Path(__file__).resolve().parents[1]
AT = lambda *a: datetime(*a, tzinfo=T.TAIPEI)


def day(d, base, hole=None):
    v = []
    for i in range(54):
        v += [None] * 4 if i == hole else [base + i, base + i + 3, base + i - 2, base + i + 1]
    return [d, v]


def test_index_bars_skip_missing_and_keep_taipei_time():
    b = T.index_bars([day("2026-12-28", 38000), day("2026-12-29", 38100, hole=1)])
    assert len(b) == 54 + 53 and b[0] == [int(AT(2026, 12, 28, 9).timestamp()), 38000, 38003, 37998, 38001]
    assert b[55][0] == int(AT(2026, 12, 29, 9, 10).timestamp())          # 缺的 09:05 不補
    assert len(T.index_bars([day(f"2026-12-{x}", 1) for x in range(10, 28)], keep=3)) == 162


def test_frame_bars_reject_bad_rows():
    ix = pd.DatetimeIndex([AT(2026, 12, 29, 9, 5 * i) for i in range(4)])
    f = pd.DataFrame(dict(Open=[10, 11, float("nan"), 12], High=[11, 10, 12, 13], Low=[9, 9, 9, 11], Close=[10, 11, 11, 12.5]), index=ix)
    assert [b[4] for b in T.frame_bars(f)] == [10, 12.5]
    assert T.frame_bars(None) == T.frame_bars(f.tz_localize(None)) == []


def test_stock_thresholds_scale_with_its_own_range():
    bars = [[i, 100, 101, 99, 100] for i in range(600)]
    p = T.stock_params(bars)
    assert p["reset"] == pytest.approx(200 / 108 * 2, abs=1e-3) and p["touch"] == pytest.approx(30 / 108 * 2, abs=1e-3)
    q = T.stock_params([[i, 2140, 2141, 2140, 2140] for i in range(600)])
    assert q["touch"] == 5 and q["reject"] == 10 and set(q) == set(T.POINTS)      # 高價股最少一檔
    assert T.stock_params([]) is None


def test_overseas_change_starts_from_the_last_taiwan_close():
    t0 = AT(2026, 12, 29, 9)
    bars = [[int((t0 + timedelta(minutes=5 * i)).timestamp()), 1, 1, 1, 100 + (i >= 54) * 2] for i in range(300)]
    v, close = T.since_close(bars, AT(2026, 12, 30, 9))
    assert (round(v, 6), close) == (2.0, AT(2026, 12, 29, 13, 30))
    late = [b for b in bars if b[0] < AT(2026, 12, 29, 13, 20).timestamp()]
    assert T.since_close(late, AT(2026, 12, 29, 13, 31)) is None and T.since_close([], AT(2026, 12, 30, 9)) is None
    fri = [[int((AT(2026, 12, 25, 13) + timedelta(minutes=5 * i)).timestamp()), 1, 1, 1, 100] for i in range(700)]
    assert T.since_close(fri, AT(2026, 12, 27, 22))[1] == AT(2026, 12, 25, 13, 30)       # 週末回到週五


def test_stale_data_is_flagged():
    b = lambda t: [[int(t.timestamp()), 1, 1, 1, 1]]
    assert T.stale(b(AT(2026, 12, 29, 13, 25)), AT(2026, 12, 30, 10)) and not T.stale(b(AT(2026, 12, 30, 9, 40)), AT(2026, 12, 30, 10))
    assert not T.stale(b(AT(2026, 12, 29, 13, 25)), AT(2026, 12, 30, 8)) and not T.stale([], AT(2026, 12, 30, 10))
    assert T.stale(b(AT(2026, 12, 26, 9)), AT(2026, 12, 26, 12), always_open=True)


def test_it_only_watches():
    code = (ROOT / "desk_ui/touch_page.py").read_text(encoding="utf-8")
    rules = (ROOT / "desk_ui/touch_rules.js").read_text(encoding="utf-8")
    view = (ROOT / "desk_ui/touch_view.html").read_text(encoding="utf-8")
    assert "MIT License" in rules and "Permission is hereby granted" in rules and "ma-touch-monitor" in rules
    assert "'short'" not in view and view.count("direction:'long'") == 2 and "long:true" in view
    assert not re.search(r"fetch\(|XMLHttp|WebSocket|localStorage|https?://", view)
    for other in ("paper.py", "paper_job.py", "classic.py", "classic_job.py", "verdict.py", "entry.py"):
        assert "touch" not in (ROOT / "desk_ui" / other).read_text(encoding="utf-8")            # 不接自動進場與主結論
    for bad in ("requests", "simulate(", "shioaji", "write_text", "api_key"):
        assert bad not in code


@pytest.mark.skipif(not shutil.which("node"), reason="需要 node")
def test_rules_walk_through_a_touch(tmp_path):
    js = (ROOT / "desk_ui/touch_rules.js").read_text(encoding="utf-8") + """
const run=ps=>{const s=freshState(),o=[];ps.forEach((p,i)=>{const r=evaluate(s,new Date(1e12+i*6e4),p,1000,[],{direction:'long'});if(r.event!=='none')o.push([r.event,r.stopRef])});return [o,s.phase]};
console.log(JSON.stringify([run([1300,1025,1010,1055]),run([1300,1025,900]),run([1300,1025,1055,1009,1005,1100,1210,1020])]));"""
    f = tmp_path / "t.js"
    f.write_text(js, encoding="utf-8")
    a, b, c = json.loads(subprocess.run(["node", str(f)], capture_output=True, text=True, check=True, timeout=30).stdout)
    assert a == [[["touch_warning", None], ["long_signal", 1010]], "signal"]
    assert b == [[["touch_warning", None], ["invalidated", None]], "invalidated"]
    assert [x[0] for x in c[0]] == ["touch_warning", "long_signal", "stop_broken", "touch_warning"]      # 冷卻後要離開 200 點才再觀察


@pytest.fixture
def page(monkeypatch):
    days = [day((datetime(2026, 12, 1) + timedelta(days=i)).strftime("%Y-%m-%d"), 38000 + i) for i in range(20)]
    monkeypatch.setattr(paper_page, "load", lambda: ({}, days))
    monkeypatch.setattr(paper_page, "load_today", lambda: [])
    monkeypatch.setattr(T, "fetch", lambda s: [])
    return AppTest.from_string("from desk_ui import touch_page\ntouch_page.render(dark=False)", default_timeout=60)


def text(a):
    return "\n".join([x.value for x in [*a.markdown, *a.caption, *a.warning]])


def test_tabs_render_and_missing_data_is_marked(page):
    a = page.run()
    assert not a.exception and "只觀察、不下單" in text(a)
    for tab, want in (("個股", "★待核對：暫時讀不到"), ("海外影響", "不下單、也不給進出場訊號"), ("回測與規則", "沒有接到微台模擬或任何自動進場")):
        a.session_state["touch_tab"] = tab
        a.run()
        assert not a.exception and want in text(a), tab
    assert "55%" in text(a) and "本站不建議做空" in text(a)


def test_html_is_self_contained_and_escaped():
    h = T.view_html(bars=[], dark=False, name="</script><b>", unit="", dp=0, judge=True)
    assert "</script><b>" not in h and "__DATA__" not in h and "__RULES__" not in h
    assert paper_job.LIVE_START == "2026-12-28"


def test_backtest_text_matches_the_table():
    rows = {r[0]: r for r in T.TOUCH_TEST}
    assert sum(r[1] for k, r in rows.items() if k[1:2] == " " and "%" in k) == rows["全部"][1] == 91
    assert rows["全部"][3] - rows["隨機進場（對照）"][3] < 5
