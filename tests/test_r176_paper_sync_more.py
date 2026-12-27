"""R17.6 整合補測：重試失敗、狀態檔落後、停止規則不受同步等待影響。合成資料，不連外。"""
from copy import deepcopy

import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import paper_job as J, paper_page as G
from test_r170_paper import words
from test_r172_paper_ops import FOURTH, SECOND, THIRD, at, upto
from test_r176_paper_sync import PENDING, offline, snapshot  # noqa: F401


class Remote:
    """假的 GitHub：可分別指定每個檔案更新到哪一天，或讓下載失敗。"""
    def __init__(self, monkeypatch, d, bars_day=FOURTH, status_day=FOURTH):
        self.d, self.bars_day, self.status_day, self.clock, self.down, self.calls = d, bars_day, status_day, 0, False, 0
        monkeypatch.setattr(G, "_get", self.get)
        monkeypatch.setattr(G, "monotonic", lambda: self.clock)
        G._snapshot.clear()

    def get(self, name):
        if self.down:
            raise OSError("連線逾時")
        if name == "latest.json":
            self.calls += 1
            return deepcopy({k: v for k, v in self.d.items() if k != "status"})
        return upto(self.bars_day) if name == "bars.json" else dict(state="ok", ledger_day=self.status_day, closed=[])


@pytest.fixture
def remote(monkeypatch, snapshot):  # noqa: F811
    yield lambda **kw: Remote(monkeypatch, snapshot[0], **kw)
    G._snapshot.clear()


def test_failed_retry_keeps_waiting_and_recovers(remote):
    r = remote(bars_day=THIRD)
    assert G._bars_pending(*G.load())
    r.clock, r.down = 30, True
    d, days = G.load()
    assert G._bars_pending(d, days) and days[-1][0] == THIRD                # 不會變成「讀不到行情檔」
    r.clock, r.down, r.bars_day = 60, False, FOURTH
    d, days = G.load()
    assert not G._bars_pending(d, days) and G.health(d, at(FOURTH), days)["level"] == "ok"


def test_status_file_behind_expires_early_but_is_not_success(remote):
    r = remote(status_day=THIRD)
    d, days = G.load()
    assert G.health(d, at(FOURTH), days)["level"] == "unknown" and not G._bars_pending(d, days)
    r.status_day, r.clock = FOURTH, 29
    assert G.health(*[G.load()[0], at(FOURTH), days])["level"] == "unknown" and r.calls == 1
    r.clock = 30
    assert G.health(G.load()[0], at(FOURTH), days)["level"] == "ok" and r.calls == 2


def test_normal_state_makes_no_extra_requests(remote):
    r = remote()
    for sec in range(0, 600, 30):
        r.clock = sec
        d, days = G.load()
    assert r.calls == 1 and not G._bars_pending(d, days)


@pytest.mark.parametrize("status", [None, dict(state="error", ledger_day=THIRD), dict(state="waiting", ledger_day=THIRD), dict(state="ok", ledger_day=FOURTH)])
def test_only_an_old_success_counts_as_behind(snapshot, status):  # noqa: F811
    assert not G._status_behind(dict(snapshot[0], status=status))


def test_stop_rules_are_unchanged_after_sync(monkeypatch, snapshot, offline):  # noqa: F811
    ev = [dict(date=THIRD, action="stop")]
    monkeypatch.setattr(G, "load_control", lambda: ev)
    bars = upto(FOURTH)
    d = J.build(bars, {"events": ev}, at(FOURTH))
    assert G.current(d, J.history(bars)[:-1]) == dict(sync_pending=True, warning=PENDING, issues=[])
    s = G.current(d, J.history(bars))
    assert s["fills"] == J.live_book(bars, {"events": ev})[0]["fills"] and s["issues"] == []
    assert all(a["pos"] == 0 for a in s["acc"].values())


def test_unreadable_stop_record_during_wait_shows_both(monkeypatch, snapshot, offline):  # noqa: F811
    d, bars = snapshot
    monkeypatch.setattr(G, "load", lambda: (d, J.history(bars)[:-1]))
    monkeypatch.setattr(G, "load_control", lambda: (_ for _ in ()).throw(OSError()))
    page = AppTest.from_string("from desk_ui import paper_page as p\np.render(dark=False)", default_timeout=60)
    page.session_state["paper_tab"] = G.TABS[1]
    page.run()
    t = words(page)
    assert not page.exception and PENDING in t and "讀不到站長的停止紀錄" in t and "無誤" not in t


def test_far_behind_also_waits(snapshot):  # noqa: F811
    d, _ = snapshot
    assert G._bars_pending(d, J.history(upto(SECOND)))
