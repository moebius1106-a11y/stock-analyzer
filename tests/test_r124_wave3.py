"""R12.4 第三波：十大指標×葛蘭碧。離線、合成資料。"""
import math
import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from streamlit.testing.v1 import AppTest

import chip_research as cr
import market_screener_v1110 as ms
import stock_analysis_v117 as sa
import desk_ui
from desk_ui import external_score as xs

ROOT = Path(__file__).resolve().parents[1]
raw = lambda f: getattr(f, "__wrapped__", f)


def bars(n=270, seed=3, end=date(2026, 12, 22)):
    r = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(r.normal(0, .015, n)))
    days, d = [], end
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d -= timedelta(days=1)
    return [dict(date=t, open=float(x * .998), high=float(x * 1.01), low=float(x * .99), close=float(x), volume=float(v))
            for t, x, v in zip(days[::-1], c, r.integers(1e6, 5e6, n))]


def vix(key, change=0.0):
    lv = next(v for v in xs.VIX_LEVELS if v[0] == key)
    return dict(zip(("key", "label", "threshold", "ratio", "chase"), lv), percentile=80.0, change=change, close=20.0)


# ---- D1：文字上限＝公式實際上限
@pytest.mark.parametrize("key", ["normal", "cautious", "high_risk", "extreme"])
@pytest.mark.parametrize("change", [0.0, 25.0])
def test_text_cap_equals_formula_cap(key, change):
    v = vix(key, change)
    best = max(xs.decide(t, t, v, [])["position"] for t in range(-100, 101, 5))
    cap, text = xs.position_cap(v)
    assert cap == pytest.approx(best) and f"{cap * 100:.0f}%" in text
    if key in ("high_risk", "extreme"):
        assert "門檻" not in text and "上限 40%" not in text and "上限 25%" not in text


def test_position_cap_without_filter():
    assert xs.position_cap(None) == (1.0, "")


# ---- 前一日數值
def test_bbands_and_obv_have_previous_values():
    b = bars()
    now, before = (xs.indicators(w, sa.compute_series(w)) for w in (b, b[:-1]))
    for k in ("bbands", "obv"):
        assert now[k]["prev"] != "—" and now[k]["prev"] == before[k]["value"]


# ---- 葛蘭碧
def test_granville_notes_and_volume_tag():
    c = [100 + i * .5 for i in range(40)] + [112.0]       # 均線上升中跌破月線＝規則 2
    low, high = xs.granville(c, [1000.0] * 40 + [500.0], 20, 8), xs.granville(c, [1000.0] * 40 + [3000.0], 20, 8)
    assert low["hits"] == high["hits"] == [2]
    assert low["volume_ok"] == [2] and high["volume_ok"] == []
    assert set(low["notes"]) == set(range(1, 9)) and "跌破" in low["notes"][2] and "倍" in low["notes"][2]


def test_granville_survives_bad_input():
    c = [100.0 + i for i in range(40)]
    assert xs.granville(c, [], 20, 8)["vol_ratio"] is None
    assert xs.granville(c, [0.0] * 40, 20, 8)["volume_ok"] == []
    assert xs.granville([0.0] * 40, [1.0] * 40, 20, 8) is None
    assert xs.granville(c[:-1] + [float("nan")], [1.0] * 40, 20, 8) is None


# ---- 進出場
def test_entry_exit_pending_on_short_or_bad():
    ok = sa.compute_series(bars())
    names = [r["name"] for g in ("entry", "exit") for r in xs.entry_exit(ok)[g]]
    short = sa.compute_series(bars(30))
    for s in (short, {**ok, "open": ok["open"][:-1] + [0.0]}, {**ok, "close": ok["close"][:-2] + [0.0, 5.0]}):
        r = xs.entry_exit(s)
        rows = r["entry"] + r["exit"]
        assert [x["name"] for x in rows] == names and not any(x["triggered"] for x in rows)
        assert all("★待核對" in x["note"] for x in rows)


def test_summary_revenue_decline_is_not_price_exit():
    r = lambda n: {"name": n, "triggered": True}
    assert "尚未出現出場" in sa.timing_summary([], [r("營收年增衰退")])
    assert sa.timing_summary([], [r("營收年增衰退"), r("跌破關鍵均線")]).startswith("出現出場訊號")


# ---- 美股明細
def test_index_detail_matches_score():
    c = [100 + math.sin(i / 5) * 3 + i * .1 for i in range(80)] + [111, 112, 113]
    d = xs.index_detail(c)
    assert d["score"] == xs.index_score(c) and d["streak"] >= 2
    t = xs.index_text("S&P 500", d)
    assert "單日" in t and "近 5 日" in t and "連漲" in t
    assert "★待核對" in xs.index_text("S&P 500", xs.index_detail(c[:20]))


