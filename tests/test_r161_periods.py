"""R16.1：週 K／月 K 籌碼加總、兩頁分數一致、均線名稱、主動式 ETF 標示。只用合成資料。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from desk_ui import chips as C, chips_job as J, chips_plus as CP
from tests.test_r150_chips import TODAY, make_index, page, price, stock, text

ROOT = Path(__file__).resolve().parents[1]
FLOWS = {"外資買賣超": "f", "投信買賣超": "t", "自營商買賣超": "s"}


def varied():
    """每天數字都不同，最後一天方向與整段相反：只取最後一天就一定會錯。"""
    st = stock()
    n = len(st["d"]["dates"])
    for j, k in enumerate("fts", 1):
        st["d"][k] = [-(i * 7 % 13 + 1) * 10.0 * j for i in range(n)]
        st["d"][k][-1] = 5.0 * j
    st["d"]["mg"] = [20000.0 + (i * 11 % 17) * 30 for i in range(n)]
    st["d"]["dt"] = [1000.0 + i for i in range(n)]
    return st


def by_period(st, arr, tf):
    out = {}
    for day, v in zip(st["d"]["dates"], arr):
        out.setdefault(CP.period_key(day, tf), []).append(v)
    return out


@pytest.mark.parametrize("tf", ["週", "月"])
def test_flows_are_summed_over_the_whole_period(tf):
    st, px = varied(), price()
    p = CP.resample_price(px, tf)
    keys = [p["spans"][d][0] for d in p["days"]]
    for kind, k in FLOWS.items():
        title, _, ys, unit = CP.kline_subpanel(st, p, p["days"], kind)
        want = by_period(st, st["d"][k], tf)
        assert ys[-1] == pytest.approx(sum(want[keys[-1]])) and ys[-2] == pytest.approx(sum(want[keys[-2]]))
        assert ys[-2] < 0 and f"{tf}合計" in title and unit == "張"
    three = CP.kline_subpanel(st, p, p["days"], "三大法人")[2]
    assert three[-1] == pytest.approx(sum(CP.kline_subpanel(st, p, p["days"], k)[2][-1] for k in FLOWS))
    # 融資增減＝期末減前一期期末
    mg, diff = by_period(st, st["d"]["mg"], tf), CP.kline_subpanel(st, p, p["days"], "融資增減")[2]
    assert diff[-1] == pytest.approx(mg[keys[-1]][-1] - mg[keys[-2]][-1])
    # 當沖比重：整段當沖除以整段成交量
    dt = by_period(st, st["d"]["dt"], tf)[keys[-2]]
    assert CP.kline_subpanel(st, p, p["days"], "當沖比重")[2][-2] == pytest.approx(sum(dt) / (10000 * len(dt)) * 100)


def test_balances_use_the_period_end_and_daily_is_unchanged():
    st, px = varied(), price()
    p = CP.resample_price(px, "月")
    assert CP.kline_subpanel(st, p, p["days"], "融資餘額")[2][-1] == st["d"]["mg"][-1]
    assert CP.kline_subpanel(st, p, p["days"], "外資持股比率")[2][-1] == st["d"]["fr"][-1]
    assert CP.kline_subpanel(st, px, px["days"][-3:], "外資買賣超")[2] == st["d"]["f"][-3:]
    assert "合計" not in CP.kline_subpanel(st, px, px["days"][-3:], "外資買賣超")[0]
    for tf in ("週", "月"):
        for kind in CP.SUBPANEL_OPTIONS:
            q = CP.resample_price(px, tf)
            assert len(CP.kline_subpanel(st, q, q["days"], kind)[2]) == len(q["days"])


def test_a_missing_day_leaves_the_period_blank():
    st, px = varied(), price()
    st["d"]["f"][-1] = None
    p = CP.resample_price(px, "週")
    assert CP.kline_subpanel(st, p, p["days"], "外資買賣超")[2][-1] is None
    assert CP.kline_subpanel(st, p, p["days"], "三大法人")[2][-1] is None
    assert CP.kline_subpanel(st, p, p["days"], "投信買賣超")[2][-1] is not None
    # 日線比籌碼多一天（盤中）：算到最新籌碼日；籌碼中間整天不見：留空
    st = varied()
    late = {**st, "d": {k: v[:-1] for k, v in st["d"].items()}}
    p = CP.resample_price(px, "月")
    last = CP.period_key(late["d"]["dates"][-1], "月")
    assert CP.kline_subpanel(late, p, p["days"], "外資買賣超")[2][-1] == pytest.approx(sum(by_period(late, late["d"]["f"], "月")[last]))
    hole = {**st, "d": {k: v[:-3] + v[-2:] for k, v in st["d"].items()}}
    assert CP.kline_subpanel(hole, p, p["days"], "外資買賣超")[2][-1] is None
    # 籌碼比日線晚開始：第一段缺日，不能只加一部分
    short = {**st, "d": {k: v[-30:] for k, v in st["d"].items()}}
    ys = CP.kline_subpanel(short, p, p["days"], "外資買賣超")[2]
    first = CP.period_key(short["d"]["dates"][0], "月")
    assert ys[[p["spans"][d][0] for d in p["days"]].index(first)] is None


def test_one_score_for_both_pages():
    ix = pd.bdate_range(end="2026-12-24", periods=260)
    c = [100 + i * .2 + (i % 5) for i in range(260)]
    frame = pd.DataFrame(dict(Open=c, High=[v + 1 for v in c], Low=[v - 1 for v in c], Close=c, Volume=[1e7] * 260), index=ix)
    meta = {"2330": ("2330", "2330.TW", "測試", "核心", False)}
    st = stock()
    for r in st["fin"]:                      # 高負債：以前只有個股頁會扣分
        r[9] = 20000.0
    idx = J.build_index({"2330": st}, meta, {"2330": frame}, TODAY, pd.Timestamp("2026-12-25 21:47", tz="Asia/Taipei").to_pydatetime(), [])
    row = idx["rows"]["2330"]
    x = C.facts(st, J.as_price(frame), TODAY)
    mine, listed = CP.shared_profile(st, price(), x), CP.index_row_style(row)
    assert mine["scores"] == listed["scores"] and mine["best"] == listed["best"] and mine["best_score"] == listed["best_score"]
    assert listed["quality_badge"][0] == CP.health_check(st, price(), x)["quality_badge"][0]
    json.dumps(idx, allow_nan=False), json.dumps(st, allow_nan=False)
    assert C.valid(st)
    st["style"]["day"] = "2020-01-01"        # 過期的那一份不能沿用
    assert CP.shared_profile(st, price(), x) == CP.style_profile(st, price(), x)


def test_active_etf_is_not_called_an_index_fund():
    x = C.facts(stock(), price(), TODAY)
    assert CP.health_check({**stock(), "code": "00981A"}, price(), x, etf=True)["quality_badge"][0] == "主動式 ETF"
    assert CP.health_check({**stock(), "code": "0050"}, price(), x, etf=True)["quality_badge"][0] == "指數分散"
    assert CP.index_row_style(dict(name="主動測試", etf=True))["quality_badge"][0] == "主動式 ETF"


def test_page_names_and_wording(monkeypatch):
    at = page(monkeypatch, varied(), make_index()).run()
    at.radio(key="chips_section").set_value("K 線與事件").run()
    assert "20MA（月線）" in text(at)
    at.radio(key="chips_tf").set_value("週").run()
    assert not at.exception and "20 週均線" in text(at) and "20MA（月線）" not in text(at) and "整週加總" in text(at)
    at.radio(key="chips_tf").set_value("月").run()
    assert not at.exception and "20 月均線" in text(at) and "整月加總" in text(at)
    for f in ("desk_ui/chips_page.py", "desk_ui/chips_plus.py", "desk_ui/news.py", "CHANGELOG.md"):
        assert "速配" not in (ROOT / f).read_text(encoding="utf8")
