"""R19.0：即時 › 個股1分K。查詢任一上市櫃個股的 1 分 K，只呈現行情與已發生的事，不給買賣點。

資料分兩段，圖上分開標示：
- Yahoo 1 分 K：最近約 5 個交易日，盤中約延遲 20 分鐘。
- 證交所即時報價：Yahoo 還沒到的最近幾分鐘，由畫面開著時收到的報價彙整；收不到的分鐘留白，不補數字。
開盤與收盤集合競價的量，來源沒有放進 1 分 K，標為未提供。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from threading import Lock

import pandas as pd
import streamlit as st

from . import policy
from .classic_page import NA
from .paper_page import TAIPEI

REFRESH_REVISION = "11120-r190"

LAST = 270                                   # 13:30，從 09:00 起算的分鐘
GAP = 90                                     # 兩筆報價隔超過這個秒數，中間的量不算進任何一分鐘
VIEWS = {"近60分": None, "早盤": (0, 90), "午間": (180, 240), "全天": (0, LAST)}
TEST_NOTE = ("用最近 19 個交易日的 1 分 K 測過 180 種當沖做法，沒有一種在前後兩段都能扣成本後賺錢；"
             "每次來回成本約 0.44%（未打折）。這一頁只幫你看清楚已發生的走勢，進出場仍以個股頁的主結論與主防守價為準。")


def clock(m: int) -> str:
    return f"{9 + m // 60:02d}:{m % 60:02d}"


def signed(v: float) -> str:
    v = round(v, 2)
    return f"{v:+.2f}%" if v else "0.00%"


def _ok(o, h, l, c) -> bool:
    return all(0 < x < float("inf") for x in (o, h, l, c)) and l <= min(o, c) and h >= max(o, c)


# ---------------------------------------------------------------- 資料
def yahoo_days(frame, now: datetime) -> dict:
    """Yahoo 1 分 K → {日期: {分鐘: 根}}。還沒走完的那一分鐘、高低不合理或盤外的根都不用。"""
    if frame is None or getattr(frame, "empty", True) or getattr(frame.index, "tz", None) is None:
        return {}
    out: dict = {}
    for ts, r in frame.iterrows():
        t = ts.tz_convert(TAIPEI)
        m = t.hour * 60 + t.minute - 540
        if not 0 <= m <= LAST or t.second or t + timedelta(minutes=1) > now:
            continue
        try:
            o, h, l, c, v = (float(r[k]) for k in ("Open", "High", "Low", "Close", "Volume"))
        except (KeyError, TypeError, ValueError):
            continue
        if _ok(o, h, l, c):
            out.setdefault(t.date().isoformat(), {})[m] = dict(
                o=round(o, 4), h=round(h, 4), l=round(l, 4), c=round(c, 4), lots=v / 1000 if v > 0 else None, live=False)
    return out


class Recorder:
    """把陸續收到的證交所報價彙整成 1 分 K。同一台伺服器共用，只留當天，不寫檔。"""

    def __init__(self, limit: int = 120):
        self.limit, self.data, self.lock = limit, {}, Lock()

    def add(self, symbol: str, q: dict | None, now: datetime) -> dict:
        from stock_analysis_v117 import regular_trade
        with self.lock:
            s = self.data.get(symbol)
            today = now.date().isoformat()
            if s and s["day"] != today:
                s = None
                self.data.pop(symbol, None)
            if not regular_trade(q, now):
                return dict(s["bars"]) if s else {}
            sec = sum(int(x) * k for x, k in zip(q["time"].split(":"), (3600, 60, 1)))
            px, lots = float(q["match_price"]), float(q.get("lots") or 0)
            hi, lo = float(q.get("high") or px), float(q.get("low") or px)
            if s is None:
                if len(self.data) >= self.limit:
                    self.data.pop(next(iter(self.data)))
                s = self.data[symbol] = dict(day=today, sec=None, lots=0.0, hi=hi, lo=lo, bars={})
            elif sec < s["sec"] or (sec == s["sec"] and lots <= s["lots"]):
                return dict(s["bars"])                       # 同一筆或較舊的報價
            near = s["sec"] is not None and sec - s["sec"] <= GAP
            m = min(LAST, sec // 60 - 540)
            b = s["bars"].setdefault(m, dict(o=px, h=px, l=px, c=px, lots=None, live=True))
            tops = [px] + ([hi] if near and hi > s["hi"] else [])      # 報價之間創了當日新高／新低，也算進來
            lows = [px] + ([lo] if near and lo < s["lo"] else [])
            b.update(h=max(b["h"], *tops), l=min(b["l"], *lows), c=px)
            if near and lots > s["lots"]:
                b["lots"] = (b["lots"] or 0) + lots - s["lots"]
            s.update(sec=sec, lots=max(lots, s["lots"]), hi=max(hi, s["hi"]), lo=min(lo, s["lo"]))
            return dict(s["bars"])


@st.cache_resource(show_spinner=False)
def recorder() -> Recorder:
    return Recorder()


def merge(yahoo: dict, live: dict) -> dict:
    """同一分鐘以 Yahoo 為準；報價彙整只補 Yahoo 還沒到的分鐘，不回頭填中間的空白。"""
    end = max(yahoo, default=-1)
    return dict(sorted({**yahoo, **{m: b for m, b in live.items() if m > end}}.items()))


def group(bars: dict, n: int) -> dict:
    """n 分鐘合併，從 09:00 對齊；13:30 收盤那筆自成一根。"""
    if n <= 1:
        return bars
    out: dict = {}
    for m, b in bars.items():
        k = m if m == LAST else m // n * n
        a = out.get(k)
        if a is None:
            out[k] = dict(b)
        else:
            a.update(h=max(a["h"], b["h"]), l=min(a["l"], b["l"]), c=b["c"], live=a["live"] or b["live"],
                     lots=None if a["lots"] is None and b["lots"] is None else (a["lots"] or 0) + (b["lots"] or 0))
    return out


def vwap(bars: dict) -> dict:
    """成交均價線：只用有量的分鐘累計，不含集合競價。"""
    pv = v = 0.0
    out = {}
    for m, b in bars.items():
        if b["lots"]:
            pv += (b["h"] + b["l"] + b["c"]) / 3 * b["lots"]
            v += b["lots"]
        out[m] = pv / v if v else None
    return out


# ---------------------------------------------------------------- 摘要（只寫已發生的事）
def span(bars: dict, a: int, z: int) -> dict | None:
    """一段時間的漲跌與量；a 含、z 不含。"""
    x = [b for m, b in bars.items() if a <= m < z]
    if len(x) < 2:
        return None
    lots = [b["lots"] for b in x if b["lots"] is not None]
    return dict(pct=(x[-1]["c"] / x[0]["o"] - 1) * 100, hi=max(b["h"] for b in x), lo=min(b["l"] for b in x),
                lots=sum(lots) if lots else None, n=len(x))


def facts(bars: dict) -> dict:
    """目前位置與當天發生過的事。"""
    if not bars:
        return {}
    avg, last = vwap(bars), max(bars)
    first = span(bars, 0, 5)
    recent = [b for m, b in bars.items() if last - 5 < m <= last and m < LAST]
    lots = [b["lots"] for m, b in bars.items() if b["lots"] is not None]
    got = [b["lots"] for b in recent if b["lots"] is not None]
    hi, lo = max(bars, key=lambda m: bars[m]["h"]), min(bars, key=lambda m: bars[m]["l"])
    out = dict(last=last, price=bars[last]["c"], avg=avg[last], hi=(bars[hi]["h"], hi), lo=(bars[lo]["l"], lo), first=first,
               move5=(recent[-1]["c"] / recent[0]["o"] - 1) * 100 if len(recent) > 1 else None,
               vol=sum(got) / len(got) / (sum(lots) / len(lots)) if got and len(lots) >= 20 and sum(lots) else None, events=[])
    ev = out["events"]
    if first and last >= 5:
        up = next((m for m, b in bars.items() if m >= 5 and b["c"] > first["hi"]), None)
        dn = next((m for m, b in bars.items() if m >= 5 and b["c"] < first["lo"]), None)
        ev += [(up, f"第一次收在前 5 分鐘高點 {first['hi']:,g} 之上")] if up is not None else []
        ev += [(dn, f"第一次收在前 5 分鐘低點 {first['lo']:,g} 之下")] if dn is not None else []
    side, cross = None, []
    for m, b in bars.items():
        if avg[m] is None or m < 5 or b["c"] == avg[m]:
            continue
        now = b["c"] > avg[m]
        if side is not None and now != side:
            cross.append((m, "由下往上越過均價線" if now else "由上往下跌破均價線"))
        side = now
    if cross:
        ev.append((cross[-1][0], f"最近一次{cross[-1][1]}（當天共 {len(cross)} 次）"))
    if lots:
        top = max((m for m in bars if bars[m]["lots"] is not None), key=lambda m: bars[m]["lots"])
        ev.append((top, f"單分鐘最大量 {bars[top]['lots']:,.0f} 張"))
    ev += [(hi, f"當天高點 {bars[hi]['h']:,g}"), (lo, f"當天低點 {bars[lo]['l']:,g}")]
    ev.sort(key=lambda x: x[0])
    return out


def quality(bars: dict, q: dict | None, day: str, now: datetime) -> list[str]:
    """資料完整度，逐項寫出來。"""
    if not bars:
        return []
    last = max(bars)
    past = day < now.date().isoformat() or now.hour * 60 + now.minute >= 13 * 60 + 31
    upto = LAST if past else min(LAST, now.hour * 60 + now.minute - 540)
    traded = sum(m < 265 for m in bars)
    out = [f"{min(265, max(1, upto))} 個盤中分鐘裡，{traded} 個有 K 棒；其餘是沒有成交，或來源沒有提供。"]
    live = [m for m, b in bars.items() if b["live"]]
    if live:
        out.append(f"{clock(min(live))} 起 {len(live)} 根由證交所即時報價彙整，中間沒收到報價的分鐘留白；Yahoo 補到後會自動換成完整的根。")
    if not past and upto - last > 2:
        out.append(f"最後一根在 {clock(last)}，比現在慢約 {upto - last} 分鐘。")
    if q and str(q.get("date_str")) == day.replace("-", "") and not q.get("_partial_bar"):
        hi, lo = float(q.get("high") or 0), float(q.get("low") or 0)
        h, l = max(b["h"] for b in bars.values()), min(b["l"] for b in bars.values())
        miss = [f"最高 {hi:,g}（圖上 {h:,g}）"] if hi > h * 1.0001 else []
        miss += [f"最低 {lo:,g}（圖上 {l:,g}）"] if 0 < lo < l * .9999 else []
        if miss:
            out.append("和證交所的當日高低不同：" + "、".join(miss) + "；這幾筆不在來源的 1 分 K 裡，以證交所為準。")
        elif hi and lo:
            out.append("當日最高、最低與證交所一致。")
        total, have = float(q.get("lots") or 0), sum(b["lots"] or 0 for b in bars.values())
        if total and have:
            out.append(f"1 分 K 的量合計 {have:,.0f} 張，證交所全日 {total:,.0f} 張；差額主要是開盤、收盤集合競價，來源沒有提供分鐘明細。")
    return out


def to_csv(bars: dict, day: str, code: str) -> bytes:
    f = pd.DataFrame([{"日期": day, "時間": clock(m), "代號": code, "開": b["o"], "高": b["h"], "低": b["l"], "收": b["c"],
                       "量（張）": "" if b["lots"] is None else round(b["lots"], 3),
                       "來源": "證交所報價彙整" if b["live"] else "Yahoo 1 分 K"} for m, b in bars.items()])
    return f.to_csv(index=False).encode("utf-8-sig")


@st.cache_data(ttl=45, max_entries=40, show_spinner=False)
def fetch(symbol: str) -> dict:
    try:
        import yfinance as yf
        return yahoo_days(yf.Ticker(symbol).history(period="5d", interval="1m", auto_adjust=False, timeout=8), datetime.now(TAIPEI))
    except Exception:
        return {}


# ---------------------------------------------------------------- 畫面
def window(view: str, bars: dict) -> tuple[int, int, int]:
    """(起, 迄, 幾分合併)"""
    w = VIEWS.get(view)
    if w is None:
        z = max(bars, default=0)
        return max(0, z - 59), z, 1
    return w[0], w[1], 3 if w[1] == LAST else 1


def figure(bars: dict, view: str, prev: float | None, dark: bool):
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    a, z, n = window(view, bars)
    avg = vwap(bars)
    x = {m: b for m, b in group(bars, n).items() if a <= m <= z}
    sub, grid, line, up, dn = (("#B6C2D1", "#2A3442", "#F2C14E", "#F26B7E", "#36C999") if dark else
                               ("#525A65", "#E2E5E9", "#8A5A00", "#C4243D", "#0C7A59"))
    col = [up if b["c"] > b["o"] else dn if b["c"] < b["o"] else sub for b in x.values()]
    tip = [f"{clock(m)}" + (f"～{clock(min(LAST, m + n - 1))}" if n > 1 and m != LAST else "") + f"<br>開 {b['o']:,g}　高 {b['h']:,g}<br>低 {b['l']:,g}　收 {b['c']:,g}<br>"
           + ("量 未提供" if b["lots"] is None else f"量 {b['lots']:,.0f} 張") + ("<br>證交所報價彙整" if b["live"] else "") for m, b in x.items()]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[.76, .24], vertical_spacing=.03)
    fig.add_trace(go.Candlestick(x=list(x), open=[b["o"] for b in x.values()], high=[b["h"] for b in x.values()], low=[b["l"] for b in x.values()],
                                 close=[b["c"] for b in x.values()], increasing=dict(line=dict(color=up, width=1), fillcolor=up),
                                 decreasing=dict(line=dict(color=dn, width=1), fillcolor=dn), text=tip, hoverinfo="text"), row=1, col=1)
    w = [m for m in avg if a <= m <= z and avg[m] is not None]
    fig.add_trace(go.Scatter(x=w, y=[avg[m] for m in w], mode="lines", line=dict(color=line, width=1.6), hoverinfo="skip"), row=1, col=1)
    fig.add_trace(go.Bar(x=list(x), y=[b["lots"] for b in x.values()], marker_color=col, width=n * .8, hoverinfo="skip"), row=2, col=1)
    ys = [v for b in x.values() for v in (b["h"], b["l"])]
    if prev and ys and min(ys) * .995 <= prev <= max(ys) * 1.005:
        fig.add_hline(y=prev, line=dict(color=sub, width=1, dash="dot"), annotation_text=f"昨收 {prev:,g}", annotation_font=dict(size=12, color=sub), row=1, col=1)
    live = [m for m, b in x.items() if b["live"]]
    if live:
        fig.add_vrect(x0=min(live) - n / 2, x1=max(live) + n / 2, fillcolor=line, opacity=.12, line_width=0, row=1, col=1)
    step = 60 if z - a > 150 else 30 if z - a > 75 else 15
    ticks = [m for m in range(0, LAST + 1, step) if a <= m <= z]
    fig.update_layout(height=390, showlegend=False, dragmode=False, hovermode="closest", margin=dict(t=8, b=24, l=6, r=6), xaxis_rangeslider_visible=False,
                      plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", font=dict(size=12, color=sub))
    fig.update_xaxes(range=[a - 1, z + 1], tickvals=ticks, ticktext=[clock(m) for m in ticks], gridcolor=grid, fixedrange=True)
    fig.update_yaxes(side="right", fixedrange=True, gridcolor=grid, nticks=6, automargin=True)
    fig.update_yaxes(nticks=3, row=2, col=1)
    return fig


def head_html(name, code, price, prev, when, f, dark) -> str:
    from html import escape
    ink, sub, card, line, up, dn = (("#F0F3F6", "#9AA5B4", "#151B23", "#252F3D", "#F26B7E", "#36C999") if dark else
                                    ("#14171A", "#525A65", "#FFFFFF", "#E2E5E9", "#C4243D", "#0C7A59"))
    pct = (price / prev - 1) * 100 if prev else None
    color = lambda v: up if v and v > 0 else dn if v and v < 0 else ink
    cell = lambda t, v, c=ink: f'<div><dt style="font-size:12.5px;color:{sub}">{t}</dt><dd style="margin:0;font-size:16px;font-weight:600;color:{c}">{v}</dd></div>'
    away = (price / f["avg"] - 1) * 100 if f.get("avg") else None
    cells = [cell("均價線", NA if away is None else f"{f['avg']:,.2f}"), cell("和均價線差", NA if away is None else signed(away), color(away)),
             cell("最近 5 分鐘", NA if f.get("move5") is None else signed(f["move5"]), color(f.get("move5"))),
             cell("最近 5 分鐘的量", NA if f.get("vol") is None else f"當天平均的 {f['vol']:.1f} 倍"),
             cell("當日高點", f"{f['hi'][0]:,g}（{clock(f['hi'][1])}）"), cell("當日低點", f"{f['lo'][0]:,g}（{clock(f['lo'][1])}）")]
    return (f'<section aria-label="個股1分K現況" style="background:{card};color:{ink};border:1px solid {line};border-radius:12px;padding:14px 16px;margin:0 0 8px;font-variant-numeric:tabular-nums">'
            f'<div style="font-size:14px">{escape(str(name))}　{escape(str(code))}</div><div><b style="font-size:28px;color:{color(pct)}">{price:,g}</b>'
            f'<span style="font-size:16px;margin-left:10px;color:{color(pct)}">{"" if pct is None else signed(pct)}</span></div>'
            f'<div style="font-size:12.5px;color:{sub}">{escape(when)}</div>'
            f'<dl style="display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px 14px;margin:10px 0 0">{"".join(cells)}</dl></section>')


def spans_html(rows, dark) -> str:
    sub, line, up, dn = ("#9AA5B4", "#252F3D", "#F26B7E", "#36C999") if dark else ("#525A65", "#E2E5E9", "#C4243D", "#0C7A59")
    total = sum(r["lots"] or 0 for _, r in rows if r)
    td = f'style="text-align:right;padding:7px 0 7px 6px;border-top:1px solid {line}"'
    body = ""
    for t, r in rows:
        a, b = t.split(" ")
        body += f'<tr><th scope="row" style="text-align:left;font-weight:600;padding:7px 0;border-top:1px solid {line}">{a}<span style="display:block;font-size:12px;font-weight:400;color:{sub}">{b}</span></th>'
        if not r:
            body += f'<td colspan="4" {td}>還沒有資料</td></tr>'
            continue
        c = up if r["pct"] >= .005 else dn if r["pct"] <= -.005 else "inherit"
        share = "—" if not total or r["lots"] is None else f"{r['lots'] / total * 100:.0f}%"
        body += (f'<td {td}><b style="color:{c}">{signed(r["pct"])}</b></td><td {td}>{r["hi"]:,g}</td><td {td}>{r["lo"]:,g}</td><td {td}>{share}</td></tr>')
    head = "".join(f'<th scope="col" style="text-align:right;font-size:12.5px;font-weight:400;color:{sub};padding:0 0 6px 6px">{x}</th>' for x in ("漲跌", "最高", "最低", "量占比"))
    return (f'<table style="width:100%;border-collapse:collapse;border:0;font-size:14px;font-variant-numeric:tabular-nums;margin:4px 0 12px"><caption style="text-align:left;font-weight:700;padding-bottom:6px">各時段</caption>'
            f'<tr><th scope="col" style="text-align:left;font-size:12.5px;font-weight:400;color:{sub};padding-bottom:6px">時段</th>{head}</tr>{body}</table>')


def _session(now: datetime) -> bool:
    from stock_analysis_v117 import TW_CALENDAR_YEARS, _is_tw_trading_day
    return now.year in TW_CALENDAR_YEARS and _is_tw_trading_day(now.date()) and "09:00" <= now.strftime("%H:%M") <= "13:35"


def _body(symbol: str, name: str, quote_fn, dark: bool) -> None:
    now = datetime.now(TAIPEI)
    today, code = now.date().isoformat(), symbol.split(".")[0]
    try:
        q = quote_fn(symbol)
    except Exception:
        q = None
    days = {d: dict(b) for d, b in fetch(symbol).items()}
    live = recorder().add(symbol, q, now)
    if live:
        days[today] = merge(days.get(today, {}), live)
    if not days:
        st.warning(f"{NA}：讀不到 {name} 的 1 分 K。請確認代號，或稍後再試；沒有資料就不畫圖。")
        return
    opts = sorted(days, reverse=True)
    if st.session_state.get("mk_day") not in opts:
        st.session_state.pop("mk_day", None)
    c1, c2 = st.columns([1, 2])
    day = c1.selectbox("交易日", opts, key="mk_day", format_func=lambda d: f"{d[5:].replace('-', '/')}" + ("（今天）" if d == today else ""))
    view = c2.segmented_control("看哪一段", list(VIEWS), default="近60分" if day == today and _session(now) else "全天",
                                key=f"mk_view_{day == today}") or "全天"
    bars = days[day]
    f = facts(bars)
    same = bool(q) and str(q.get("date_str")) == day.replace("-", "") and q.get("is_trading") is True
    before = [d for d in opts if d < day]
    prev = float(q["yesterday_close"]) if same and q.get("yesterday_close") else days[before[0]][max(days[before[0]])]["c"] if before else None
    price = float(q["match_price"]) if same else f["price"]
    when = f"證交所報價 {q['time']}" if same else f"Yahoo 1 分 K，{day[5:].replace('-', '/')} {clock(f['last'])}"
    if day == today and _session(now) and not same:
        when += "（證交所即時報價暫時讀不到，此價延遲約 20 分鐘）"
    st.markdown(head_html(name, code, price, prev, when, f, dark), unsafe_allow_html=True)
    a, z, _ = window(view, bars)
    if any(a <= m <= z for m in bars):
        st.plotly_chart(figure(bars, view, prev, dark), key="mk_chart", width="stretch", theme=None, config={"displayModeBar": False, "scrollZoom": False})
        st.caption("紅漲綠跌；曲線是當日成交均價。" + ("全天以 3 分鐘合併一根。" if view == "全天" else "") + ("淡色底是證交所即時報價彙整的最近幾分鐘。" if any(b["live"] for b in bars.values()) else ""))
    else:
        st.info(f"這個時段還沒有 K 棒（{view}）。")
    rows = [(t, span(bars, *w)) for t, w in (("早盤 09:00–10:30", (0, 90)), ("盤中 10:30–12:00", (90, 180)), ("午間 12:00–13:00", (180, 240)), ("尾盤 13:00–13:30", (240, LAST + 1)))]
    st.markdown(spans_html(rows, dark), unsafe_allow_html=True)
    st.markdown("**當天發生過的事**\n\n" + "\n".join(f"- **{clock(m)}**　{t}" for m, t in f["events"]))
    with st.expander("資料完整度與下載"):
        st.markdown("\n".join("- " + x for x in quality(bars, q, day, now)))
        st.download_button("下載這一天的 1 分 K（CSV）", to_csv(bars, day, code), file_name=f"{code}_{day}_1m.csv", mime="text/csv", key="mk_csv")


def render(quote_fn, resolve_fn, names: dict | None = None, dark: bool | None = None) -> None:
    if dark is None:
        dark = bool(re.search("深色|曜石|Muse", str((st.session_state.get("user_data") or {}).get("ui_theme", ""))))
    st.markdown("### ⏱️ 個股1分K\n\n輸入代號，看每一分鐘的走勢。**只呈現行情，不給買賣點。**")
    items = {f"{c} {n}": s for c, s, n, _, k in policy.WATCHLIST if k != "興櫃"}
    opts = list(items)
    now = str(st.session_state.get("selected_tw_ticker") or "")
    at = next((i for i, x in enumerate(opts) if items[x] == now), next((i for i, x in enumerate(opts) if x.startswith("2330 ")), 0))
    pick = str(st.selectbox("股票代號或名稱", opts, index=at, key="mk_stock", accept_new_options=True,
                            help="清單以外的上市、上櫃股票，直接打代號後按 Enter。") or opts[at]).strip()
    symbol = items.get(pick)
    if not symbol:
        code = pick.split()[0].upper() if pick else ""
        if not re.fullmatch(r"\d{4,6}[A-Z]?", code):
            st.warning("請輸入 4～6 碼的上市或上櫃代號，例如 2330。")
            return
        symbol = str(resolve_fn(code) or "")
        if not re.fullmatch(r"[0-9]{4,6}[A-Z]?\.TWO?", symbol):
            st.warning(f"{NA}：找不到 {code} 的上市或上櫃資料。")
            return
    code = symbol.split(".")[0]
    if code in policy.BLOCKED_CODES:
        st.warning("此標的已下市或停止交易，不提供 1 分 K。")
        return
    name = pick.split(" ", 1)[1] if pick in items else (names or {}).get(symbol) or (names or {}).get(code) or code
    open_ = _session(datetime.now(TAIPEI))
    st.fragment(run_every="15s" if open_ else None)(_body)(symbol, name, quote_fn, dark)
    st.caption(("盤中每 15 秒更新。" if open_ else "目前不是交易時間，顯示最近的交易日。")
               + "歷史來自 Yahoo 1 分 K，盤中約延遲 20 分鐘；最近幾分鐘由證交所即時報價補上，這一頁要開著才會累積。")
    st.caption("⚠️ " + TEST_NOTE)
