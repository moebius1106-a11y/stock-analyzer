"""微台帳本先到、正式行情稍後才到。合成資料，不連外。"""
from copy import deepcopy

import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import paper_page as G, paper_job as J
from test_r170_paper import words
from test_r172_paper_ops import DONE, THIRD, FOURTH, at, upto

PENDING = "★待核對：行情檔尚未同步"


@pytest.fixture(scope="module")
def snapshot():
    bars = upto(FOURTH)
    d = J.build(bars, {"events": []}, at(FOURTH))
    d["status"] = dict(state="ok", ledger_day=FOURTH, closed=[])
    return d, bars


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(G, "load_control", lambda: [])
    monkeypatch.setattr(G, "load_today", lambda: [])


@pytest.mark.parametrize("empty", [False, True])
def test_lagging_official_history_cannot_be_filled_by_intraday(monkeypatch, snapshot, offline, empty):
    d, bars = snapshot
    days = [] if empty else J.history(bars)[:-1]
    monkeypatch.setattr(G, "load_today", lambda: pytest.fail("不能用暫估行情補正式交易日"))
    monkeypatch.setattr(G.P, "recover", lambda *a, **kw: pytest.fail("行情落後時不可對帳"))
    s = G.current(d, days)
    assert s["sync_pending"] and s["warning"] == PENDING and not s["issues"]
    assert "acc" not in s and "fills" not in s
    assert G.health(d, at(FOURTH), days) == dict(level="unknown", text=PENDING)


@pytest.mark.parametrize("tab", G.TABS)
def test_waiting_page_neither_passes_nor_fails(monkeypatch, snapshot, offline, tab):
    d, bars = snapshot
    days = J.history(bars)
    monkeypatch.setattr(G, "load", lambda: (d, days[:-1]))
    page = AppTest.from_string("from desk_ui import paper_page as p\np.render(dark=False)", default_timeout=60)
    page.session_state["paper_tab"] = tab
    page.run()
    t = words(page)
    assert not page.exception and not page.error
    assert t.count(PENDING) == 1 and THIRD in t and FOURTH in t
    assert all(x not in t for x in ("已對帳到", DONE, "無誤", "對帳異常", "已公布的交易日缺漏或變更"))
    if tab == G.TABS[1]:
        monkeypatch.setattr(G, "load", lambda: (d, days))

        class Clock(G.datetime):
            @classmethod
            def now(cls, tz=None):
                return at(FOURTH)

        monkeypatch.setattr(G, "datetime", Clock)
        page.run()
        assert not page.exception and PENDING not in words(page) and DONE in words(page)


@pytest.mark.parametrize("fault", ["ledger", "schedule"])
def test_explicit_errors_remain_visible(monkeypatch, snapshot, offline, fault):
    d, bars = deepcopy(snapshot)
    if fault == "ledger":
        d["live"]["issues"] = ["成交紀錄有誤"]
        expected = "對帳異常：成交紀錄有誤"
    else:
        d["status"].update(state="error", reason="排程錯誤")
        expected = "排程停止更新：排程錯誤"
    monkeypatch.setattr(G, "load", lambda: (d, J.history(bars)[:-1]))
    page = AppTest.from_string("from desk_ui import paper_page as p\np.render(dark=False)", default_timeout=60)
    page.session_state["paper_tab"] = G.TABS[1]
    page.run()
    assert not page.exception and PENDING in words(page) and expected in words(page)


def test_only_pending_snapshot_expires_early(monkeypatch, snapshot):
    d, bars = snapshot
    clock = [0]
    requests = []

    def get(name):
        requests.append(name)
        if name == "bars.json":
            return upto(THIRD) if clock[0] < 30 else deepcopy(bars)
        return deepcopy({"latest.json": d, "status.json": d["status"]}[name])

    monkeypatch.setattr(G, "_get", get)
    monkeypatch.setattr(G, "monotonic", lambda: clock[0])
    G._snapshot.clear()
    try:
        for sec, last, calls in [(0, THIRD, 1), (29, THIRD, 1), (30, FOURTH, 2), (61, FOURTH, 2)]:
            clock[0] = sec
            report, days = G.load()
            assert days[-1][0] == last and report["live"]["days"][-1] == FOURTH
            assert requests == ["latest.json", "bars.json", "status.json"] * calls
    finally:
        G._snapshot.clear()


@pytest.mark.parametrize("damage", ["middle", "malformed", "missing", "duplicate", "changed"])
def test_matched_end_dates_still_require_recovery(snapshot, offline, damage):
    d, bars = deepcopy(snapshot)
    days = J.history(bars)
    assert not G.current(d, days)["issues"]
    fills = d["live"]["fills"]
    if damage == "middle":
        days.pop(-2)
    elif damage == "malformed":
        d["live"]["days"][-1] = "2026-12-32"
    elif damage == "missing":
        fills.pop()
    elif damage == "duplicate":
        fills.append(fills[-1])
    else:
        fills[-1]["px"] += 1
    state = G.current(d, days)
    assert not state.get("sync_pending") and state["issues"]
    if damage == "middle":
        assert "已公布的交易日缺漏或變更" in state["issues"]


def test_before_first_ledger_day_no_delay(snapshot):
    d, _ = snapshot
    assert not G._bars_pending(dict(d, live={"days": []}), [])
