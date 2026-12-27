"""R17.2：排程不卡死、帳本順序、停止生效日與對帳狀態。離線；只用合成行情與暫存目錄。"""
from __future__ import annotations

import copy
import datetime as dt
import json

import pytest
from streamlit.testing.v1 import AppTest

from desk_ui import paper as P, paper_job as J, paper_page as G
from test_r170_paper import book, synth, ticks, tmf, words

FULL = book(12)
LIVE = [d for d, _ in FULL["days"] if d >= J.LIVE_START]
FIRST, SECOND, THIRD, FOURTH = LIVE[:4]
OLD = [d for d, _ in synth(8, seed=9, start="2026-05-01")]        # 起算暖身日以前的歷史
WARM = FULL["days"][5][0]


def at(day, hour=18, minute=41):
    return dt.datetime.fromisoformat(f"{day}T{hour:02d}:{minute:02d}:00").replace(tzinfo=J.TAIPEI)


def upto(day):
    return dict(schema=1, days=copy.deepcopy([x for x in FULL["days"] if x[0] <= day]), tmf={k: v for k, v in FULL["tmf"].items() if k <= day}, tries={})


def source(days, empty=(), short=(), broken=()):
    def get(url):
        s = url.split("start_date=")[1][:10]
        if "TaiwanFuturesDaily" in url:
            e = url.split("end_date=")[1][:10]
            return dict(status=200, data=[tmf(d) for d in days if s <= d <= e])
        if s in broken:
            raise TimeoutError("逾時")
        x = [] if s in empty or s not in days else ticks(s)
        return dict(status=200, data=[r for r in x if not (s in short and "10:00" <= r["date"][11:16] < "10:05")])
    return get


class Desk:
    def __init__(self, path, day=FIRST, control=None, waiting=()):
        self.path, b = path, upto(day)
        b["tmf"].update({d: ["202605", 30000] for d in waiting})                 # 微台日線已列出、5 秒檔還沒補
        old = J.build(b, control or {"events": []}, at(day))
        for name, x in (("bars.json", b), ("latest.json", old), ("control.json", control or {"events": []})):
            self.put(name, x)

    def put(self, name, x):
        (self.path / name).write_text(json.dumps(x), encoding="utf-8")

    def read(self, name):
        return json.loads((self.path / name).read_text(encoding="utf-8"))

    def run(self, monkeypatch, day, get, action="run", minutes="1"):
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return at(day)
        monkeypatch.setattr(J, "datetime", Clock)
        monkeypatch.setattr(J.refresh, "__defaults__", (get, lambda _: None))
        return J.main(["--out", str(self.path), "--minutes", minutes, "--action", action])


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


# ---------------------------------------------------------------- 排程不卡死
@pytest.mark.parametrize("fault", ["empty", "short", "broken"])
def test_old_history_trouble_never_blocks_the_ledger(tmp_path, monkeypatch, fault):
    desk = Desk(tmp_path, waiting=OLD)
    days = [*OLD, SECOND, THIRD]
    get = source(days, **{fault: (OLD[3],)})
    assert desk.run(monkeypatch, SECOND, source([*OLD, SECOND], **{fault: (OLD[3],)})) == 0
    assert desk.run(monkeypatch, THIRD, get) == 0
    b, d = desk.read("bars.json"), desk.read("latest.json")
    assert d["live"]["days"] == [FIRST, SECOND, THIRD] and d["live"]["issues"] == []
    assert d["count"] < d["wanted"] and OLD[3] not in [x for x, _ in b["days"]]
    if fault != "broken":
        assert b["tries"][OLD[3]] == 2                           # 重試次數有存下來，不會每次從零
    s = desk.read("status.json")
    assert (s["state"], s["ledger_day"]) == ("ok", THIRD)


