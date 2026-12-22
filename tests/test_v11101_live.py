"""v11.10.1 — regressions for real screen paths and timestamped observations."""
import ast
from pathlib import Path
from datetime import date, datetime, timedelta
from base64 import b64decode
from xml.etree import ElementTree
import re

import pandas as pd
import pytest
import market_live as ml
import market_screener_v1110 as sc
import daily_warroom_report as wr
import live_visuals as v

NOW = datetime(2026, 12, 16, 10, 5, tzinfo=ml.TAIPEI_TZ)


def tick(t=NOW, z=101.0):
    return dict(day=t.date().isoformat(), stamp=t, price=z, time=t.strftime("%H:%M:%S"),
                pct=z-100, prev=100, change=z-100, usable=True, status="盤中")


def test_session_requires_distinct_times_and_same_identity():
    state = {}
    for i in range(100):
        pts = v.collect(state, "index", tick(NOW+timedelta(seconds=i)), i)
    assert len(pts) == 90
    assert not v.collect(state, "index", tick(), 30)
    assert len(v.collect(state, "index", tick(pts[-1][0]), 92)) == 90
    assert len(v.collect(state, "index", tick(pts[-1][0]+timedelta(minutes=5)), 92)) == 1
    assert len(v.collect(state, "index", tick(NOW+timedelta(days=1)), 99)) == 1
    assert len(v.collect(state, "relative", tick(), 10, "A")) == 1
    assert len(v.collect(state, "relative", tick(NOW+timedelta(seconds=10)), 30, "B")) == 1


@pytest.mark.parametrize("bad",[False,True,None,float("inf"),float("nan")])
def test_bad_does_not_create_sample(bad):
    state = {}
    assert v.collect(state,"index",tick(),bad) == [] and not state


def test_chart_change_direction_escape_and_disconnect():
    state = {}
    i = tick()
    j = tick(NOW+timedelta(seconds=10),102)
    assert "lv-move" not in v.quote_board(state, i, None, [(NOW,101)]).split("</style>")[-1]
    html = v.quote_board(state,j,None,[(NOW,101),(j["stamp"],102)],"<img>",1,"a")
    assert "▲ 1.00 點" in html and "&lt;img&gt;" in html
    assert 'aria-label="行情動態比較"' in html and "prefers-reduced-motion" in html
    svg = b64decode(re.search(r'base64,([^"]+)',html)[1])
    assert ElementTree.fromstring(svg).tag.endswith("svg")
    stale = dict(j,status="斷線留存",usable=False)
    stopped = v.quote_board(state,stale,None,[],"持股",3,"a",90000)
    assert "暫停更新" in stopped and "90,000" not in stopped and "暫停比較" in stopped


def test_independent_fx_and_no_fake_change_on_refresh():
    state = {}
    f = dict(tick(),price=33.001,status="近期報價")
    v.quote_board(state,tick(),f,[])
    html = v.quote_board(state,tick(NOW+timedelta(seconds=10),102),f,[])
    assert "觀測 1 筆" in html and html.count("較 10:05:00") == 1
    later = dict(tick(NOW+timedelta(seconds=40)),price=32.998,status="近期報價")
    assert "▼ 0.003 元" in v.quote_board(state,tick(NOW+timedelta(seconds=40)),later,[])


def history():
    days = [NOW.date()-timedelta(days=n) for n in range(110,-1,-1)]
    dates = [d for d in days if sc._is_tw_trading_day(d)][-61:]
    return dates, [100.] * (len(dates)-1)+[90.]


def test_quarter_uses_one_current_tick_not_two():
    ds,cs = history()
    def basis(ds,cs):
        return sc.quarter_basis([d.strftime("%y/%m/%d") for d in ds],cs)
    for base in (basis(ds,cs),basis(ds[:-1],cs[:-1]),basis(ds+ds[-1:],cs+cs[-1:])):
        assert sc.quarter_average(base,NOW.date(),160.) == 101.
    assert sc.quarter_average(basis(ds[:40],cs[:40]),NOW.date(),160.) is None
    assert sc.quarter_average(basis(ds[:-2],cs[:-2]),NOW.date(),160.) is None
    assert sc.quarter_average(basis(ds,cs),NOW.date()) == pytest.approx(5990/60)


