"""R14.1：模擬帳本逐日接續、個股頁六策略摘要。合成資料與暫存資料夾，不連網。"""
import json
from datetime import datetime, timezone

import pandas as pd
import pytest

from desk_ui import classic as C, classic_job as J, classic_page as P
from tests.test_r140_classic import walk

NOW = datetime(2026, 12, 25, 2, tzinfo=timezone.utc)
START = "2026-06-01"


@pytest.fixture(scope="module")
def frames():
    return {f"S{i}": C.prepare(walk(i, 500)) for i in range(16)}


def cut(frames, day):
    return {s: f[f.index <= day] for s, f in frames.items()}


def step(frames, key, days, events=None, start=START):
    r = state = None
    for d in days:
        ev = [e for e in events or [] if pd.Timestamp(e["date"]) <= d]
        r = C.simulate(cut(frames, d), key, start=start, events=ev, state=state)
        state = json.loads(json.dumps(r["state"], allow_nan=False))
    return r


@pytest.mark.parametrize("key", C.STRATEGIES)
@pytest.mark.parametrize("events", [[], [{"date": "2026-11-25", "action": "stop"}, {"date": "2026-12-03", "action": "resume"}]])
def test_daily_ledger_equals_one_pass(frames, key, events):
    """每天存檔再接續，結果要和一次跑完完全相同。"""
    frames = {s: f.iloc[-220:] for s, f in list(frames.items())[:12]}
    days, begin = C.calendar(frames)[-35:], C.calendar(frames)[-34]
    a, b = C.simulate(frames, key, start=begin, events=events), step(frames, key, days, events, begin)
    pd.testing.assert_series_equal(a["equity"], b["equity"], check_freq=False)
    assert len(a["trades"]) == len(b["trades"]) and a["halted"] == b["halted"]
    assert [(t["code"], t["entry"], t["exit"], t["reason"]) for t in a["trades"]] == [(t["code"], t["entry"], t["exit"], t["reason"]) for t in b["trades"]]
    assert [h["code"] for h in a["holdings"]] == [h["code"] for h in b["holdings"]]


def held(frames):
    for d in reversed(C.calendar(frames)[-60:-5]):
        r = C.simulate(cut(frames, d), "trailing", start=START)
        if r["holdings"] and r["trades"]:
            return d, r
    raise AssertionError("need a holding")


def test_past_records_survive_list_and_price_changes(frames):
    d, r = held(frames)
    code = r["holdings"][0]["code"]
    half = {s: f.assign(**{c: f[c] / 2 for c in ("Open", "High", "Low", "Close")}) for s, f in frames.items()}   # 1 拆 2 還原
    more = {**half, "NEW": C.prepare(walk(99, 500))}
    q = C.simulate(more, "trailing", start=START, state=r["state"])
    n = len(r["equity"])
    pd.testing.assert_series_equal(q["equity"].iloc[:n], r["equity"], check_freq=False)
    assert [t["pnl"] for t in q["trades"][:len(r["trades"])]] == [t["pnl"] for t in r["trades"]]
    same = C.simulate(cut(half, d), "trailing", start=START, state=r["state"])
    h0, h1 = r["holdings"][0], next(h for h in same["holdings"] if h["code"] == code)
    assert h1["shares"] == pytest.approx(h0["shares"] * 2) and h1["stop"] == pytest.approx(h0["stop"] / 2) and h1["pct"] == pytest.approx(h0["pct"])
    nxt = C.simulate(half, "trailing", start=START, state=r["state"])["equity"].iloc[n]
    assert nxt == pytest.approx(C.simulate(frames, "trailing", start=START, state=r["state"])["equity"].iloc[n], rel=2e-3)


def test_holding_without_data_is_kept_and_flagged(frames):
    d, r = held(frames)
    code = r["holdings"][0]["code"]
    rest = {s: f for s, f in frames.items() if s != code}
    q = C.simulate(rest, "trailing", start=START, state=r["state"])
    h = next(h for h in q["holdings"] if h["code"] == code)
    assert h["late"] and h["close"] == r["holdings"][0]["close"]


def test_blocked_code_can_only_exit(frames):
    r = C.simulate(frames, "macd", start=START, block=frozenset(frames))
    assert not r["trades"] and not r["plan"] and not r["holdings"]