def test_history_stops_at_the_gap_and_says_how_much_is_waiting(tmp_path, monkeypatch):
    desk = Desk(tmp_path, waiting=OLD)
    desk.run(monkeypatch, SECOND, source([*OLD, SECOND], empty=(OLD[3],)))
    b, d = desk.read("bars.json"), desk.read("latest.json")
    use = [x for x, _ in J.history(b)]
    assert use[0] == OLD[4] and use[-1] == SECOND
    assert d["history"] == dict(used=len(use), start=OLD[4], waiting=4)


def test_time_limit_keeps_ledger_moving(tmp_path, monkeypatch):
    """歷史還沒補完就到時間：最新一天已先補，帳本照常前進。"""
    desk = Desk(tmp_path, waiting=OLD)
    clock = iter([0, 0, *[99999] * 50])
    monkeypatch.setattr(J.time, "monotonic", lambda: next(clock))
    assert desk.run(monkeypatch, SECOND, source([*OLD, SECOND])) == 0
    d = desk.read("latest.json")
    assert d["live"]["days"] == [FIRST, SECOND] and d["wanted"] - d["count"] == len(OLD)


def test_warm_up_hole_still_stops(tmp_path, monkeypatch):
    k = Desk(tmp_path)
    b = upto(FIRST)
    b["days"] = [x for x in b["days"] if x[0] != WARM]
    k.put("bars.json", b)
    before = (tmp_path / "latest.json").read_bytes()
    assert k.run(monkeypatch, SECOND, source([SECOND], empty=(WARM,))) == 1
    assert (tmp_path / "latest.json").read_bytes() == before
    assert k.read("status.json")["state"] == "error"


def test_bars_after_a_hole_are_not_saved(desk, monkeypatch):
    before = desk.read("latest.json")
    assert desk.run(monkeypatch, THIRD, source([SECOND, THIRD], empty=(SECOND,))) == 1
    b = desk.read("bars.json")
    assert max(d for d, _ in b["days"]) == FIRST and b["tries"][SECOND] == 1
    assert desk.read("latest.json") == before
    s = desk.read("status.json")
    assert s["state"] == "error" and SECOND in s["reason"] and s["ledger_day"] == FIRST
    assert desk.run(monkeypatch, THIRD, source([SECOND, THIRD])) == 0       # 補齊後自己恢復
    assert desk.read("latest.json")["live"]["days"] == [FIRST, SECOND, THIRD]


def test_today_not_published_yet_is_waiting_not_error(desk, monkeypatch):
    assert desk.run(monkeypatch, SECOND, source([])) == 1
    s = desk.read("status.json")
    assert (s["state"], s["ledger_day"]) == ("waiting", FIRST) and SECOND in s["reason"]


def test_temporary_closure_needs_both_sources(desk, monkeypatch):
    assert desk.run(monkeypatch, THIRD, source([THIRD])) == 0
    assert desk.read("bars.json")["closed"] == [SECOND] == desk.read("status.json")["closed"]
    assert desk.read("latest.json")["live"]["days"] == [FIRST, THIRD]


def test_single_source_missing_still_stops(desk, monkeypatch):
    real = source([SECOND, THIRD])

    def get(url):
        x = real(url)
        if "TaiwanFuturesDaily" in url:
            x["data"] = [r for r in x["data"] if r["date"][:10] != SECOND]
        return x
    assert desk.run(monkeypatch, THIRD, get) == 1
    assert desk.read("bars.json").get("closed", []) == [] and desk.read("latest.json")["live"]["days"] == [FIRST]


# ---------------------------------------------------------------- 停止紀錄
def test_broken_control_can_stop_but_not_resume(desk, monkeypatch):
    (desk.path / "control.json").write_text("{壞掉", encoding="utf-8")
    for action in ("run", "resume"):
        assert desk.run(monkeypatch, SECOND, source([SECOND]), action) == 1
        assert (desk.path / "control.json").read_text(encoding="utf-8") == "{壞掉"
        assert desk.read("status.json")["state"] == "error"
    desk.run(monkeypatch, SECOND, source([SECOND]), "stop")
    assert desk.read("control.json")["events"][-1]["action"] == "stop"


