"""Shared read-only market clock, valuations and intraday views."""
from __future__ import annotations

import inspect
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html import escape

import requests
import streamlit as st

from stock_analysis_v117 import TAIPEI_TZ, TW_CALENDAR_YEARS, _is_tw_trading_day

MIS = "https://mis.twse.com.tw/stock/api/"
INDEX = MIS + "getStockInfo.jsp?ex_ch=tse_t00.tw&json=1&delay=0"
TREND = MIS + "getChartOhlcStatis.jsp?ex=tse&ch=t00.tw&it=t"
YAHOO = "https://{}/v8/finance/chart/TWD=X?range=1d&interval=5m"
FX_HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")


def clock():
    return datetime.now(TAIPEI_TZ)


def is_open(now):
    return (now.year in TW_CALENDAR_YEARS and _is_tw_trading_day(now.date())
            and "09:00:00" <= now.strftime("%H:%M:%S") <= "13:30:00")


def delayed_close(quote, now):
    """A separate, display-only eligibility test for corroborated TSE closing prints."""
    try:
        if not isinstance(quote, dict) or quote.get("market") != "tse" or quote.get("is_trading") is not True:
            return False
        if now.tzinfo:
            now = now.astimezone(TAIPEI_TZ)
        stamp = now.replace(hour=13, minute=33, second=0, microsecond=0)
        return (quote.get("time") == "13:33:00" and quote.get("date_str") == now.strftime("%Y%m%d")
                and now.year in TW_CALENDAR_YEARS and _is_tw_trading_day(now.date()) and stamp <= now
                and quote.get("_close_proof") == (quote["code"], int(stamp.timestamp())*1000,
                                                   _number(quote["match_price"])))
    except (KeyError, ValueError, TypeError, OverflowError):
        return False


def _number(raw):
    if isinstance(raw, bool) or not re.fullmatch(r"\d{1,10}(?:\.\d{1,10})?", str(raw)):
        raise ValueError("invalid price")
    n = float(raw)
    if not 0 < n < 1e9 or not math.isfinite(n):
        raise ValueError("invalid price")
    return n


def source_clock(header, local):
    """Correct small local clock drift only against the HTTPS response's own clock."""
    try:
        stamp = parsedate_to_datetime(header).astimezone(TAIPEI_TZ)
        if abs((stamp - local).total_seconds()) <= 20 and stamp.date() == local.date():
            return stamp
    except (TypeError, ValueError, AttributeError, OverflowError):
        pass
    return local


def _get(url):
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    if url.startswith(MIS):
        url += "&_=" + str(int(clock().timestamp() * 1000))
        headers["Referer"] = "https://mis.twse.com.tw/stock/index.jsp"
    r = requests.get(url, headers=headers, timeout=(2.2, 3.5))
    r.raise_for_status()
    now = clock()
    return r.json(), source_clock(r.headers.get("Date"), now), now


def decode_index(payload, now):
    if payload.get("rtcode") != "0000":
        raise ValueError("MIS")
    row, = [r for r in payload["msgArray"] if r.get("ch") == "t00.tw"
            and r.get("ex") == "tse" and r.get("c") == "t00"]
    date_time = row["d"] + " " + row["t"]
    stamp = datetime.strptime(date_time, "%Y%m%d %H:%M:%S").replace(tzinfo=TAIPEI_TZ)
    # 2026-12-16 MIS published an additional t00 snapshot at 13:33.
    # Match its independent epoch too. This exception never feeds regular_trade.
    closing_update = (row["t"] == "13:33:00" and "tlong" in row
                      and stamp.year in TW_CALENDAR_YEARS and _is_tw_trading_day(stamp.date()))
    if (stamp.strftime("%Y%m%d %H:%M:%S") != date_time or not (is_open(stamp) or closing_update)
            or stamp > now or now - stamp > timedelta(days=14)):
        raise ValueError("MIS clock")
    if "tlong" in row and int(row["tlong"]) // 1000 != int(stamp.timestamp()):
        raise ValueError("MIS timestamp")
    z, y = _number(row["z"]), _number(row["y"])
    if ("l" in row and z < _number(row["l"])) or ("h" in row and z > _number(row["h"])):
        raise ValueError("MIS range")
    return dict(price=z, prev=y, change=z-y, pct=(z-y)*100/y, stamp=stamp,
                day=stamp.date().isoformat(), time=stamp.strftime("%H:%M:%S"), source="證交所 MIS")