def test_pending_events():
    a, b, c = ({"date": "2026-12-28", "action": "stop"}, {"date": "2026-12-29", "action": "resume"}, {"date": "2026-12-30", "action": "stop"})
    t = lambda *x: [(e["date"], e["action"]) for e in x]
    assert C._pending([a, b, c], t(a, b)) == t(c) and C._pending([a], t(a)) == []
    assert C._pending([c], t(a, b)) == t(c)                      # 停止紀錄毀損後重建：仍要處理
    r = C.simulate({"x": C.prepare(walk(1))}, "ema", start=START, events=[a])
    assert r["halted"]
    q = C.simulate({"x": C.prepare(walk(1))}, "ema", start=START, state=r["state"], events=[a])
    assert q["halted"]


def small():
    w = J.universe()[:12]
    return w if J.BENCH in {x[0] for x in w} else w[:11] + [x for x in J.universe() if x[0] == J.BENCH]


def test_job_keeps_ledger_and_follows_removed_stock(monkeypatch):
    monkeypatch.setattr(J, "LIVE_START", "2026-11-02")
    w = small()
    full = {x[0]: C.prepare(walk(i, 700)) for i, x in enumerate(w)}
    book = {"schema": 1, "start": J.LIVE_START, "names": {}, "accounts": {}}
    first = J.build(cut(full, "2026-12-10"), {"events": []}, datetime(2026, 12, 10, 10, tzinfo=timezone.utc), w, book)
    held_codes = {c for a in book["accounts"].values() for c in a["pos"]} - {J.BENCH}
    assert held_codes
    gone = sorted(held_codes)[0]
    book = json.loads(json.dumps(book, allow_nan=False))
    left = [x for x in w if x[0] != gone]
    assert [x[0] for x in J.held_only(book, left)] == [gone]
    second = J.build(full, {"events": []}, NOW, left, book)
    for k in C.STRATEGIES:
        c0, c1 = first["strategies"][k]["live"]["curve"], second["strategies"][k]["live"]["curve"]
        assert c1[:len(c0)] == c0 and len(c1) > len(c0)
        assert all(x["code"] != gone for x in second["strategies"][k]["live"]["plan"])
    assert gone not in second["stocks"] and set(second["stocks"]) == {x[0] for x in left}


def test_unreadable_ledger_stops_the_run(tmp_path, monkeypatch):
    f = tmp_path / "state.json"
    assert J.read_state(f)["accounts"] == {}
    monkeypatch.setattr(J, "fetch", lambda sym: pytest.fail("should stop before fetching"))
    for bad in ("{", "[]", '{"schema":1,"names":{},"accounts":{"ema":{}}}'):
        f.write_text(bad, encoding="utf-8")
        with pytest.raises(RuntimeError):
            J.main(["--out", str(tmp_path), "--control", str(tmp_path / "control.json"), "--action", "stop"])
        assert f.read_text(encoding="utf-8") == bad
    assert json.loads((tmp_path / "control.json").read_text(encoding="utf-8"))["events"][-1]["action"] == "stop"


@pytest.mark.parametrize("key", C.STRATEGIES)
def test_status_matches_signal(frames, key):
    seen = set()
    for f in list(frames.values())[:6]:
        for n in (300, 360, 420):
            r = C.status(f.iloc[:n])["rows"][key]
            seen.add(r["state"])
            if r["state"] == "entry":
                assert bool(C.signals(f.iloc[:n], key)["entry"].iloc[-1])
            assert r["level"] and "nan" not in r["level"]
    assert "flat" in seen


def test_stock_card():
    now = datetime(2026, 12, 25, 3, tzinfo=timezone.utc)
    f = walk(3, 500)
    x = P.stock_status(None, "1101.TW", f, now)
    html = P.stock_html(None, x, now)
    assert all(s["name"] in html for s in C.STRATEGIES.values()) and "2 年回測驗證：★待核對" in html and "主防守價為準" in html
    assert "nan" not in html and "None" not in html
    for code in ("00631L.TW", "7974.TWO", "76101.TWO"):          # 槓桿、興櫃、可轉債
        assert P.stock_status(None, code, f, now) is None
    assert P.stock_status(None, "1101.TW", f.iloc[:30], now) is None and P.stock_html(None, None, now) == ""
    d = {"stocks": {"1101": x}, "strategies": {k: {"verdict": {"ok": False}} for k in C.STRATEGIES}}
    assert P.stock_html(d, P.stock_status(d, "1101.TW"), now).count("六種都未通過") == 1
    d["strategies"]["macd"]["verdict"]["ok"] = True
    x["rows"]["macd"].update(n=1, win=100, avg=5.0)
    html = P.stock_html(d, x, now)
    assert "通過的有 MACD 動量，其餘未通過" in html and "這檔只有 1 筆，太少不列勝率" in html and "勝率 100%" not in html