@pytest.mark.parametrize("action", ["stop", "resume"])
def test_control_is_saved_even_without_todays_bars(tmp_path, monkeypatch, action):
    k = Desk(tmp_path, control={"events": [dict(date=FIRST, action="stop")] if action == "resume" else []})
    k.run(monkeypatch, SECOND, source([]), action)
    assert k.read("control.json")["events"][-1]["action"] == action


# ---------------------------------------------------------------- 帳本換版
def same_tick_book():
    b = upto(LIVE[7])
    live = J.live_book(b, {"events": []})[0]
    return b, live


def test_takeover_ignores_only_the_order_of_records():
    b, live = same_tick_book()
    old = J.build(b, {"events": []}, at(LIVE[7]))
    rows = old["live"]["fills"]
    # R17.0 在同一根 K 棒內用另一種順序公布；時間先後相同，只有同根的排列不同。
    old["live"]["fills"] = [x for i in sorted({x["i"] for x in rows}) for x in [y for y in rows if y["i"] == i][::-1]]
    assert old["live"]["fills"] != rows
    assert J.build(b, {"events": []}, at(LIVE[7]), old)["live"]["issues"] == []
    assert len(live["fills"]) > 10


def test_takeover_still_catches_every_changed_field():
    _, live = same_tick_book()
    fills = live["fills"]
    kw = dict(published_days=live["days"], rerun_days=live["days"])
    assert P.recover(fills, fills, **kw) == []
    for key in fills[0]:
        bad = copy.deepcopy(fills)
        bad[3][key] = bad[3][key] + 1 if isinstance(bad[3][key], (int, float)) else "改過"
        assert P.recover(bad, fills, **kw), key
    assert P.recover(fills[1:], fills, **kw) and P.recover([*fills, fills[0]], fills, **kw)


# ---------------------------------------------------------------- 停止從哪一刻生效
def page_state(monkeypatch, events=(), pressed=None, extra=(), day=THIRD):
    monkeypatch.setattr(G, "load_control", lambda: list(events))
    monkeypatch.setattr(G, "load_today", lambda: list(extra))
    return G.current(dict(live_start=J.LIVE_START), upto(day)["days"], pressed)


def test_owner_stop_matches_the_schedule(monkeypatch):
    ev = [dict(date=THIRD, action="stop")]
    for day in (THIRD, FOURTH):
        job = J.live_book(upto(day), {"events": ev})[0]
        assert page_state(monkeypatch, ev, day=day)["fills"] == job["fills"]
    assert page_state(monkeypatch, ev)["fills"] == page_state(monkeypatch)["fills"]        # 當天已成交的不變
    after = page_state(monkeypatch, ev, day=FOURTH)
    assert all(a["pos"] == 0 for a in after["acc"].values())


def test_owner_stop_over_weekend_resume_and_missing_first_bar(monkeypatch):
    friday = next(d for d in LIVE if dt.date.fromisoformat(d).weekday() == 4)
    monday = LIVE[LIVE.index(friday) + 1]
    stop = [dict(date=friday, action="stop")]
    for ev in (stop, [*stop, dict(date=monday, action="resume")]):
        for day in LIVE[LIVE.index(friday):]:
            assert page_state(monkeypatch, ev, day=day)["fills"] == J.live_book(upto(day), {"events": ev})[0]["fills"]
    resumed = page_state(monkeypatch, [*stop, dict(date=monday, action="resume")], day=LIVE[-1])["fills"]
    assert not [x for x in resumed if x["t"][:10] == monday and x["side"] > 0]
    assert [x for x in resumed if x["t"][:10] > monday and x["side"] > 0]


