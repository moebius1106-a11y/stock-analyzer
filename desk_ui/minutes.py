"""A separate, labelled five-minute stock series. Never used for valuation."""
from datetime import datetime

import pandas as pd
import streamlit as st
import yfinance as yf

from stock_analysis_v117 import TAIPEI_TZ
from .reader import number


def session_bars(frame, now):
    if not isinstance(frame, pd.DataFrame) or not isinstance(frame.index, pd.DatetimeIndex):
        return []
    if frame.empty or frame.index.tz is None or not {"Open","High","Low","Close","Volume"} <= set(frame):
        return []
    now = now.astimezone(TAIPEI_TZ)
    bars = {}
    for stamp, row in frame.sort_index().iterrows():
        if pd.isna(stamp):
            continue
        t = stamp.tz_convert(TAIPEI_TZ)
        minute = t.hour * 60 + t.minute - 540
        if (not 0 <= minute < 270 or minute % 5 or t.weekday() > 4 or t.second != 0
                or t > now or (now.date() - t.date()).days > 14):
            continue
        op, high, low, close, vol = [number(row[k]) for k in ("Open","High","Low","Close","Volume")]
        if (None in (op, high, low, close, vol) or vol < 0 or low <= 0
                or not low <= min(op,close) <= max(op,close) <= high):
            continue
        bars[t] = dict(day=t.date().isoformat(), stamp=t.strftime("%H:%M"), minute=minute,
                       price=close, lots=vol/1000, op=op, high=high, low=low)
    if not bars:
        return []
    last = max(bars).date()
    return [v for k,v in bars.items() if k.date() == last]


@st.cache_data(ttl=60, max_entries=64, show_spinner=False)
def fetch(symbol):
    try:
        frame = yf.Ticker(symbol).history(period="5d", interval="5m", auto_adjust=False, timeout=5)
        return session_bars(frame, datetime.now(TAIPEI_TZ))
    except (OSError, TypeError, ValueError, KeyError, RuntimeError, yf.exceptions.YFException):
        return []


def render(symbol, dark):
    from plotly.subplots import make_subplots
    import plotly.graph_objects as go
    bars = fetch(symbol)
    if len(bars) < 2:
        st.caption("五分鐘價量暫缺，請查看下方委買賣與加權行情。")
        return
    day = bars[-1]["day"]
    current = day == datetime.now(TAIPEI_TZ).date().isoformat()
    label = "當日分時" if current else "歷史分時"
    st.caption(f"{label}　{day}　·　Yahoo 5 分 K　·　{len(bars)} 筆")
    if current:  # R11.3：Yahoo 5 分 K 盤中約延遲 15–20 分鐘，寫出落後多久，價格以證交所報價為準
        now = datetime.now(TAIPEI_TZ)
        last_min = bars[-1]["minute"] + 5 + 540
        lag = now.hour * 60 + now.minute - last_min
        if now.hour * 60 + now.minute <= 13 * 60 + 30 and lag >= 10:
            st.caption(f"⚠️ 分時圖最後一根到 {bars[-1]['stamp']}，比現在落後約 {lag} 分鐘（Yahoo 延遲）。"
                       "現價、五檔請以頁首證交所即時報價為準。")
    sub, grid, blue, up, down = (("#bad4f5","#314961","#72bdff","#ff8394","#59deb6") if dark else
                               ("#425975","#dae5f3","#205dcc","#c92c49","#017152"))
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[.75,.25], vertical_spacing=.025)
    x, y, volume, text, colors = [], [], [], [], []
    for bar in bars:
        if x and x[-1] + 5 != bar["minute"]:
            x.append(x[-1]+5)
            y.append(None)
            volume.append(None)
            text.append("")
            colors.append(sub)
        x.append(bar["minute"])
        y.append(bar["price"])
        volume.append(bar["lots"])
        colors.append(up if bar["price"]>bar["op"] else down if bar["price"]<bar["op"] else sub)
        text.append(f"{bar['stamp']} 起　收 {bar['price']:,.2f}<br>高 {bar['high']:,.2f}　低 {bar['low']:,.2f}"
                    f"<br>量 {bar['lots']:,.0f} 張")   # R11.4：整數張
    fig.add_trace(go.Scatter(x=x,y=y,text=text,hovertemplate="%{text}<extra></extra>",
                  connectgaps=False,mode="lines+markers",line=dict(color=blue,width=2),
                  marker=dict(size=4)),row=1,col=1)
    fig.add_trace(go.Bar(x=x,y=volume,text=text,marker_color=colors,width=4,
                  hovertemplate="%{text}<extra></extra>"),row=2,col=1)
    fig.update_layout(height=310, showlegend=False, dragmode=False, hovermode="closest", hoverdistance=32,
                      margin=dict(t=9,b=25,l=22,r=12),plot_bgcolor="rgba(0,0,0,0)",
                      paper_bgcolor="rgba(0,0,0,0)",font=dict(size=12,color=sub))
    fig.update_yaxes(side="right",fixedrange=True,gridcolor=grid,nticks=5,automargin=True)
    fig.update_yaxes(nticks=3,row=2,col=1)
    fig.update_xaxes(range=[-3,270],tickvals=[0,60,120,180,240],
                     ticktext=["09:00","10","11","12","13"],gridcolor=grid,fixedrange=True)
    st.plotly_chart(fig, key="rd_minutes_"+symbol, width="stretch", theme=None,
                    config={"displayModeBar":False, "scrollZoom":False})
    st.caption(f"點藍線看價格，柱高是成交張數。末筆從 {bars[-1]['stamp']} 起，"
               "資料可能延遲，最後一根可能尚未完成，不作損益計價。")

