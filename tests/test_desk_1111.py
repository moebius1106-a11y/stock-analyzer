"""Offline invariants for the touch chart's live daily bar."""
import json
from datetime import datetime, timezone
import pandas as pd
import pytest
from desk_ui import TAIPEI_TZ, synchronized_frame, payload

NOW = datetime(2026,12,16,10,0,30,tzinfo=TAIPEI_TZ)
Q = dict(code="2330",market="tse",date_str="20261216",time="10:00:00",is_trading=True,
         open=110,high=117,low=108,match_price=115,lots=321)


def candles(end="2026-12-15"):
    return pd.DataFrame(dict(date=pd.bdate_range(end=end,periods=150),open=100,high=107,
                             low=93,close=[99+i%6 for i in range(150)],volume_lots=100))


def test_add_without_replacing_previous_session_and_update_in_place():
    history=candles()
    df,label=synchronized_frame(history,Q,NOW.astimezone(timezone.utc),"2330.TW")
    assert len(df)==151 and df.iloc[-2].close==history.iloc[-1].close
    assert "暫估" in label and df.iloc[-1].volume_lots==321
    assert df.iloc[-1].ma60==pytest.approx(df.close.tail(60).mean())
    d2,_=synchronized_frame(df,dict(Q,match_price=109),NOW,"2330.TW")
    assert len(d2)==151 and d2.iloc[-1].close==109 and df.iloc[-1].close==115
    pd.testing.assert_frame_equal(history,candles())


@pytest.mark.parametrize("override",[dict(market="otc"),dict(code="2317"),dict(date_str="20261215"),
    dict(_partial_bar=True),dict(time="10:00:31"),dict(time="09:58:59"),dict(open=118),dict(lots=0),
    dict(is_trading=False),dict(lots=float('nan')),dict(match_price=True),dict(match_price=999)])
def test_no_contamination_on_ineligible_quote(override):
    df,note=synchronized_frame(candles(),dict(Q,**override),NOW,"2330.TW")
    assert len(df)==150 and "暫估" not in note


def test_missing_intervening_session_and_close_print():
    now=NOW.replace(hour=19)
    quote=dict(Q,time="13:30:00")
    df,note=synchronized_frame(candles("2026-12-14"),quote,now,"2330.TW")
    assert len(df)==150 and "收盤" not in note
    df,note=synchronized_frame(candles("2026-12-16"),quote,now,"2330.TW")
    assert "收盤" in note and df.iloc[-1].close==115 and len(df)==150


@pytest.mark.parametrize(("field","value"),[("low",999),("volume_lots",-5),("date",pd.Timestamp("2039-01-01")),("close",float("nan"))])
def test_invalid_input_is_hidden(field,value):
    df=candles()
    df.loc[len(df)-1,field]=value
    assert synchronized_frame(df,Q,NOW,"2330.TW")[0] is None


def test_cutoff_dates_and_missing_numeric_fields():
    frame,note=synchronized_frame(candles(),Q,NOW,"2330.TW")
    pivots=[dict(date=row.date,price=row.high,kind='H',is_provisional=True) for row in (frame.iloc[0],frame.iloc[-1])]
    data=payload(frame,{"pivots":pivots},note,name="台積電",symbol="2330.TW",price=float("inf"))
    assert len(data["bars"])==120 and data["price"] is None
    assert data["pivots"]==[dict(i=119,kind='H',value=117,label='',pending=True)]
    json.dumps(data,allow_nan=False)

