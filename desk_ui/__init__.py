"""Quote desk. All templates are local. Market payloads only cross the JSON boundary."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import math
import re

import pandas as pd
import streamlit as st
from stock_analysis_v117 import TAIPEI_TZ, compute_series, regular_trade, missed_trading_days

BASE = Path(__file__).parent
REFRESH_REVISION = "11120-r164"


def _asset(name):
    return (BASE / name).read_text(encoding="utf-8")


def _component(kind):
    return st.components.v2.component("tw_desk_" + kind,
        js=_asset(kind + ".js"), css=_asset("chart.css") if kind == "chart" else None)


def install():
    dark = "深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
    st.html("<style>" + _asset("tokens.css") + (_asset("tokens_dark.css") if dark else "") + _asset("shell.css") + _asset("reader.css") + _asset("clarity.css") + ("" if dark else _asset("day.css")) + "</style>")
    _component("hints")(key="desk_scroll_hints", height=1)


def intraday_readout(key, points, prev, samples, label, usable):
    """Synchronize by market time only. Never fill missing observations."""
    values = {t.strftime("%H:%M:%S"):number(v) for t,v in samples}
    rows = [[t.strftime("%H:%M:%S"), number(p), values.get(t.strftime("%H:%M:%S"))]
            for t,p in points if number(p) is not None]
    if rows and number(prev) and prev > 0:
        _component("intraday")(data=dict(key="live98_"+key, rows=rows, prev=number(prev),
                    dark="深空曜石" in str((st.session_state.get("user_data") or {}).get("ui_theme","")),
                    name=str(label or ""), usable=bool(usable)), key="index_cursor_"+key)


def number(v):
    try:
        f = float(v)
        return f if not isinstance(v, bool) and math.isfinite(f) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _date(value):
    if isinstance(value, str) and re.fullmatch(r"\d{2}/\d{2}/\d{2}", value):
        return datetime.strptime(value, "%y/%m/%d").date()
    return pd.Timestamp(value).date()


def synchronized_frame(history, quote, now, symbol):
    """Copy raw bars, patch only today's fully observed OHLCV, then recompute all overlays."""
    if now.tzinfo is not None:
        now = now.astimezone(TAIPEI_TZ)
    if history is None or history.empty:
        return None, "缺少日線"
    required = ["date", "open", "high", "low", "close"]
    if not set(required) <= set(history.columns):
        return None, "日線欄位不完整"
    lots = "volume_lots" in history
    volume = "volume_lots" if lots else "volume"
    if volume not in history:
        return None, "缺少成交量"
    df = history[required + [volume]].copy().reset_index(drop=True)
    try:
        dates = [_date(d) for d in df["date"]]
        if not dates or any(pd.isna(d) for d in dates) or any(a>=b for a,b in zip(dates,dates[1:])):
            return None, "日線日期重複或順序錯誤"
        if dates[-1] > now.date():
            return None, "日線日期超前"
        df["date"] = [d.strftime("%y/%m/%d") for d in dates]
        for k in required[1:] + [volume]:
            df[k] = df[k].map(number)
            if df[k].isna().any() or (df[k] < 0).any():
                return None, "日線含無效欄位"
        if ((df.low <= 0) | (df.high < df[["open","close"]].max(axis=1))
                | (df.low > df[["open","close"]].min(axis=1))).any():
            return None, "日線價格區間錯誤"
    except (ValueError, TypeError, OverflowError):
        return None, "日線格式異常"

    note = "歷史日線" if dates[-1] < now.date() else "日線快照"
    q = quote or {}
    exchange = "otc" if symbol and symbol.endswith(".TWO") else "tse"
    if (lots and symbol and regular_trade(q, now) and q.get("code")==symbol.split(".")[0]
            and q.get("market")==exchange and not q.get("_partial_bar")):
        stamp = datetime.strptime(q["time"], "%H:%M:%S").time()
        age = (now - datetime.combine(now.date(), stamp, tzinfo=now.tzinfo)).total_seconds()
        fresh = age <= 90 or q["time"] == "13:30:00"
        o,h,l,c,v = [number(q.get(k)) for k in ("open","high","low","match_price","lots")]
        if (fresh and all(n is not None and n>0 for n in (o,h,l,c,v))
                and l <= min(o,c) <= max(o,c) <= h and missed_trading_days(dates[-1].isoformat(),now.date())==0):
            # Never overwrite the previous session with a new session's quote.
            row = len(df) - int(dates[-1] == now.date())
            df.loc[row] = [now.strftime("%y/%m/%d"),o,h,l,c,v]
            note = ("收盤 " if q["time"]=="13:30:00" else "盤中暫估 ") + q["time"]
        elif not fresh:
            note += " · 成交延遲"
    for window in (5,20,60):
        df[f"ma{window}"] = df.close.rolling(window).mean()
    bars = df.rename(columns={volume:"volume"}).to_dict("records")
    series = compute_series(bars)
    for target,source in (("dif","macd"),("macd","macd_sig"),("osc","macd_hist"),
                          ("rsi","rsi"),("k","k"),("d","d"),("atr","atr"),("upper","bb_up"),
                          ("lower","bb_dn"),("vol20","vol20"),("adx","adx"),("mfi","mfi"),
                          ("cci","cci"),("obv","obv")):
        df[target] = series[source]
    spread = df.high-df.low
    df["flow"] = ((2*df.close-df.low-df.high)/spread.where(spread>0) * df[volume]).where(spread>0,0.)
    return df, note


