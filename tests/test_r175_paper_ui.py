"""R17.5 微台整合。用合成資料驗證缺漏、停止狀態和對帳，不連外。"""
from copy import deepcopy

import pytest

from desk_ui import paper_page as G, paper_job as J
from test_r170_paper import words
from test_r172_paper_ops import THIRD, FOURTH, DONE, at, open_page, upto
from test_r173_paper_ui import render


@pytest.fixture(scope="module")
def report():
    bars = upto(FOURTH)
    return J.build(bars, {"events": []}, at(FOURTH)), bars["days"]


@pytest.mark.parametrize("fault", ["missing", "duplicate", "unsorted", "extra"])
def test_no_calendar_no_guess(report, fault):
    d = deepcopy(report[0])
    del d["curve_days"]
    spans = d["walk"]
    assert [p["start"] for p in G._validation_data(d, False)["periods"]] == [x["start"] for x in spans]
    if fault == "missing":
        spans.pop(2)
    elif fault == "duplicate":
        spans[2] = spans[1]
    elif fault == "unsorted":
        spans.reverse()
    else:
        spans.append(spans[-1])
    for row in G._validation_data(d, False)["periods"]:
        assert row == {"values": [None] * 5}


@pytest.mark.parametrize("bench", [None, {}, {"pnl": True}, {"pnl": float("nan")}, {"pnl": 0}])
def test_benchmark_unavailable_is_not_zero(monkeypatch, report, bench):
    d, days = report
    page = render(monkeypatch, dict(d, bench=bench, curve_days=None), days)
    line = next(x.value for x in page.markdown if "對照組" in x.value)
    assert ("+0 元" if bench == {"pnl": 0} else G.NA) in line
    assert page.get("iframe") and not page.get("plotly_chart")
    assert "過去績效不代表未來" in words(page)


@pytest.mark.parametrize("field", ["win", "avg"])
def test_completed_trades_need_win_and_average(monkeypatch, report, field):
    d, days = deepcopy(report)
    stats = d["stress"]["delay_1"]["channel"]
    stats.update(n=1, win=0, avg=0, pf=None)
    stats.pop(field)
    assert "14/15" in words(render(monkeypatch, d, days))
    stats.update(n=0, win=None, avg=None)
    assert "14/15" not in words(render(monkeypatch, d, days))


@pytest.mark.parametrize("status", [dict(state="ok", ledger_day=THIRD), dict(state="ok"),
                                    dict(state="other", ledger_day=FOURTH)])
def test_wrong_ledger_date_or_state_is_not_success(report, status):
    result = G.health(dict(report[0], status=status), at(FOURTH))
    assert result["level"] == "unknown" and G.NA in result["text"]


@pytest.mark.parametrize("tab", [G.TABS[1], G.TABS[3]])
def test_no_control_no_invented_orders(monkeypatch, tab):
    page, _ = open_page(monkeypatch, tab, day=FOURTH, events=[dict(date=THIRD, action="stop")])

    def missing():
        raise OSError("停止紀錄無法讀取")

    monkeypatch.setattr(G, "load_control", missing)
    monkeypatch.setattr(G, "load_today", lambda: pytest.fail("不應繼續試算"))
    page.run()
    text = words(page)
    assert not page.exception and "★待核對：讀不到站長的停止紀錄" in text
    assert DONE not in text and "已對帳到" not in text and "無誤" not in text
    with pytest.raises(G._ControlUnavailable):
        G.current({}, [])


@pytest.mark.parametrize("events", [{}, [dict(date=FOURTH, action="bad")],
                                    [dict(date="錯誤", action="stop")],
                                    [dict(date=FOURTH, action="stop"), dict(date=THIRD, action="resume")]])
def test_bad_control_is_not_resume(monkeypatch, events):
    monkeypatch.setattr(G, "_get", lambda _: {"events": events})
    with pytest.raises(ValueError):
        G.load_control.__wrapped__()


def test_published_fills_verified_against_page(monkeypatch, report):
    d, days = deepcopy(report)
    monkeypatch.setattr(G, "load_control", lambda: [])
    monkeypatch.setattr(G, "load_today", lambda: [])
    assert not G.current(d, days)["issues"]
    d["live"]["fills"].pop()
    assert G.current(d, days)["issues"]