def decode_fx(payload, now):
    meta = payload["chart"]["result"][0]["meta"]
    if (meta["symbol"] != "TWD=X" or meta["currency"] != "TWD"
            or meta["instrumentType"] != "CURRENCY"):
        raise ValueError("FX pair")
    stamp = datetime.fromtimestamp(int(meta["regularMarketTime"]), TAIPEI_TZ)
    px = _number(meta["regularMarketPrice"])
    if stamp > now or now - stamp > timedelta(days=5) or not 1 < px < 100:
        raise ValueError("FX quote")
    try:
        prev = _number(meta.get("previousClose"))
    except ValueError:
        prev = None
    return dict(price=px, prev=prev, stamp=stamp, day=stamp.date().isoformat(),
                time=stamp.strftime("%H:%M:%S"), source="Yahoo USD/TWD")


def decode_series(payload, now):
    if payload.get("rtcode") != "0000" or payload.get("ch") != "t00.tw" or payload.get("ex") != "tse":
        return []
    points = {}
    for row in payload["ohlcArray"]:
        try:
            stamp = datetime.fromtimestamp(int(row["t"])/1000, TAIPEI_TZ)
            if (stamp.strftime("%H%M%S") == row["ts"] and stamp.date() == now.date()
                    and stamp <= now and is_open(stamp)):
                points[stamp] = _number(row["c"])
        except (KeyError, ValueError, TypeError, OverflowError, OSError):
            continue
    return sorted(points.items())


def _read(url, decoder):
    try:
        raw, remote, local = _get(url)
        q = decoder(raw, remote)
        return dict(q, received=local, remote=remote)
    except (requests.RequestException, KeyError, IndexError, TypeError, AttributeError,
            ValueError, OverflowError, OSError):
        return None


@st.cache_data(ttl=8, show_spinner=False)
def index_tick():
    return _read(INDEX, decode_index)


@st.cache_data(ttl=45, show_spinner=False)
def fx_tick():
    for host in FX_HOSTS:
        result = _read(YAHOO.format(host), decode_fx)
        if result:
            return result
    return None


@st.cache_data(ttl=45, show_spinner=False)
def history():
    try:
        raw, remote, _ = _get(TREND)
        return decode_series(raw, remote)
    except (requests.RequestException, KeyError, ValueError, TypeError, AttributeError, OSError):
        return []


def classify(raw, now, fx=False, disconnected=False):
    if not raw:
        return None
    stamp = raw["stamp"]
    aligned = now + (raw["remote"]-raw["received"]) if "remote" in raw else now
    age = (aligned - stamp).total_seconds()
    if age < 0 or age > (5 if fx else 14)*86400:
        return None
    if disconnected:
        status = "斷線留存"
    elif fx:
        status = "近期報價" if age <= 900 else "延遲參考"
    elif stamp.date() != now.date():
        status = "前次收盤" if raw["time"] in ("13:30:00", "13:33:00") else "歷史"
    elif raw["time"] == "13:33:00":
        status = "盤後更新"
    elif raw["time"] == "13:30:00":
        status = "收盤"
    elif is_open(aligned) and age <= 90:
        status = "盤中"
    else:
        status = "延遲"
    return dict(raw, status=status, usable=status in ("盤中", "收盤", "盤後更新", "近期報價"))


