"""v11.12.0 reader, stock charts and pre-open alignment. All fixtures offline."""
from datetime import date, datetime, timedelta

import pandas as pd
import pytest

import market_live as market
import mobile_chip_hub as hub
from desk_ui import minutes, reader, payload
from stock_analysis_v117 import TAIPEI_TZ


def test_inline_external():
    head, _ = market.header_html({"index":None, "fx":None})
    assert 'class="rd-link"' in head and 'target="_blank"' in head
    assert "noopener noreferrer" in head and "stocks-two-omega.vercel.app" in head


def test_news_link_and_escape():
    item = dict(link="https://example.org/a?x=1&b=2", title="<img src=x>", publisher="<script>")
    html = reader.headlines([item,item,None,dict(item,link="javascript:alert(1)"),
                              dict(item,link="https://user@example.org/"),dict(item,link="https://[")])
    assert html.count("<article>")==1 and "javascript:" not in html
    assert "<img" not in html and "<script>" not in html and "&amp;b=2" in html


@pytest.mark.parametrize("raw,month,expected",[
    ("11512",True,"2026/12"),("1151216",False,"2026/12/16"),
    ("20261216",False,"2026/12/16"),("11513",True,""),("1150230",False,""),("",False,"")])
def test_dates(raw,month,expected):
    assert reader.dated(raw,month)==expected


def test_financial():
    r=reader.summarize({"資料年月":"11511","營業收入-當月營收":"200,000",
                        "營業收入-上月營收":"250000","營業收入-去年當月營收":100000},
                        {"Date":"1151216","PEratio":"NaN","PBratio":"2.5","DividendYield":"--"},{})
    assert r["series"][-1]==("本月",2) and r["mom"]==pytest.approx(-20) and r["yoy"]==100
    assert r["multiples"]==[None,2.5,None]
    assert reader.summarize({},{"PEratio":22},{})["multiples"]==[None]*3
    assert reader.summarize({"資料年月":"11511","營業收入-上月營收":"0"},{},{})["mom"] is None


def test_lookbacks():
    df=pd.DataFrame(dict(date=pd.date_range("2026-01-01", periods=21),close=range(10,31)))
    stamp,v=reader.returns(df.iloc[::-1])
    assert stamp=="2026-01-21" and v[:2]==pytest.approx([20,200]) and v[2:]==[None,None]
    assert reader.returns(None)[1]==[None]*4


@pytest.mark.parametrize("bad", [{},{"Code":"0060"},{"Date":"1151215"},{"HighestPrice":"89.0"},
                                {"TradeVolume":0},{"ClosingPrice":"inf"},{"ClosingPrice":90}])
def test_verified_daily_bar(monkeypatch,bad):
    row={"Code":"0050","Date":"1151216","OpeningPrice":"84.1","HighestPrice":86.5,
         "LowestPrice":82.05,"ClosingPrice":86.5,"TradeVolume":123000}
    monkeypatch.setattr(reader,"_dataset",lambda _:{"0050":dict(row,**bad)})
    val=reader.verified_bar("0050",date(2026,12,16),{"Open":84.099998,"High":86.5,"Low":82.050003})
    if bad:
        assert val is None
    else:
        assert val["Close"]==86.5 and val["Volume"]==123000


@pytest.mark.parametrize("today,kept",[("2026-12-16","2026-12-16"),("2026-12-17","2026-12-16")])
def test_previous_session_subtotal(monkeypatch,today,kept):
    rows=[dict(price=101,prev=99,day="2026-12-16"),dict(price=100,prev=90,day="2026-12-15")]
    monkeypatch.setattr(hub.st,"warning",lambda _:None)
    hub._align_portfolio_dates(rows,{r["day"] for r in rows},today)
    assert [r["day"] for r in rows if r["price"]]==[kept]


def test_intraday_reference_only(monkeypatch):
    t=datetime(2026,12,16,9,30,tzinfo=TAIPEI_TZ)
    remote=t+timedelta(hours=21)
    raw={"rtcode":"0000","ch":"t00.tw","ex":"tse","ohlcArray":[
        {"t":str(int(t.timestamp()*1000)), "ts":"093000", "c":"21000"}]}
    monkeypatch.setattr(market,"_get",lambda url:(raw,remote,remote))
    market.history.clear()
    try:
        assert market.history()==[]
        assert market.history(t.date())==[(t,21000)]
        assert market.history(remote.date()+timedelta(days=1))==[]
    finally:
        market.history.clear()


def test_minutes():
    t=datetime(2026,12,16,9,0,tzinfo=TAIPEI_TZ)
    idx=[t+timedelta(minutes=n) for n in (-1440,-1,0,5,6,10,15,270)]
    raw=pd.DataFrame(dict(Open=100,High=110,Low=99,Close=[105,105,101,106,105,999,103,104],
                          Volume=1500),index=idx)
    out=minutes.session_bars(raw,t+timedelta(minutes=12))
    assert [r["stamp"] for r in out]==["09:00","09:05"]
    assert out[0]["lots"]==1.5 and out[0]["day"]=="2026-12-16"
    assert minutes.session_bars(raw.tz_localize(None),t)==[]


def test_flows_keep_missing():
    frame=pd.DataFrame([dict(date="26/12/16",open=12,high=14,low=10,close=13,volume=1)])
    data=payload(frame,None,"",name="stock",symbol="2330.TW",inst_day="2026/12/16",
                 institutions=dict(foreign_lots=-10,trust_lots=float("nan"),dealer_lots=0))
    assert data["institutions"]==[-10,None,0,None] and data["dark"] is False
    assert not payload(frame,None,"",name="",symbol="",institutions={"total_lots":2})["institutions"]


def test_positive_ring():
    assert "持股上漲比例 100%" in hub._pf_ring(dict(up=3,down=0,flat=0,count=3),hub._pf_palette())


def test_local_news_time_and_order():
    item={"published_rfc":"Wed, 16 Dec 2026 18:30:00 GMT","source":"甲報","title":"公司公告 - 甲報"}
    result=reader.local_articles([None,{},item,dict(item,published_rfc="Wed, 16 Dec 2026 19:00:00 GMT")])
    assert [a["time"] for a in result]==["12/17 03:00","12/17 02:30"]
    assert result[0]["title"]=="公司公告"