def payload(frame, wave, note, *, name, symbol, status="", price=None, pct=None,
            defense=None, upper=None, mode="candle", feed="", tags=(), institutions=None, inst_day="", dark=False):
    rows = []
    fields = ("open","high","low","close","ma5","ma20","ma60","dif","macd","osc","rsi","k","d",
              "atr","upper","lower","vol20","adx","mfi","cci","obv","flow")
    unit = "張" if "volume_lots" in frame else "量"
    for rec in frame.tail(120).to_dict("records"):
        bar = {k:number(rec.get(k)) for k in fields}
        if any(bar[k] is None for k in ("open", "high", "low", "close")):
            continue                   # 缺價的 K 棒不畫；當成 0 會把整張圖壓扁
        bar.update(date=str(rec["date"]),volume=number(rec.get("volume_lots",rec.get("volume"))))
        rows.append(bar)
    dates = {row["date"]:i for i,row in enumerate(rows)}
    wave = wave or {}
    labeled = {str(p["date"]): str(p["wave_label"]) for p in wave.get("labeled_pivots",[])}
    pivots = []
    for p in wave.get("pivots",[]):
        d = str(p["date"])
        if d not in dates or number(p["price"]) is None:
            continue
        pivots.append(dict(i=dates[d],kind=p["kind"],value=number(p["price"]),
                           label=labeled.get(d,""),pending=bool(p.get("is_provisional",False))))
    from desk_ui import kbar as _kbar  # R11：K 棒白話解讀（型態・結構・缺口・頸線）
    try:
        kb = _kbar.analyze(rows)
    except Exception:  # 解讀失敗不影響圖表本身
        kb = None
    return dict(bars=rows, pivots=pivots, symbol=str(symbol), name=str(name), status=str(status), kbar=kb,
                unit=unit, price=number(price), pct=number(pct), note=note, feed=feed, mode=mode,
                dark=bool(dark), inst_day=str(inst_day or ""),
                institutions=[number(institutions.get(k)) for k in
                    ("foreign_lots","trust_lots","dealer_lots","total_lots")] if institutions and inst_day else [],
                defense=number(defense),upper=number(upper),tags=[str(t) for t in tags][:3],
                wave=str(wave.get("wave_type","")),threshold=number(wave.get("reversal_pct")),
                reason=str(wave.get("reason","")), fib=[{"name":str(x["label"]),"value":number(x["price"])}
                  for x in wave.get("fib_targets",[]) if number(x["price"]) is not None][:5])


def render(frame, wave, note, key, **metadata):
    if frame is None or len(frame)<2:
        return False
    data = payload(frame, wave, note, **metadata)
    if not data["bars"]:
        return False
    _component("chart")(data=data, key=key)
    return True


def technical(bars, series, dark=False, symbol=""):
    """Keep the indicator module's own series (including its full warm-up period)."""
    if not bars:
        return
    frame = pd.DataFrame(bars)
    for target, source in (("ma20","sma20"),("ma60","sma60"),("dif","macd"),("macd","macd_sig"),
            ("osc","macd_hist"),("upper","bb_up"),("lower","bb_dn"),("rsi","rsi"),("atr","atr"),
            ("k","k"),("d","d"),("adx","adx"),("mfi","mfi"),("obv","obv"),("cci","cci"),("vol20","vol20")):
        if source in series:
            frame[target] = series[source]
    # 呼叫端先用完整日線算好再裁切；只給裁切後的日線時，前 4 根會沒有 5 日線
    frame["ma5"] = series.get("ma5") or frame.close.rolling(5).mean()
    frame["volume_lots"] = frame.volume / 1000
    for k in ("obv","vol20"):
        if k in frame:
            frame[k] /= 1000
    spread = frame.high-frame.low
    frame["flow"] = ((2*frame.close-frame.low-frame.high)/spread.where(spread>0)*frame.volume_lots).where(spread>0,0.)
    with st.expander("逐日解讀 · 點選 K 棒查看十項技術指標", expanded=True):
        render(frame,None,"日線分析", f"tech_readout_{symbol}", name="技術解讀", symbol=symbol, mode="technical", dark=dark)