def test_stop_day_without_a_first_quote_exits_at_the_first_tradable_bar():
    held = J.live_book(upto(THIRD), {"events": []})[1]["accounts"]
    assert sum(a["pos"] for a in held.values()) > 0                      # 停止前一天收盤確實有部位
    b = upto(FOURTH)
    b["days"][-1][1][:4] = [None] * 4
    f = P.frame(b["days"])
    r = P.simulate(f, J.LIVE_START, stopped=J.stop_days({"events": [dict(date=THIRD, action="stop")]}, LIVE[:4]))
    late = [x for x in P.fills(f, r) if x["t"][:10] == FOURTH]
    assert sum(x["q"] for x in late) == sum(a["pos"] for a in held.values())
    assert {x["t"][11:] for x in late} == {"09:05"} and all(x["side"] < 0 for x in late) and r["issues"] == []


def test_unreadable_control_is_not_hidden(monkeypatch):
    page, _ = open_page(monkeypatch, G.TABS[1])
    monkeypatch.setattr(G, "load_control", lambda: (_ for _ in ()).throw(OSError("讀不到")))
    page.run()
    assert not page.exception and any("★待核對：讀不到站長的停止紀錄" in w.value for w in page.warning)


def test_estimate_that_fails_reconciling_is_flagged(monkeypatch):
    real = G.current
    monkeypatch.setattr(G, "current", lambda *a: dict(real(*a), issues=["現金對不上"]))
    page, t = open_page(monkeypatch, G.TABS[1])
    assert any("現金對不上" in e.value for e in page.error) and DONE not in t


def test_local_stop_never_rewrites_the_past(monkeypatch):
    clean = page_state(monkeypatch)
    halted = page_state(monkeypatch, pressed=f"{THIRD}T11:00:00+08:00")
    cut = f"{THIRD} 11:00"
    before = lambda s: [x for x in s["fills"] if x["t"] < cut]
    assert before(halted) == before(clean)
    late = [x for x in halted["fills"] if x["t"] >= cut]
    assert all(x["side"] < 0 for x in late) and all(a["pos"] == 0 for a in halted["acc"].values())
    assert any(x["why"] == "緊急停止" and x["t"] == cut for x in late)
    assert halted["issues"] == []


@pytest.mark.parametrize("scenario", ["base", "cost_x2", "delay_1"])
def test_halt_at_every_kind_of_moment(scenario):
    days = synth(60)
    f, s = P.frame(days), days[30][0]
    clean = P.simulate(f, s, scenario=scenario)
    for i in (30 * P.BARS, 40 * P.BARS + 17, 45 * P.BARS + 53, 50 * P.BARS):
        r = P.simulate(f, s, scenario=scenario, halt_at=i)
        old = lambda x: [(o["id"], o["at"], o["px"]) for o in x["orders"] if o["st"] == "成交" and o["at"] < i]
        assert old(r) == old(clean) and r["issues"] == []
        assert all(o["side"] < 0 for o in r["orders"] if o["st"] == "成交" and o["at"] >= i)
        assert all(a["pos"] == 0 for a in r["accounts"].values())


def test_press_time_maps_to_the_next_bar():
    d = [SECOND, THIRD]
    n = P.BARS
    assert G.halt_index(d, None) is None
    assert G.halt_index(d, f"{SECOND}T08:30:00+08:00") == 0
    assert G.halt_index(d, f"{SECOND}T11:00:00+08:00") == 24
    assert G.halt_index(d, f"{SECOND}T11:00:01+08:00") == 25
    assert G.halt_index(d, f"{SECOND}T14:00:00+08:00") == n            # 收盤後 → 下一個交易日開盤
    assert G.halt_index(d, f"{THIRD}T14:00:00+08:00") is None
    assert G.halt_index(d, "2026-12-01T10:00:00+08:00") == 0


# ---------------------------------------------------------------- 狀態要看得到
def open_page(monkeypatch, tab, day=THIRD, now=None, status="ok", issues=(), pressed=False, events=()):
    b = upto(day)
    d = J.build(b, {"events": []}, at(day))
    d["live"]["issues"] = list(issues)
    d["status"] = None if status is None else dict(state=status, reason="" if status == "ok" else f"{FOURTH} 行情缺漏", ledger_day=day, closed=[])

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return now or at(day)
    monkeypatch.setattr(G, "datetime", Clock)
    monkeypatch.setattr(G, "load", lambda: (d, J.history(b)))
    monkeypatch.setattr(G, "load_control", lambda: list(events))
    monkeypatch.setattr(G, "load_today", lambda: [])
    page = AppTest.from_string("from desk_ui import paper_page as p\np.render(dark=False)", default_timeout=60)
    page.session_state["paper_tab"] = tab
    if pressed:
        page.session_state["paper_halt"] = True
    page.run()
    assert not page.exception
    return page, words(page)


