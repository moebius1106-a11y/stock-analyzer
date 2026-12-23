"""Deterministic tests for delayed reads; no live sockets."""
from datetime import datetime, timedelta
from threading import Event
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock

import daily_warroom_report as wr
import market_live as market
import mobile_chip_hub as hub
from test_market_1198 import NOW, snap


def test_network_time_does_not_postpone_next_refresh(monkeypatch):
    state = {"mc_watchlist": [{"code": "2330"}]}
    t = [500.]
    monkeypatch.setattr(hub, "st", SimpleNamespace(session_state=state))
    monkeypatch.setattr(hub, "time", SimpleNamespace(monotonic=lambda: t[0]))

    def fetch(wl):
        t[0] += 3
        return wl

    assert hub._refresh_ticks_if_due(fetch, force=True)
    assert state["mc_last_tick_pull_ts"] == 500.
    t[0] = 507.
    assert not hub._refresh_ticks_if_due(fetch)
    t[0] = 510.
    assert hub._refresh_ticks_if_due(fetch)
    assert state["mc_last_tick_pull_ts"] == 510.


def test_stalled_fx_does_not_block_mis_and_requests_coalesce(monkeypatch):
    done = Event()
    fx = Mock(side_effect=lambda: done.wait(3))
    pool = market._PublicJobs(2)
    monkeypatch.setattr(market, "public_jobs", lambda: pool)
    monkeypatch.setattr(market, "clock", lambda: NOW)
    monkeypatch.setattr(market, "fx_tick", fx)
    monkeypatch.setattr(market, "index_tick", lambda: snap()["index"])
    state = {"market98_fx": snap()["fx"]}
    try:
        before = monotonic()
        for _ in range(2):
            res = market.snapshot(state, budget=.1)
            assert res["index"]["price"] == 36797.87
            assert res["fx"]["status"] == "斷線留存" and not res["fx"]["usable"]
        assert monotonic() - before < 1.5
        assert fx.call_count == 1
    finally:
        done.set()
        pool.pool.shutdown()


def test_slow_or_failed_batch_cannot_change_view(monkeypatch):
    done = Event()
    def delayed(symbols):
        done.wait(3)
        return {"2330.TW": {"match_price": 3500}}
    try:
        start = monotonic()
        assert market.timed_batch(delayed, ["2330.TW"], .1) == {}
        assert monotonic() - start < 1.0
    finally:
        done.set()
    assert market.timed_batch(Mock(side_effect=TimeoutError()), ["2330.TW"]) == {}


def test_delayed_older_response_never_replaces_a_newer_snapshot(monkeypatch):
    state = {"market98_index": snap()["index"]}
    monkeypatch.setattr(market, "clock", lambda: NOW)
    monkeypatch.setattr(market, "index_tick", lambda: snap(t="13:05:00")["index"])
    monkeypatch.setattr(market, "fx_tick", lambda: None)
    result = market.snapshot(state)
    assert result["index"]["time"] == "13:06:30"
    assert not result["index"]["usable"]
    assert state["market98_index"]["time"] == "13:06:30"


def test_waiting_report_never_fills_daily_or_unverified_symbols(monkeypatch):
    specs = wr.build_watchlist_specs(())
    rows = wr._waiting_rows(specs, {})
    counts = wr.watchlist_counts(rows)
    assert counts["total"] == len(rows) == 101 and not counts["daily"] and not counts["live"]
    assert all(not r.get("close") for r in rows)
    q = dict(code="2330", market="otc", is_trading=True, date_str="20261216",
             time="13:06:30", match_price=2020., yesterday_close=2000.)
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW
    monkeypatch.setattr(wr, "datetime", Fixed)
    assert not any(r["live"] for r in wr._waiting_rows(specs, {"2330.TW":q}))
    q.update(market="tse")
    matches = [r for r in wr._waiting_rows(specs, {"2330.TW":q}) if r["live"]]
    assert len(matches) == 1 and matches[0]["chg_pct"] == 1.0
    assert matches[0]["ma20"] is None
    q.update(is_trading=False)
    assert not any(r["live"] for r in wr._waiting_rows(specs, {"2330.TW":q}))


def test_cloud_reuses_process_across_deployments(tmp_path, monkeypatch):
    """Pre-import modules from a simulated old release, then switch on disk."""
    import ast
    import importlib
    import sys
    import threading
    from pathlib import Path
    names = ("market_live", "mobile_chip_hub", "daily_warroom_report")
    monkeypatch.syspath_prepend(str(tmp_path))
    mods = []
    for name in names:
        monkeypatch.delitem(sys.modules, name, raising=False)
        p = tmp_path / (name + ".py")
        p.write_text('REV = "old"\n', encoding="utf8")
        mods.append(importlib.import_module(name))
        p.write_text('REFRESH_REVISION = "11120-r125b"\nmis_sessions = object()\n', encoding="utf8")
    src = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf8")
    fn = next(n for n in ast.parse(src).body if getattr(n, "name", "") == "_align_release")
    ns = dict(sys=sys, _release_lock=threading.RLock)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "app.py", "exec"), ns)
    ns["_align_release"]()
    assert all(m.REFRESH_REVISION == "11120-r125b" for m in mods)
    first = mods[0].mis_sessions
    ns["_align_release"]()
    assert mods[0].mis_sessions is first


