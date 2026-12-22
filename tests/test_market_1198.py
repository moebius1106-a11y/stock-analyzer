"""Offline regressions for the 13:05 ticker and 13:06 report discrepancy."""
from datetime import datetime,timedelta
from email.utils import format_datetime
import pytest

import market_live as m
import daily_warroom_report as w
from test_merge_v1197 import _bundle

NOW = datetime(2026,12,16,13,6,32,tzinfo=m.TAIPEI_TZ)


def raw(**extra):
    row = dict(ch="t00.tw",ex="tse",c="t00",d="20261216",t="13:06:30",
               z="36797.87",y="36102.06",l="34847.88",h="36895.61")
    return {"rtcode":"0000","msgArray":[dict(row,**extra)]}


def fx(**extra):
    meta = dict(symbol="TWD=X",currency="TWD",instrumentType="CURRENCY",
                regularMarketTime=int(NOW.timestamp()),regularMarketPrice=33.102,previousClose=33.103)
    return {"chart":{"result":[{"meta":dict(meta,**extra)}]}}


def snap(**extra):
    return {"index":m.classify(m.decode_index(raw(**extra),NOW),NOW),
            "fx":m.classify(m.decode_fx(fx(),NOW),NOW,True)}


def test_screenshot_conflict_model_and_index_are_separate():
    s = snap()
    headline, bar = m.header_html(s)
    assert "13:06:30" in headline and "36,797.87" in bar and "+1.93%" in bar
    assert "33.102" in bar and "Yahoo" in bar and "待核對" not in bar
    wall={k:dict(ok=True,price=100,pct=-1.93) for k in ("TSM","SOX","NQ")}
    report=w.build_warroom_report_parts(_bundle([],lead_bias_pct=-1.93,us_quotes=wall),m.dash_fields(s))
    assert report["tw_base_pct"]==pytest.approx(1.92734,abs=.001)
    for part in report["parts"]:
        assert "36,797.87（+1.93%）" in part and "昨收 36,102.06" in part and len(part)<=5000
    assert "USD/TWD 33.102" in report["parts"][0]
    assert "跨市領先動能 -1.93%" in report["parts"][0]


def test_no_probability_if_cross_market_inputs_are_missing():
    report=w.build_warroom_report_parts(_bundle([]),m.dash_fields(snap()))
    assert not report["model_ready"]
    assert "跨市資料不足，動能暫停估算" in report["parts"][0]
    assert "09:00-09:05" not in "".join(report["parts"])


@pytest.mark.parametrize("z,token,css",[("35874.62","-0.63%","tw-down"),("36102.06","+0.00%","tw-flat"),
                                        ("36795","+1.92%","tw-up")])
def test_not_forced_red(z, token, css):
    s=snap(z=z)
    text=m.header_html(s)[1]
    assert token in text and css in text
    assert token in w.build_warroom_report_parts(_bundle([]),m.dash_fields(s))["parts"][0]


@pytest.mark.parametrize("changes",[
    dict(y="-"),dict(z="-"),dict(y="0"),dict(z=True),dict(z="NaN"),dict(z="999999"),
    dict(ex="otc"),dict(c="t001"),dict(ch="o00.tw"),dict(t="9:00:00"),dict(t="13:06:33"),
    dict(t="08:59:59"),dict(t="13:30:01"),dict(d="20261213"),dict(tlong="1")])
def test_bad_index_is_not_a_flat_print(changes):
    with pytest.raises(ValueError):
        m.decode_index(raw(**changes),NOW)


def test_ambiguous_response():
    x=raw()
    x["msgArray"]*=2
    with pytest.raises(ValueError):
        m.decode_index(x,NOW)