# ---- 法人連買
def t86(monkeypatch, table, today=date(2026, 12, 22)):
    asked = []

    def fetch(d, kind):
        asked.append(d)
        if d not in table:
            raise ValueError("未公布")
        return table[d]
    monkeypatch.setattr(cr, "fetch", fetch)
    monkeypatch.setattr(cr, "taipei_today", lambda: today)
    monkeypatch.setattr(sa, "_t86_last_days", raw(sa._t86_last_days))
    from desk_ui import reader
    monkeypatch.setattr(reader, "_dataset", lambda k: {})
    return asked


def rule(code, **kw):
    t = dict(xs._pending_rules(), **kw)
    return next(r for r in sa.enrich_timing_with_public_data(t, code)["entry"] if r["name"] == "法人籌碼連續買超")


BUY = {"三大法人": 1000}
DAYS = cr.market_days(date(2026, 12, 22), 6)


def test_absent_today_breaks_streak(monkeypatch):
    t86(monkeypatch, {DAYS[0]: {"2330": BUY}, **{d: {"2330": BUY, "1234": BUY} for d in DAYS[1:]}})
    r = rule("1234")
    assert not r["triggered"] and "無買賣超" in r["note"]
    assert rule("2330")["triggered"]


def test_unpublished_today_steps_back_once(monkeypatch):
    t86(monkeypatch, {d: {"2330": BUY} for d in DAYS[1:]})
    assert rule("2330")["triggered"]


def test_missing_middle_day_is_pending_and_raises(monkeypatch):
    t86(monkeypatch, {d: {"2330": BUY} for d in DAYS if d != DAYS[2]})
    assert "★待核對" in rule("2330")["note"]
    with pytest.raises(Exception):
        sa._t86_last_days("2026-12-22", 5)


def test_otc_never_queries_twse(monkeypatch):
    asked = t86(monkeypatch, {})
    assert "★待核對" in rule("6488", otc=True)["note"] and asked == []


# ---- 營收與估值
def test_revenue_note_has_month_and_total(monkeypatch):
    from desk_ui import reader
    row = {"資料年月": "11511", "營業收入-當月營收": "163.53", "營業收入-去年當月營收": "100", "營業收入-上月營收": "170",
           "累計營業收入-前期比較增減(%)": "45.29"}
    monkeypatch.setattr(reader, "_dataset", lambda k: {"2330": row})
    monkeypatch.setattr(sa, "_t86_last_days", lambda *a: {})
    r = next(x for x in sa.enrich_timing_with_public_data(xs._pending_rules(), "2330")["entry"] if x["name"] == "營收年增成長")
    assert r["triggered"] and "2026/11" in r["note"] and "+63.53%" in r["note"] and "+45.29%" in r["note"]


def test_zero_pe_is_missing():
    p = {"date": "20261222", "fields": ["證券代號", "證券名稱", "殖利率(%)", "股利年度", "本益比", "股價淨值比"],
         "data": [["1111", "虧", "0.00", 114, "0.00", "1.10"], ["2222", "虧", "1.0", 114, "-", "0"]]}
    t = ms.parse_twse_bwibbu_payload(p)[1]
    assert t["1111"]["pe"] is None and t["1111"]["pbr"] == 1.1 and t["1111"]["div_year"] == "114"
    assert t["2222"]["pe"] is None and t["2222"]["pbr"] is None


def test_valuation_timeout_continues_to_previous_day(monkeypatch):
    import requests

    class R:
        def raise_for_status(self): pass
        def json(self):
            return {"stat": "OK", "date": "20261221", "fields": ["證券代號", "證券名稱", "殖利率(%)", "本益比", "股價淨值比"],
                    "data": [["2330", "台積電", "1.0", "22", "8"]]}

    def get(url, **k):
        if "20261222" in url:
            raise requests.Timeout()
        return R()
    monkeypatch.setattr(requests, "get", get)
    assert raw(sa._twse_valuation_table)("2026-12-22")[0] == "2026-12-21"


def test_otc_valuation_skips_twse(monkeypatch):
    def boom(d): raise AssertionError("不應查詢")
    monkeypatch.setattr(sa, "_twse_valuation_table", boom)
    assert sa.official_valuation({"pe": 5, "sym": "6488.TWO", "bar_day": "2026-12-22"}, "6488", 1.0)["source"] == "Yahoo Finance"