def _sheet_data():
    return dict(stat="OK",date=NOW.strftime("%Y%m%d"),tables=[
        dict(fields=["指數", "收盤指數", "漲跌(+/-)", "漲跌點數"],
             data=[["發行量加權股價指數","38,267.23","<p>+</p>","1,400.71"]]),
        dict(fields=["證券代號","證券名稱","成交股數","成交筆數","成交金額","開盤價","最高價","最低價",
                     "收盤價","漲跌(+/-)","漲跌價差"],
             data=[["2330","台積電","1,000","2","2040000","2050","2090","2010","2090","+","70"],
                   ["2317","鴻海","1,000","2","210000","210","215","207","210","-","2"]])])


def test_close_only_for_matching_day_and_instrument():
    now = NOW.replace(hour=15)
    raw = _sheet_data()
    assert not market.decode_sheet(raw,NOW)
    assert not market.decode_sheet(dict(raw,date="20261215"),now)
    assert not market.decode_sheet(dict(raw,stat="error"),now)
    data = market.decode_sheet(raw,now)
    day = data["day"]
    assert data["index"]["prev"] == 36866.52
    assert market.verified_close(data,"2317.TW",day,210,212)
    assert market.verified_close(data,"2330.TW",day,2090.00001,2020)
    assert not market.verified_close(data,"2330.TWO",day,2090,2020)
    assert not market.verified_close(data,"2330.TW",day,2090,2010)
    assert not market.verified_close(data,"2330.TW","2000-01-01",2090,2020)
    stock = raw["tables"][1]["data"]
    stock[1][9] = "X"
    stock.append(stock[0])
    assert not market.decode_sheet(raw,now)["stocks"]


def test_official_close_used_only_as_fallback(monkeypatch):
    now = NOW.replace(hour=16)
    data = market.decode_sheet(_sheet_data(), now)
    monkeypatch.setattr(market, "clock", lambda:now)
    monkeypatch.setattr(market, "_closing_sheet", lambda d:data)
    monkeypatch.setattr(market, "index_tick", lambda:None)
    monkeypatch.setattr(market, "fx_tick", lambda:None)
    idx = market.snapshot({})["index"]
    assert idx["source"]=="證交所收盤日報" and idx["status"]=="收盤"
    row = dict(day=data["day"], price=2090, source="日線")
    assert market.matched_benchmark(idx,[row]) is None
    row["verified_eod"] = True
    assert market.matched_benchmark(idx,[row])==idx["pct"]
    assert market.matched_benchmark(snap()["index"],[row]) is None
    monkeypatch.setattr(market, "index_tick", lambda:dict(data["index"], source="證交所 MIS"))
    assert market.snapshot({})["index"]["source"] == "證交所 MIS"


def test_official_series_requires_same_close(monkeypatch):
    now = NOW.replace(hour=16)
    data = dict(stat="OK",date=now.strftime("%Y%m%d"), fields=["時間","發行量加權股價指數"],
                data=[["09:00:00","36,005.15"],["09:00:05","36,001.25"],["13:30:00","38,267.23"]])
    monkeypatch.setattr(market, "clock", lambda:now)
    monkeypatch.setattr(market, "_get", lambda url:(data,now,now))
    read = market.closing_series.__wrapped__
    assert len(read(now.date(),38267.23)) == 2
    assert not read(now.date(),38267.24)
    data["date"] = "20200101"
    assert not read(now.date(),38267.23)


def test_preopen_repairs_only_matching_bar(monkeypatch):
    import pandas as pd
    now = NOW.replace(hour=0) + timedelta(days=1)
    monkeypatch.setattr(market, "clock", lambda:now)
    data = market.decode_sheet(_sheet_data(),now)
    frame = pd.DataFrame(dict(Open=[2010,2050], High=[2020,2090], Low=[2000,2010],
                              Close=[2020,None],Volume=[800,0]),
                         index=pd.date_range("2026-12-15",periods=2,tz=market.TAIPEI_TZ))
    fixed = market.repair_daily(frame,"2330.TW",sheet=data)
    assert fixed.Close.iloc[-1]==2090 and fixed.Volume.iloc[-1]==1000
    assert pd.isna(frame.Close.iloc[-1])
    assert market.repair_daily(frame,"2330.TWO",sheet=data) is frame
    assert market.repair_daily(fixed,"2330.TW",sheet=data) is fixed
    for col,v in (("Open",2040),("High",2091),("Low",2000),("Close",2010)):
        bad = frame.copy()
        bad.loc[bad.index[0 if col=="Close" else 1],col]=v
        assert market.repair_daily(bad,"2330.TW",sheet=data) is bad
    assert market.classify(data["index"],now)["status"]=="前次收盤"
    assert not market.classify(data["index"],now)["usable"]
    assert market.sheet_job(NOW) is None


def test_batch_transport_failure_stops_and_next_refresh_retries():
    from test_live_v1196 import ns_with,by_code
    up = [False]
    def fetch(url):
        if not up[0]:
            raise ConnectionError("remote end closed connection")
        return by_code(url)
    ns,calls=ns_with(fetch)
    batch=ns["fetch_twse_realtime_batch"]
    assert not batch([f"{1100+i}.TW" for i in range(71)])
    assert len(calls)==2 and batch.last_status["failed_batches"]==3
    up[0]=True
    assert "2330.TW" in batch(["2330.TW"])