def test_display_only_delayed_close_2301():
    from test_live_v1196 import ns_with
    from stock_analysis_v117 import regular_trade
    import mobile_chip_hub as hub
    now=NOW.replace(minute=42)
    row=dict(c="2301",ch="2301.tw",ex="tse",d="20261216",t="13:33:00",tlong="1797399180000",
             z="194.5000",y="186.0000",v="14261",h="194.5000",l="175.0000",o="183.0000",
             trade=dict(t="13:33:00",z="194.5000",v=1496))
    ns,_=ns_with(lambda u:None, now=now)
    def parsed(**changes):
        return ns["fetch_twse_realtime"]("2301.TW",payload={"msgArray":[dict(row,**changes)]})
    q=parsed()
    assert m.delayed_close(q,now) and not regular_trade(q,now)
    assert not m.delayed_close(q,now.replace(minute=32))
    assert not m.delayed_close(dict(q,match_price=195),now)
    assert "延後收盤" in ns["twse_display_status"](q,now)
    for changes in [dict(tlong="1797399000000"),dict(trade={}),dict(trade=dict(t="13:33:00",z="194",v=1)),
                    dict(ch="2302.tw"),dict(v=0),dict(z="-")]:
        assert not m.delayed_close(parsed(**changes),now)
    rows=w.apply_live_quotes([dict(code="2301",yf_sym="2301.TW",ok=False)],{"2301.TW":q},now)
    assert rows[0]["src"]=="延後收盤 13:33:00" and rows[0]["close"]==194.5
    got=hub.portfolio_quote("2301",lambda t:q,{"2301.TW":"光寶科"},now)
    assert got["source"]=="延後收盤 13:33:00" and got["price"]==194.5


def test_no_fake_live_indicator():
    s=snap()
    for offset,label in [(120,"延遲"),(86400,"歷史")]:
        old=m.classify(s["index"], NOW+timedelta(seconds=offset))
        assert old["status"]==label and not old["usable"]
        assert "v113-idle" in m.header_html(dict(s,index=old))[0]
    closed=NOW.replace(hour=13,minute=35)
    quote=m.decode_index(raw(t="13:30:00"),closed)
    assert m.classify(quote,closed)["status"]=="收盤"
    assert m.classify(quote,closed+timedelta(days=1))["status"]=="前次收盤"


def test_report_cutover_at_final_print():
    t=NOW.replace(hour=13,minute=30,second=0)
    assert w._next_tw_trading_day(t-timedelta(seconds=1))[0]=="2026/12/16"
    assert w._next_tw_trading_day(t)[0]=="2026/12/17"


def test_real_post_close_update_is_display_only():
    from stock_analysis_v117 import regular_trade
    now=NOW.replace(minute=39)
    data=raw(t="13:33:00", tlong="1797399180000", z="36866.52")
    late=m.classify(m.decode_index(data,now),now)
    assert late["usable"] and late["status"]=="盤後更新"
    assert late["pct"]==pytest.approx(2.1175,abs=.001)
    view=dict(index=late,fx=None)
    assert "v113-idle" in m.header_html(view)[0]
    assert "36,866.52" in m.header_html(view)[1]
    assert "36,866.52（+2.12%）" in w.build_warroom_report_parts(_bundle([]),m.dash_fields(view))["parts"][0]
    assert not regular_trade(dict(date_str="20261216",time="13:33:00",is_trading=True,match_price=10),now)
    with pytest.raises(ValueError):
        m.decode_index(data,now.replace(minute=32))
    with pytest.raises(ValueError):
        m.decode_index(raw(t="13:33:00"),now)
    with pytest.raises(ValueError):
        m.decode_index(raw(t="13:33:00",tlong="1797399000000"),now)


@pytest.mark.parametrize("change",[
    dict(symbol="JPY=X"),dict(currency="USD"),dict(instrumentType="ETF"),
    dict(regularMarketTime=int(NOW.timestamp())+1),dict(regularMarketPrice=0),
    dict(regularMarketPrice=False),dict(regularMarketPrice="nan"),dict(regularMarketPrice=.03)])
def test_fx_contract(change):
    with pytest.raises(ValueError):
        m.decode_fx(fx(**change),NOW)