DONE = "已用正式行情計算並對帳"


@pytest.mark.parametrize("tab", G.TABS)
def test_every_tab_shows_a_reconcile_problem(monkeypatch, tab):
    page, t = open_page(monkeypatch, tab, issues=["成交紀錄不一致"])
    assert any("對帳異常：成交紀錄不一致" in e.value for e in page.error) and DONE not in t


@pytest.mark.parametrize("tab", G.TABS)
def test_every_tab_shows_a_stopped_schedule(monkeypatch, tab):
    page, t = open_page(monkeypatch, tab, status="error")
    assert any("排程停止更新" in e.value and THIRD in e.value for e in page.error) and DONE not in t


def test_reconciled_is_claimed_only_when_proven(monkeypatch):
    live = G.TABS[1]
    assert DONE in open_page(monkeypatch, live)[1]
    page, t = open_page(monkeypatch, live, status=None)
    assert "★待核對" in t and DONE not in t
    page, t = open_page(monkeypatch, live, now=at(LIVE[6]))
    assert any("資料落後" in w.value and THIRD in w.value for w in page.warning) and DONE not in t
    page, t = open_page(monkeypatch, live, status="waiting")
    assert any("行情" in x.value and THIRD in x.value for x in page.info) and DONE not in t


def test_ready_tab_does_not_say_fine_without_proof(monkeypatch):
    ready = G.TABS[3]
    row = lambda t: t.split("<b>對帳</b>")[1][:60]
    assert "無誤" in row(open_page(monkeypatch, ready)[1])
    assert "待核對" in row(open_page(monkeypatch, ready, status=None)[1])
    t = open_page(monkeypatch, ready, status="error")[1]
    assert "異常" in row(t) and "六項績效與穩定度檢查" in t


def test_two_kinds_of_stop_read_differently(monkeypatch):
    t = open_page(monkeypatch, G.TABS[1], events=[dict(date=THIRD, action="stop")])[1]
    assert "站長已停止每日排程" in t and THIRD in t and "只影響你的畫面" not in t
    assert "緊急停止（賣）" not in t                                   # 收盤後才停，當天不補平倉
    page, t = open_page(monkeypatch, G.TABS[1], now=at(THIRD, 11, 2), pressed=True)
    assert "只影響你的畫面" in t and "11:02 按下" in t and "站長已停止" not in t
    page.toggle(key="paper_halt").set_value(False).run()
    assert "緊急停止中" not in words(page) and "paper_halt_at" not in page.session_state


def test_before_the_first_day_nothing_looks_broken():
    d = dict(live=dict(days=[], issues=[]), status=dict(state="ok", closed=[]))
    assert G.health(d, at(FIRST, 9, 0))["level"] == "ok"
    assert G.health(d, at(SECOND, 9, 0))["level"] == "late"
    assert G.health(dict(d, status=dict(state="ok", closed=[FIRST])), at(SECOND, 9, 0))["level"] == "ok"
    assert G.health(None, at(FIRST))["level"] == "unknown"


# ---------------------------------------------------------------- 流程檔
def test_failed_run_keeps_status_but_never_the_ledger():
    y = (J.Path(__file__).resolve().parents[1] / ".github/workflows/paper_sim.yml").read_text(encoding="utf-8")
    failed = y.split("失敗時保存狀態")[1]
    adds = [x for x in failed.splitlines() if "git add" in x]
    assert "outcome == 'failure'" in failed and len(adds) == 1 and "status.json" in adds[0]
    assert "latest.json" not in failed and "control.json" not in failed and "--force" not in failed