def test_watchlist_actual_daily_path(monkeypatch):
    ds,cs = history()
    df = pd.DataFrame(dict(Close=cs, Volume=10000, High=cs, Low=cs), index=pd.to_datetime(ds))
    monkeypatch.setattr(wr.yf,"download",lambda **kwargs:df)
    rows = wr._fetch_67_watchlist_metrics(0, [("2330","2330.TW","測試","A","TW")])
    daily = wr.apply_live_quotes(rows,{},now=NOW)
    assert sc.summarize_ma60_breadth(daily)["below"] == 1
    q = dict(is_trading=True,date_str="20261216",time="10:05:00",match_price=106,
             yesterday_close=100,code="2330",market="tse")
    live = wr.apply_live_quotes(rows,{"2330.TW":q},now=NOW)
    assert live[0]["live"] and live[0]["ma60"] == pytest.approx(100.1)
    assert sc.summarize_ma60_breadth(live)["above"] == 1


def test_screener_jump_enters_real_form():
    tree = ast.parse((Path(__file__).parents[1]/"app.py").read_text(encoding="utf8"))
    func = next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=="_jump_to_tw_diag")
    class Fake:
        session_state = dict(tw_ticker_field="2330.TW", analysis_cache_tw="old")
        def rerun(self):pass
    env = dict(st=Fake())
    exec(compile(ast.Module([func],type_ignores=[]),"<jump>","exec"),env)
    env["_jump_to_tw_diag"]("2317")
    state = env["st"].session_state
    assert state["tw_ticker_field"] == state["selected_tw_ticker"] == "2317.TW"
    assert state["auto_run_tw"] and state["analysis_cache_tw"] is None and state["main_mode"]=="tw_stock"


def test_streak_distinct_gap_and_unknown_do_not_inflate_totals():
    row = {"2330":dict(foreign_lots=.001,total_lots=None)}
    days = [(f"2026-12-{x}",row) for x in [16,15,14,11,10]]
    full = sc.compute_foreign_buy_streak(days+[days[0]])["2330"]
    assert full["foreign_5d_lots"]==.005 and full["foreign_buy_streak"]==5
    assert full["inst_total_lots_latest"] is None
    for partial in ([days[0],days[0]]+days[2:], [days[0],(days[1][0],{})]+days[2:]):
        stats = sc.compute_foreign_buy_streak(partial)
        assert stats["2330"]["foreign_buy_streak"] == 1 and stats["2330"]["foreign_5d_lots"] is None
        assert not sc.screen_twse_market({"2330":dict(yield_pct=5,pe=10)},stats,min_foreign_5d_lots=0)
    bare = sc.screen_twse_market({"2330":dict(yield_pct=5,pe=10)})[0]
    assert bare["foreign_buy_streak"] is None and bare["foreign_lots_latest"] is None


def test_real_t86_shape_small_trade_and_restricted_badge():
    raw=dict(fields=["證券代號","外陸資買賣超股數(不含外資自營商)"],data=[["2330","1"]])
    rec=sc.parse_twse_t86_payload(raw)[1]["2330"]
    assert rec["foreign_lots"]==.001 and rec["total_lots"] is None
    rows=[dict(code="2314.TW",price=101,ma60=100)]
    assert not sc.filter_rows_by_ma60(rows,"站上季線")
    assert not sc.filter_rows_by_ma60(rows,"全部")
    assert sc.summarize_ma60_breadth(rows)["total"] == 0


def test_etf_merge_only_when_dates_agree():
    raw=dict(fields=["除權除息日期","股票代號","名稱","現金股利"],
             data=[["115年12月16日","0056","測試",".5"]])
    records=sc.parse_twse_exright_payload(raw)
    a=dict(code="0056",ex_date="2026-12-16",pay_date="2026-12-20",cash_div=None,source="ETF")
    b=dict(records[0],cash_div=9,ex_date="2026-12-30")
    out=sc.build_etf_dividend_rows(["0056"],[a,b]+records,today=date(2026,12,16))[0]
    assert out["cash_div"]==.5 and out["pay_date"]=="2026-12-20"

