"""R17.3 微台回測。離線合成行情，介面只讀既有輸出。"""
import copy
import json

import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import paper as P, paper_job as J, paper_page as G
from test_r170_paper import NOW, book, words


@pytest.fixture(scope="module")
def snapshot():
    bars = book(4)
    return J.build(bars, {"events": []}, NOW), bars["days"]


def render(monkeypatch, report, days, dark=False):
    def forbidden(*args, **kwargs):
        pytest.fail("回測頁不應抓行情或重算策略")

    monkeypatch.setattr(G, "load", lambda: (report, days))
    monkeypatch.setattr(G, "load_control", lambda: [])
    for owner, name in [(P, "simulate"), (J, "build"), (G, "_get"), (G, "load_today")]:
        monkeypatch.setattr(owner, name, forbidden)
    at = AppTest.from_string(f"from desk_ui import paper_page as p\np.render(dark={dark})", default_timeout=30)
    at.session_state["paper_tab"] = "回測"
    at.run()
    assert not at.exception
    return at


@pytest.mark.parametrize("dark", [False, True])
def test_published_numbers_reach_the_component_unchanged(snapshot, dark):
    report, _ = snapshot
    data = G._validation_data(report, dark)
    html = G._paper_html(data, validation=True)
    actual = json.loads(html.split("const D=")[1].split(";\n")[0])
    assert "setInterval" not in html and "fetch(" not in html and "http" not in html
    assert "prefers-reduced-motion" in html and "左右滑動查看更多" in html
    assert actual["dark"] is dark
    assert len(actual["rows"]) == len(actual["periods"]) == 5
    for k, key in enumerate(P.STRATEGIES):
        row = actual["rows"][k]
        assert row["name"] == P.STRATEGIES[key]["name"]
        assert row["cases"] == [report["strategies"][key]["stats"],
                                report["stress"]["cost_x2"][key], report["stress"]["delay_1"][key]]
        for p, w in zip(actual["periods"], report["walk"]):
            assert (p["start"], p["end"], p["days"]) == (w["start"], w["end"], w["days"])
            assert p["values"][k] == w["ret"][key]
    assert any(x < 0 for p in actual["periods"] for x in p["values"])


@pytest.mark.parametrize("dark", [False, True])
def test_tab_preserves_old_sections_without_simulation(monkeypatch, snapshot, dark):
    page = render(monkeypatch, *snapshot, dark)
    assert len(page.get("iframe")) == 1
    t = words(page)
    assert "過去績效不代表未來" in t and "五段" in t and "三段" in t
    assert "對照組" in t and "5 分 K" in t and "不會送出任何委託" in t
    assert all(info["name"] in t for info in P.STRATEGIES.values())


def test_unpublished_fields_leave_original_available(monkeypatch, snapshot):
    d, days = snapshot
    old = {k: v for k, v in d.items() if k not in ("stress", "walk")}
    page = render(monkeypatch, old, days)
    assert not page.get("iframe")
    assert any("★待核對" in w.value and "5/15" in w.value and "0/25" in w.value for w in page.warning)
    assert "原始績效" in words(page) and "前 60%" in words(page)


def test_short_history(monkeypatch, snapshot):
    d, days = snapshot
    page = render(monkeypatch, dict(d, strategies={}, count=10), days[:10])
    assert "尚不足" in words(page) and "★待核對" in words(page) and not page.get("iframe")


def test_gap_does_not_shift_periods_or_fill_missing_values(monkeypatch, snapshot):
    d, days = copy.deepcopy(snapshot)
    d["walk"].pop(2)
    d["walk"][1]["ret"]["channel"] = 0
    del d["stress"]["cost_x2"]["pullback"]
    d["stress"]["delay_1"]["channel"].update(n=0, pnl=0, ret=0, mdd=0)
    data = G._validation_data(d, False)
    assert data["periods"][2]["values"] == [None] * 5
    assert data["periods"][3]["start"] == d["walk"][2]["start"]
    assert data["periods"][1]["values"][-1] == 0
    assert data["rows"][3]["cases"][1]["ret"] is None
    assert data["rows"][4]["cases"][2]["n"] == data["rows"][4]["cases"][2]["ret"] == 0
    page = render(monkeypatch, d, days)
    assert "14/15" in words(page) and "20/25" in words(page) and page.get("iframe")


@pytest.mark.parametrize("bad", [False, 10**400, "1", None, float("nan"), float("inf"), {}, []])
def test_invalid_numbers_and_dates_never_enter_script(snapshot, bad):
    d, _ = copy.deepcopy(snapshot)
    d["walk"][0]["ret"]["channel"] = bad
    d["walk"][1]["end"] = "</script><script>alert(1)</script>"
    d["stress"]["cost_x2"]["channel"].update(n=bad, ret=bad, pnl=bad, mdd=bad)
    data = G._validation_data(d, False)
    assert data["periods"][0]["values"][-1] is None
    assert data["periods"][1]["values"] == [None] * 5
    assert all(data["rows"][-1]["cases"][1][k] is None for k in ("n", "ret", "pnl", "mdd"))
    assert "alert(1)" not in G._paper_html(data, validation=True)


@pytest.mark.parametrize("fault", ["duplicate", "length", "end"])
def test_bad_time_range_is_not_credited_to_a_strategy(snapshot, fault):
    d, _ = copy.deepcopy(snapshot)
    if fault == "duplicate":
        d["walk"].append(d["walk"][2])
    elif fault == "length":
        d["walk"][2]["days"] -= 1
    else:
        d["walk"][2]["end"] = d["walk"][3]["end"]
    periods = G._validation_data(d, True)["periods"]
    assert periods[2]["values"] == [None] * 5
    assert periods[3]["values"][0] == d["walk"][3]["ret"]["ma10_100"]


def test_partial_original_keeps_other_data(monkeypatch, snapshot):
    d, days = copy.deepcopy(snapshot)
    del d["strategies"]["channel"]["stats"]["pnl"]
    del d["strategies"]["orb60"]
    page = render(monkeypatch, d, days)
    assert page.get("iframe") and "13/15" in words(page) and "缺少完整的資產曲線" in words(page)
    assert "開盤突破 60 分" in words(page) and "通道分批" in words(page)