def test_risk_plan_and_code():
    assert sa.compute_risk_plan(10.0, 6.0, 1e6, 0)["atr_stop_2x"] is None
    assert sa._clean_code("2887z1.tw") == "2887Z1" and sa._clean_code("00631L") == "00631L" and sa._clean_code("23Z1") == ""


# ---- 圖表
def test_chart_payload_symbol_and_ma5(monkeypatch):
    seen = {}
    monkeypatch.setattr(desk_ui, "_component", lambda kind: lambda data, key: seen.update(data=data, key=key))
    b = bars()
    s = sa.compute_series(b)
    s["ma5"] = sa._sma(s["close"], 5)
    sa._render_plotly_chart(b[-120:], {k: v[-120:] for k, v in s.items()}, {}, False, code="2881")
    assert seen["data"]["symbol"] == "2881" and seen["key"].endswith("2881")
    assert seen["data"]["bars"][0]["ma5"] is not None


def test_payload_drops_bars_without_price():
    import pandas as pd
    f = pd.DataFrame(bars(20))
    f.loc[5, "low"] = np.nan
    p = desk_ui.payload(f, None, "n", name="x", symbol="1")
    assert len(p["bars"]) == 19 and all(v["low"] for v in p["bars"])


@pytest.mark.skipif(not shutil.which("node"), reason="沒有 node")
def test_chart_js_handles_empty():
    src = (ROOT / "desk_ui" / "chart.js").read_text(encoding="utf8")
    assert re.search(r"s\.guide==='kbar'&&!K\)s\.guide=null", src)
    code = src.replace("export default function", "const f=function") + ";for(const d of [undefined,{},{bars:null},{bars:[]}])f({parentElement:{},data:d});console.log('ok')"
    r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, timeout=30)
    assert r.stdout.strip() == "ok", r.stderr


# ---- 頁面
def page(monkeypatch, b, code="2330", ov=(21.9, None), stale=False):
    monkeypatch.setattr(sa, "is_date_stale", lambda *a, **k: (stale, 0))
    monkeypatch.setattr(sa, "_fetch_stock_cached", lambda s: (b, {"eps_ttm": -1.0}, s + ".TW"))
    monkeypatch.setattr(sa, "_fetch_overnight_cached", lambda *a: ov)
    monkeypatch.setattr(sa, "_us_details_cached", lambda i: ["S&P 500 單日 +1.00%"])
    monkeypatch.setattr(sa, "official_valuation", lambda v, c, p: dict(v, source="證交所公告", val_day="2026-12-21", bps=None, div_year="114"))
    monkeypatch.setattr(sa, "enrich_timing_with_public_data", lambda t, c: t)
    at = AppTest.from_string("import stock_analysis_v117 as m\nm.render_stock_analysis_v117_mode()", default_timeout=30)
    at.session_state["v117_code"] = at.session_state["v117_last_code"] = code
    at.run()
    assert not at.exception
    return at, "\n".join(x.value for g in (at.markdown, at.caption, at.info, at.warning) for x in g)


def test_page_wording(monkeypatch):
    at, t = page(monkeypatch, bars(), ov=(21.9, vix("high_risk")))
    assert "公式部位最多 20%" in t and "上限 40%" not in t
    assert "S&P 500 單日" in t and "股利年度 114" in t and "暫不回推" in t and "回推" in t
    assert "OSC" not in t and "5／20／60" not in t and "🟢" not in t and "🔴" not in t
    assert {m.label: m.value for m in at.metric}["本益比"] == "虧損不適用"
    assert "未通過回測" in t


def test_delisted_shows_history_only(monkeypatch):
    at, t = page(monkeypatch, bars(), code="2314")
    labels = {m.label: m.value for m in at.metric}
    assert "終止上市" in t and "暫停" in t and "進出場時機建議" not in t
    assert labels["建議部位（佔標準部位）"].startswith("暫停") and "建議部位金額" not in labels
    assert at.get("plotly_chart")


def test_fetch_no_longer_blocks_delisted():
    src = (ROOT / "stock_analysis_v117.py").read_text(encoding="utf8")
    assert "or code in _policy.BLOCKED_CODES or code" not in src


def test_modules_are_realigned():
    app = (ROOT / "app.py").read_text(encoding="utf8")
    for m in ("stock_analysis_v117", "market_screener_v1110", "desk_ui"):
        assert f'"{m}"' in app[:app.index("import gemini_client")]
    assert sa.REFRESH_REVISION == ms.REFRESH_REVISION == desk_ui.REFRESH_REVISION