def snapshot(session, refresh=False):
    if refresh:
        index_tick.clear()
        fx_tick.clear()
        history.clear()
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.submit(index_tick), pool.submit(fx_tick)
        quotes = (a.result(), b.result())
    now = clock()
    out = {}
    for k, raw in zip(("index", "fx"), quotes):
        key = "market98_" + k
        old = session.get(key)
        if old and raw and old["stamp"] > raw["stamp"]:
            raw = None
        if raw:
            session[key] = raw
        out[k] = classify(raw or old, now, k == "fx", not raw)
    return out


def dash_fields(snap):
    idx = snap["index"]
    return {"twii_price": idx["price"] if idx else None, "twii_pct": idx["pct"] if idx else None,
            "market98": True, "index": idx, "fx": snap["fx"]}


def trend_points(idx, points):
    if not idx:
        return []
    rows = {t: p for t, p in points if t.date() == idx["stamp"].date() and t < idx["stamp"]}
    rows[idx["stamp"]] = idx["price"]
    return sorted(rows.items())


def matched_benchmark(idx, rows):
    if (not idx or not idx.get("usable") or not rows
            or any(r.get("day") != idx["day"] or not r.get("price")
                   or not str(r.get("source", "")).startswith(("成交 ", "延後收盤 ")) for r in rows)):
        return None
    return idx["pct"]


def view_meta(q):
    return f"{q['source']} · {q['day'][5:]} {q['time']} · {q['status']}" if q else "來源未回應"


def header_html(snap, tsm="", sox=""):
    idx, fx = snap["index"], snap["fx"]
    active = idx and idx["status"] == "盤中"
    dot = "v113-pulse-dot" if active else "v113-pulse-dot v113-idle"
    label = view_meta(idx) if idx else "行情★待核對"
    head = (f'<div class="v113-topbar"><div class="v113-brand">'
            '<span class="v113-brand-title">股期決策站</span><span class="v113-ver-pill">V11.10.0</span>'
            f'</div><div class="v113-live-tag"><span class="{dot}"></span>{label}</div></div>')
    tw = "加權 ★待核對"
    if idx:
        css = "tw-up" if idx["pct"] > 0 else ("tw-down" if idx["pct"] < 0 else "tw-flat")
        tw = (f'加權 <b class="{css}">{idx["price"]:,.2f}　{idx["pct"]:+.2f}%</b>'
              f' <small>昨收 {idx["prev"]:,.2f}</small>')
    rate = (f'美元兌台幣 <b>{fx["price"]:.3f}</b> <small>{view_meta(fx)}</small>'
            if fx else "美元兌台幣 ★待核對")
    items = [f'<span class="v113-ticker-item">{part}</span>' for part in (tw, rate)]
    if tsm:
        items.append(tsm)
    if sox:
        items.append(f'<span class="v113-ticker-item">{sox}</span>')
    return head, '<div class="v113-ticker-pill">' + "".join(items) + '</div>'


def observe(state, idx, series_key, pct, label):
    """Retain observed points only, never backfill portfolio values from the index."""
    if not idx or not idx["usable"] or pct is None or not math.isfinite(pct):
        return []
    key = (idx["day"], series_key, label)
    if state.get("pulse98_key") != key:
        state["pulse98_key"], state["pulse98_samples"] = key, {}
    samples = state["pulse98_samples"]
    samples[idx["stamp"]] = pct
    if len(samples) > 1700:
        del samples[min(samples)]
    return sorted(samples.items())


