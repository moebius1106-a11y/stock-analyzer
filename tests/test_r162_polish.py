"""R16.2：評級上限、配息率說明、基期過低、圖表標籤、事件編號與戰報匯率。只用合成資料。"""
from __future__ import annotations

import re
from pathlib import Path

import plotly.graph_objects as go
import pytest

from desk_ui import chips as C, chips_page as P, chips_plus as CP
from tests.test_r150_chips import TODAY, make_index, page, price, stock, text

ROOT = Path(__file__).resolve().parents[1]
GOOD = dict(roe=30.0, rev3=40.0, eps=9.0)


@pytest.mark.parametrize("q,payout", [(dict(nonop_pct=90), 40), (dict(debt_pct=71), 40), ({}, 86), ({}, 130)])
def test_any_money_warning_caps_the_grade(q, payout):
    flags = CP.money_flags(q, payout)
    assert len(flags) == 1
    assert CP.quality_grade(**GOOD)[0] == "優良" and CP.quality_grade(**GOOD, warned=True)[0] == "普通"
    assert CP.index_row_style(dict(name="甲", **GOOD, payout=130))["quality_badge"][0] == "普通"


def test_grade_and_flags_agree_on_a_stock():
    st = stock()
    x = C.facts(st, price(), TODAY)
    x["q"] = {**x["q"], "nonop_pct": 90.0}
    hc = CP.health_check(st, price(), x)
    assert hc["quality_badge"][0] != "優良" and any("業外" in f for f in hc["red_flags"])
    x["q"]["nonop_pct"] = 10.0
    x["mg20"], x["px20"] = 40.0, -10.0           # 籌碼面提醒不影響公司體質
    hc = CP.health_check(st, price(), x)
    assert hc["red_flags"] and hc["quality_badge"][0] == CP.quality_grade(x["q"]["roe"], x["rev3"], x["q"]["ttm_eps"])[0]


def test_payout_wording():
    assert "大部分盈餘都配出去" in CP.money_flags({}, 90)[0] and "比賺的多" in CP.money_flags({}, 107)[0]
    assert CP.money_flags({}, 85) == [] == CP.money_flags({}, None)


def test_tiny_base_is_named_not_quoted():
    st = stock()
    st["fin"][-2][3] = 1.0                       # 上一季營業利益只有 1
    head, rows = CP.statement_matrix(st, "季增率")
    op = next(r for r in rows if r[0].startswith("營業利益（"))
    assert op[1] == "基期過低" and all(v is None or isinstance(v, (str, tuple)) for v in op[1:])


def test_axis_labels_get_room_and_tags_are_readable():
    fig = go.Figure(go.Bar(x=["a"], y=[1]))
    P.style(fig, P.colors(False), 200)
    assert fig.layout.xaxis.automargin is True

    def lum(c):
        return sum(w * (v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4) for w, v in zip((.2126, .7152, .0722), (a / 255 for a in c)))
    for name, ink in (("up", (196, 36, 61)), ("dn", (12, 122, 89))):
        a = float(re.search(rf"\.cp-pill-{name}\{{background:rgba\([\d,]+,(\.\d+)\)", P.CSS).group(1))
        bg = [b * (1 - a) + i * a for b, i in zip((247, 247, 245), ink)]
        assert (lum(bg) + .05) / (lum(ink) + .05) >= 4.5


def test_event_numbers_never_overlap(monkeypatch):
    seen = {}
    import streamlit as st
    old = st.plotly_chart
    monkeypatch.setattr(st, "plotly_chart", lambda fig, *a, **k: (seen.__setitem__(k.get("key"), fig), old(fig, *a, **k))[1])
    at = page(monkeypatch, stock(), make_index()).run()
    at.radio(key="chips_section").set_value("K 線與事件").run()
    for tf in ("日", "週", "月"):
        at.radio(key="chips_tf").set_value(tf).run()
        assert not at.exception
        fig = seen["chips_fig_k"]
        ev = next((t for t in fig.data if t.name == "事件"), None)
        if ev is None:
            continue
        lab = list(fig.data[0].x)
        pts = [(lab.index(x), y) for x, y in zip(ev.x, ev.y)]
        need = max(1, round(len(lab) * .09))
        assert all(abs(a[0] - b[0]) >= need or a[1] != b[1] for i, a in enumerate(pts) for b in pts[i + 1:])
    at.radio(key="chips_section").set_value("清單選股").run()
    at.radio(key="chips_list").set_value("持股體檢").run()
    assert not at.exception and all(v > 0 for v in seen["chips_fig_pf_donut"].data[0]["values"])


def report(fx):
    import daily_warroom_report as W
    from tests.test_live_v1196 import _bundle
    got = W.build_warroom_report_parts(bundle=_bundle([]), twse_dash={"market98": True, "index": None, "fx": fx}, compact_mode=False)
    return next(a for a in "\n".join(got["parts"]).splitlines() if a.startswith("- 外匯"))


def test_report_shows_the_last_rate_with_its_time():
    fx = dict(source="合成來源", price=32.983, status="延遲參考", day="2026-12-26", time="05:49:09", usable=False)
    assert "美元兌台幣 32.983（延遲參考，12/26 05:49）" in report(fx)
    assert "美元兌台幣 32.983｜" in report({**fx, "usable": True, "status": "近期報價"})
    assert "美元兌台幣 ★待核對" in report(None)
    # 過期匯率只顯示，不拿來判斷
    src = (ROOT / "daily_warroom_report.py").read_text(encoding="utf8")
    assert 'if fx and fx["usable"] else {"ok": False}' in src