def test_disconnected_is_labelled_and_session_local(monkeypatch):
    s=snap()
    monkeypatch.setattr(m,"clock",lambda:NOW)
    monkeypatch.setattr(m,"index_tick",lambda:None)
    monkeypatch.setattr(m,"fx_tick",lambda:None)
    old=m.snapshot({"market98_index":s["index"],"market98_fx":s["fx"]})
    assert "斷線留存" in m.header_html(old)[1]
    assert not old["index"]["usable"] and not old["fx"]["usable"]
    assert m.snapshot({})=={"index":None,"fx":None}
    report=w.build_warroom_report_parts(_bundle([],tw_pack=dict(ok=True,close=31000,pct=-.63)),m.dash_fields(old))
    assert report["tw_base"]==0 and "54 時段（" not in "".join(report["parts"])


def test_gap_clock_control():
    stamp=NOW+timedelta(seconds=6)
    assert m.source_clock(format_datetime(stamp),NOW)==stamp
    for bad in (None,"",format_datetime(NOW+timedelta(seconds=31))):
        assert m.source_clock(bad,NOW)==NOW
    rows=[dict(code="2330",yf_sym="2330.TW",ok=False)]
    q=dict(is_trading=True,match_price=2000,yesterday_close=1900,time="13:06:38",date_str="20261216")
    def valid(**kwargs):
        return w.apply_live_quotes(rows,{"2330.TW":dict(q,**kwargs)},NOW)[0]["live"]
    assert not valid() and valid(_source_now=stamp)
    assert not valid(time="13:06:39",_source_now=stamp)
    for kw in (dict(market="otc"),dict(code="2317"),dict(time="13:02:70"),dict(yesterday_close=True)):
        assert not valid(_source_now=stamp,**kw)


def test_series_filter_and_tail():
    t=NOW.replace(minute=5,second=0)
    def point(d,px):
        return {"t":str(int(d.timestamp()*1000)), "ts":d.strftime("%H%M%S"), "c":px}
    data=dict(rtcode="0000",ch="t00.tw",ex="tse",
              ohlcArray=[point(t,"36700"),point(t,"36701"),point(t-timedelta(days=1),"35000"),
                         point(t+timedelta(days=1),"38000"),point(t,"NaN"),point(t.replace(hour=8),"36000")])
    result=m.decode_series(data,NOW)
    index=snap()["index"]
    assert result==[(t,36701)]
    assert m.trend_points(index,result+[(index["stamp"],1)])==[(t,36701),(index["stamp"],36797.87)]


def test_holdings_must_be_synchronized():
    idx=snap()["index"]
    row={"day":"2026-12-16","source":"成交 13:06:00","price":2000}
    assert m.matched_benchmark(idx,[row])==idx["pct"]
    for kw in (dict(price=None),dict(day="2026-12-15"),dict(source="日線 26/12/16")):
        assert m.matched_benchmark(idx,[row,dict(row,**kw)]) is None
    assert m.matched_benchmark(dict(idx,usable=False),[row]) is None
    state={}
    assert not m.observe(state,idx,"a",None,"持股")
    assert len(m.observe(state,idx,"a",2.3,"持股"))==1
    assert len(m.observe(state,idx,"a",2.4,"持股"))==1
    next_index=dict(idx,stamp=NOW)
    assert len(m.observe(state,next_index,"a",2.5,"持股"))==2
    assert len(m.observe(state,next_index,"b",2.5,"持股"))==1


def test_distribution_excludes_reference_and_escapes():
    row=dict(code="2330",name="<a>",live=True,src="成交 13:06:00",close=2000,chg_pct=2.5)
    html=m.breadth_html([row,dict(row,restricted=True),dict(row,live=False)],snap()["index"])
    assert "成交 1 檔" in html and "強於加權 1 檔" in html
    assert "<a>" not in html and "&lt;a&gt;" in html
    assert not m.breadth_html([],None)