def market_chart(snap, *, label=None, pct=None, series_key=None, key="market", dark=False):
    import plotly.graph_objects as go
    idx, fx = snap["index"], snap["fx"]
    if not idx:
        st.warning("證交所加權行情暫缺，暫停分時圖與相對表現。")
        return
    points = trend_points(idx, history())
    samples = observe(st.session_state, idx, series_key, pct, label) if label else []
    bg, ink, sub, line, up, down, accent = (
        ("#101F31", "#EEF6FF", "#B2C5D9", "#304155", "#FF8181", "#47D8A7", "#86BCFF")
        if dark else ("#F8FAFE", "#122540", "#485D75", "#DDE5EF", "#BC2436", "#007657", "#165EC7")
    )
    tone = lambda n: up if n > 0 else down if n < 0 else sub
    selected = ""
    if samples:
        gap = pct - idx["pct"]
        selected = (f'<div><small>{escape(label)} · 相對加權</small>'
                    f'<b style="color:{tone(pct)}">{pct:+.2f}%</b>'
                    f'<span>{gap:+.2f} 個百分點</span></div>')
    elif fx:
        selected = (f'<div><small>美元兌台幣 · {fx["status"]}</small>'
                    f'<b>{fx["price"]:.3f}</b><span>Yahoo · {fx["day"][5:]} {fx["time"]}</span></div>')
    card = f"""<style>
.m98{{border:1px solid {line};background:{bg};color:{ink};border-radius:14px;padding:14px 16px;
font-variant-numeric:tabular-nums;container-type:inline-size}}
.m98>header{{position:static;display:flex;justify-content:space-between;flex-wrap:wrap;
color:{sub};font-size:.79rem;margin-bottom:9px;background:transparent;height:auto}}
.m98 .m98values{{display:flex;justify-content:space-between;gap:10px}}
.m98 .m98values>div{{flex:1;min-width:0}}
.m98 .m98values div+div{{border-left:1px solid {line};padding-left:14px}}
.m98 :is(small,span,b){{display:block;line-height:1.5}}.m98 :is(small,span){{font-size:.79rem;color:{sub}}}
.m98 b{{font-size:clamp(1.12rem,5.8cqw,1.62rem);font-weight:720}}
@container(max-width:330px){{.m98 :is(small,span){{font-size:.72rem}}.m98 .m98values div+div{{padding-left:8px}}}}
</style><div class="m98"><header><strong>加權指數　{idx["status"]}</strong>
<span>TWSE · {idx['day']} {idx['time']}</span></header><div class="m98values">
<div><small>昨收 {idx["prev"]:,.2f}</small><b style="color:{tone(idx['pct'])}">{idx['price']:,.2f}</b>
<span style="color:{tone(idx['pct'])}">{idx['change']:+,.2f}　{idx['pct']:+.2f}%</span></div>
{selected}</div></div>"""
    st.markdown(card.replace("\n",""), unsafe_allow_html=True)
    if len(points) < 2:
        st.caption("分時序列尚未取得，僅顯示已核對的快照。")
        return
    # Numeric minutes keep the Taipei axis invariant under browser timezone changes.
    def minute(t):
        return (t.hour-9)*60 + t.minute + t.second/60
    fig = go.Figure()
    full = [(t,(p/idx["prev"]-1)*100) for t,p in points]
    # Separate actual segments and leave missing minutes blank.
    def plot(data, title, color, size, markers):
        x, y, text = [], [], []
        for t, v in data:
            if x and minute(t)-x[-1] > 3:
                x.append(None)
                y.append(None)
                text.append("")
            x.append(minute(t))
            y.append(v)
            text.append(t.strftime("%H:%M:%S"))
        fig.add_trace(go.Scatter(x=x, y=y, text=text, name=title, mode="lines+markers",
                                 line=dict(color=color, width=size), marker=dict(size=markers,color=color),
                                 hovertemplate="%{text}　%{y:+.2f}%<extra>%{fullData.name}</extra>"))
    plot(full, "加權", accent, 2.2, 2.4)
    if samples:
        plot(samples, label, "#E59812" if dark else "#AA5808", 2.5, 6)
    fig.add_hline(y=0, line_dash="dot", line_width=1.3, line_color=sub)
    fig.add_trace(go.Scatter(x=[minute(idx["stamp"])],y=[idx["pct"]],showlegend=False,
                             mode="markers",marker=dict(size=8,color=tone(idx["pct"])),
                             hovertemplate=f"{idx['time']}　{idx['price']:,.2f} (%{{y:+.2f}}%)<extra>加權</extra>"))
    fig.update_layout(height=245, margin=dict(t=12,l=47,r=20,b=12), paper_bgcolor=bg, plot_bgcolor=bg,
                      font=dict(color=sub,size=11), hovermode="x unified", dragmode=False,
                      legend=dict(orientation="h", y=-.13), hoverlabel=dict(bgcolor=bg,font_color=ink),
                      xaxis=dict(tickvals=[0,60,120,180,273 if idx["time"]=="13:33:00" else 270],
                                 ticktext=["09:00","10:00","11:00","12:00","13:33" if idx["time"]=="13:33:00" else "13:30"],
                                 fixedrange=True,range=[-2,276],gridcolor=line,zeroline=False),
                      yaxis=dict(ticksuffix="%",fixedrange=True,gridcolor=line,zeroline=False,
                                 automargin=True,nticks=6,rangemode="tozero"))
    _chart_size = ({"width": "stretch"}
                   if "width" in inspect.signature(st.plotly_chart).parameters
                   else {"use_container_width": True})
    st.plotly_chart(fig, key="live98_"+key, theme=None, config={"displayModeBar":False,"scrollZoom":False},
                    **_chart_size)
    note = f"加權分時 {len(full)} 點，虛線為昨收。"
    if label:
        note += (f"{label}從本次開啟後開始記錄，共 {len(samples)} 點。" if samples else
                 "缺少同日有效成交，暫停相對表現比較。")
    st.caption(note + "滑動或指向曲線查看時間與漲跌幅。")


def breadth_html(rows, idx, dark=False):
    """A visual watchlist, not a proxy for the whole market."""
    active = [r for r in rows if r.get("live") and not r.get("restricted")]
    if not active:
        return ""
    active.sort(key=lambda r: -r["chg_pct"])
    rise = sum(r["chg_pct"] > 0 for r in active)
    fall = sum(r["chg_pct"] < 0 for r in active)
    total = len(active)
    flat = total - rise - fall
    up, down, neutral = ("#FA858D","#54DAB2","#D0DBEA") if dark else ("#B32336","#007558","#4A5D77")
    backdrop = "#142238" if dark else "#FFFFFF"
    tiles = []
    for r in active:
        v = r["chg_pct"]
        rgb, color = ("220,50,70",up) if v>0 else (("0,156,108",down) if v<0 else ("118,138,158",neutral))
        alpha = .055 + min(.19,abs(v)*.02)
        tiles.append(f'<div style="background:rgba({rgb},{alpha});color:{color}">'
                     f'<small>{escape(str(r["code"]))} {escape(str(r.get("name","")))}</small>'
                     f'<b>{v:+.2f}%</b><span>{r["close"]:,.2f} · {escape(str(r["src"])[-8:])}</span></div>')
    faster = (f'　強於加權 {sum(r["chg_pct"] > idx["pct"] for r in active)} 檔'
              if idx and idx["usable"] else "")
    return f"""<style>
.b98{{background:{backdrop};border:1px solid #839AB34D;border-radius:12px;padding:12px;color:{neutral};
font-variant-numeric:tabular-nums;font-size:.84rem}}
.b98 .bar98{{display:flex;overflow:hidden;border-radius:4px;gap:1px;height:7px;margin:8px 0 13px}}
.b98 .tiles98{{display:grid;gap:5px;grid-template-columns:repeat(auto-fit,minmax(min(122px,100%),1fr));}}
.tiles98>div{{border-radius:7px;padding:8px;min-width:0}}
.tiles98 :is(b,span,small){{display:block;line-height:1.5;overflow-wrap:anywhere}}
.tiles98 b{{font-size:1.05rem}}.tiles98 :is(span,small){{color:{neutral};font-size:.73rem}}
</style><div class="b98" role="region" aria-label="自選股漲跌分布"><strong>成交 {total} 檔</strong>　
<span style="color:{up}">漲 {rise}</span>　平 {flat}　<span style="color:{down}">跌 {fall}</span>{faster}
<div class="bar98"><i style="flex:{rise};background:{up}"></i><i style="flex:{flat};background:#90A1B5"></i>
<i style="flex:{fall};background:{down}"></i></div><div class="tiles98">{''.join(tiles)}</div></div>"""
