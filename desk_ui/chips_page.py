"""R16.0：籌碼與財報全覽（全模組進階視覺升級版）。讀每日整理好的結果；清單外的股票即時整理單一檔。只呈現公開資料與條件，不是買賣建議。"""
from __future__ import annotations

import json
import re
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st

from . import chips, chips_plus, policy

REFRESH_REVISION = "11120-r171"
BASE = "https://raw.githubusercontent.com/moebius1106-a11y/stock-analyzer/chip-data/"
TAIPEI = ZoneInfo("Asia/Taipei")
NA = "★待核對"
SECTIONS = ("總覽", "體質與屬性", "法人", "資券當沖", "大戶與外資", "營收", "獲利", "股利與估值", "K 線與事件", "清單選股")
STOCK_ONLY = {"營收", "獲利"}
MAX_BYTES = 2_000_000
CSS = """<style>
.cp-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 14px;margin:2px 0 8px;color:var(--qt-ink);font-variant-numeric:tabular-nums}
.cp-head b{font-size:1.25rem}.cp-head strong{font-size:1.6rem;line-height:1.2}.cp-head small{color:var(--qt-ink-2);font-size:.84rem}
.cp-up{color:var(--qt-up)}.cp-dn{color:var(--qt-dn)}
.cp-tags{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 12px}
.cp-pill{display:inline-flex;align-items:center;gap:4px;font-size:.78rem;font-weight:600;padding:3px 9px;border-radius:999px;border:1px solid var(--qt-line);background:var(--qt-subtle);color:var(--qt-ink);white-space:nowrap;font-variant-numeric:tabular-nums}
.cp-pill-up{background:rgba(196,36,61,.05);border-color:rgba(196,36,61,.32);color:var(--qt-up)}
.cp-pill-dn{background:rgba(12,122,89,.05);border-color:rgba(12,122,89,.32);color:var(--qt-dn)}
.cp-pill-ac{background:var(--qt-accent-soft);border-color:var(--qt-accent);color:var(--qt-accent-ink)}
.cp-list{border:1px solid var(--qt-line);border-radius:12px;background:var(--qt-surface);margin:6px 0 14px;padding:2px 16px}
.cp-ask{display:grid;grid-template-columns:auto 1fr;gap:2px 12px;padding:12px 0;border-top:1px solid var(--qt-line);color:var(--qt-ink)}
.cp-ask:first-child{border-top:0}.cp-ask b{font-size:1rem}.cp-ask p{grid-column:2;margin:0;line-height:1.65;font-size:.94rem;font-variant-numeric:tabular-nums}
.cp-ask small{color:var(--qt-ink-2);font-size:.8rem}
.cp-tag{font-size:.78rem;font-weight:700;padding:2px 6px;border-radius:6px;background:var(--qt-subtle);color:var(--qt-ink-2);min-width:3.6em;text-align:center;height:fit-content;white-space:nowrap;display:inline-block}
.cp-good{background:var(--qt-accent-soft);color:var(--qt-accent-ink)}.cp-bad{background:var(--qt-warn-soft);color:var(--qt-warn)}
.cp-two{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:12px;margin:6px 0 10px}
.cp-three{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:8px 0 12px}
.cp-box{border:1px solid var(--qt-line);border-radius:12px;background:var(--qt-surface);padding:12px 16px;color:var(--qt-ink)}
.cp-box h5{margin:0 0 6px;font-size:1rem;color:var(--qt-ink)}.cp-item{border-top:1px solid var(--qt-line);padding:8px 0;font-size:.92rem;line-height:1.5;font-variant-numeric:tabular-nums}
.cp-item:first-child{border-top:0}
.cp-item small{display:block;color:var(--qt-ink-2);font-size:.8rem}
.cp-say{font-size:1.1rem;font-weight:700;line-height:1.5;color:var(--qt-ink);margin:8px 0 2px}.cp-how{color:var(--qt-ink-2);font-size:.88rem;line-height:1.6;margin:0 0 6px}
.cp-num{display:grid;grid-template-columns:repeat(auto-fit,minmax(132px,1fr));gap:8px;margin:8px 0 12px}
.cp-num div{border:1px solid var(--qt-line);border-radius:10px;background:var(--qt-surface);padding:9px 12px;color:var(--qt-ink)}
.cp-num div>span{display:block;font-size:.8rem;color:var(--qt-ink-2)}.cp-num b{font-size:1.12rem;font-variant-numeric:tabular-nums}
.cp-tug-card{border:1px solid var(--qt-line);border-radius:12px;background:var(--qt-surface);padding:12px 16px;margin:6px 0 12px;color:var(--qt-ink)}
.cp-tug-top{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;font-variant-numeric:tabular-nums}
.cp-tug-track{display:flex;height:11px;border-radius:999px;overflow:hidden;background:var(--qt-subtle);gap:2px}
.cp-tug-track i{display:block;height:100%;transition:width .45s ease}
.cp-hc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin:8px 0 14px}
.cp-hc-row{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:7px 0;border-top:1px solid var(--qt-line);font-size:.9rem;font-variant-numeric:tabular-nums}
.cp-hc-row:first-child{border-top:0}
.cp-meter{height:7px;border-radius:999px;background:var(--qt-subtle);overflow:hidden;margin-top:5px}
.cp-meter i{display:block;height:100%;border-radius:999px;transition:width .45s ease}
.cp-wrap{overflow-x:auto;border:1px solid var(--qt-line);border-radius:10px;margin:6px 0 12px;background:var(--qt-surface)}
.cp-wrap table{border-collapse:collapse;width:100%;font-size:.88rem;color:var(--qt-ink)}
.cp-wrap th{background:var(--qt-subtle);color:var(--qt-ink-2);text-align:right;font-weight:600;padding:8px 9px;white-space:nowrap}
.cp-wrap td{border-top:1px solid var(--qt-line);text-align:right;padding:8px 9px;white-space:nowrap;font-variant-numeric:tabular-nums}
.cp-wrap th:first-child,.cp-wrap td:first-child{text-align:left;position:sticky;left:0;background:var(--qt-surface)}.cp-wrap th:first-child{background:var(--qt-subtle)}
.cp-alert{border:1px solid var(--qt-warn);background:var(--qt-warn-soft);color:var(--qt-ink);border-radius:10px;padding:10px 14px;margin:4px 0 10px;line-height:1.6;font-size:.94rem}
.cp-banner{border:1px solid var(--qt-line);background:var(--qt-surface);color:var(--qt-ink);border-radius:12px;padding:11px 15px;margin:6px 0 12px;line-height:1.55}
.cp-text td:last-child,.cp-text th:last-child{text-align:left;white-space:normal;min-width:13em;line-height:1.5}
.cp-bar{position:relative;height:10px;border-radius:5px;background:var(--qt-subtle);margin:8px 0 4px;border:1px solid var(--qt-line)}
.cp-bar i{position:absolute;top:-4px;width:4px;height:16px;border-radius:2px;background:var(--qt-accent)}
@media (prefers-reduced-motion:reduce){.cp-tug-track i,.cp-meter i{transition:none}}
</style>"""


# ---------------------------------------------------------------- 讀取
def _get(name: str):
    with requests.get(BASE + name, timeout=(4, 12), stream=True, headers={"User-Agent": "stock-analyzer"}) as r:
        r.raise_for_status()
        out = bytearray()
        for block in r.iter_content(65536):
            out += block
            if len(out) > MAX_BYTES:
                raise ValueError("file too large")
    return json.loads(out.decode("utf-8"))


@st.cache_data(ttl=900, show_spinner=False)
def load_index() -> dict:
    d = _get("index.json")
    if d.get("schema") != 1 or not isinstance(d.get("rows"), dict):
        raise ValueError("unexpected format")
    return d


@st.cache_data(ttl=900, show_spinner=False, max_entries=120)
def load_stock(code: str) -> dict:
    d = _get(f"stock/{code}.json")
    if not chips.valid(d) or d["code"] != code:
        raise ValueError("unexpected format")
    return d


@st.cache_data(ttl=21600, show_spinner=False, max_entries=40)
def load_other(code: str) -> dict:
    """清單外的股票：用免費公開 API 整理一檔，6 小時內不重抓。"""
    from .chips_job import one_stock
    d = one_stock(code, code, datetime.now(TAIPEI).date())
    if not chips.valid(d):
        raise ValueError("unexpected format")
    return d


def listed(code) -> bool:
    from .chips_job import universe
    return code in {w[0] for w in universe()}


def ready(code: str, timeout=0.0):
    """個股頁用：背景讀取，最多等 timeout 秒；沒好就回傳 (None, None)，不拖慢主畫面。"""
    from concurrent.futures import wait

    import market_live as ml
    if not listed(code):
        return None, None
    jobs = [ml.background_jobs().submit(("chips", code), load_stock, code), ml.background_jobs().submit("chips-index", load_index)]
    wait(jobs, timeout=timeout)
    out = []
    for j in jobs:
        try:
            out.append(ml._ready(j))
        except Exception:
            out.append(None)
    return tuple(out)


def price_pack(code: str) -> dict | None:
    """沿用行動籌碼室的日線（含官方收盤補值與代號核對）。"""
    import mobile_chip_hub as hub
    known = {c: sym for c, sym, *_ in policy.WATCHLIST}
    hp = hub._checked_history(known.get(code, f"{code}.TW"), code in known)
    return from_hub(hp.get("df"))


def from_hub(df) -> dict | None:
    if not isinstance(df, pd.DataFrame) or df.empty or not {"date", "open", "high", "low", "close", "volume_lots"} <= set(df):
        return None
    days = ["20" + str(x).replace("/", "-") for x in df["date"]]
    return dict(days=days, volume=dict(zip(days, map(float, df["volume_lots"]))), **{k: [float(v) for v in df[k]] for k in ("open", "high", "low", "close")})


def from_frame(df) -> dict | None:
    """台股診斷頁的日線（日期索引、量為股）。"""
    try:
        ix = df.index.tz_convert(TAIPEI) if df.index.tz is not None else df.index
        days = [i.date().isoformat() for i in ix]
        return dict(days=days, volume={d: float(v) / 1000 for d, v in zip(days, df["Volume"])}, **{k.lower(): [float(v) for v in df[k]] for k in ("Open", "High", "Low", "Close")})
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def lag(day, now) -> int:
    from .classic_page import lag as _lag
    return _lag(day, now) if day else 0


def full_facts(stock, price, index, today) -> tuple[dict, bool]:
    code = stock["code"]
    etf = code.startswith("00")
    x = chips.facts(stock, price, today)
    rows = (index or {}).get("rows") or {}
    group = next((g for c, _, _, g, _ in policy.WATCHLIST if c == code), None)
    x["group"] = group
    x["peer_pe"] = chips.peer_pe(rows, code, group) if group and not etf else None
    return x, etf


# ---------------------------------------------------------------- 小元件
def signed(v, text=None) -> str:
    if v is None:
        return NA
    text = text or f"{v:+,.0f}"
    return f'<span class="{"cp-up" if v > 0 else "cp-dn" if v < 0 else ""}">{escape(text)}</span>'


def fmt(v, digits=2, tail=""):
    return NA if v is None else f"{v:,.{digits}f}{tail}"


def pill(label: str, tone: str = "na") -> str:
    cls = "cp-pill-up" if tone == "up" else ("cp-pill-dn" if tone == "dn" else ("cp-pill-ac" if tone == "ac" else ""))
    return f'<span class="cp-pill {cls}">{escape(label)}</span>'


def table(head, rows) -> str:
    """字串一律跳脫；(數值, 顯示文字) 依正負上色。"""
    def cell(x):
        return f"<td>{signed(*x) if isinstance(x, tuple) else escape(NA if x is None else str(x))}</td>"
    top = "".join(f"<th>{escape(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(map(cell, r)) + "</tr>" for r in rows)
    return f'<div class="cp-wrap" tabindex="0"><table><thead><tr>{top}</tr></thead><tbody>{body}</tbody></table></div>'


def show_table(head, rows, first=8):
    st.markdown(table(head, rows[:first]), unsafe_allow_html=True)
    if len(rows) > first:
        with st.expander(f"看更早的 {len(rows) - first} 筆"):
            st.markdown(table(head, rows[first:]), unsafe_allow_html=True)


def say(title, how):
    st.markdown(f'<p class="cp-say">{escape(title)}</p><p class="cp-how">{escape(how)}</p>', unsafe_allow_html=True)


def numbers(items) -> str:
    return '<div class="cp-num">' + "".join(f"<div><span>{escape(k)}</span><b>{v}</b></div>" for k, v in items) + "</div>"


def colors(dark):
    return dict(ink="#F0F3F6", soft="#AEB8C5", grid="#252F3D", up="#FF6B7D", dn="#2FC493", a="#4FB3C8", b="#E9A23B") if dark else dict(
        ink="#14171A", soft="#525A65", grid="#E2E5E9", up="#C4243D", dn="#0C7A59", a="#0F5C6E", b="#A15C07")


def panels(x, parts, dark, key, height=165):
    """上下對齊的小圖，一張只畫一種單位；不用左右雙軸，避免把無關的兩條線看成有關。
    parts：[(標題, 種類 bar|line|vbar, 數值, 單位)]"""
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    c = colors(dark)
    fig = make_subplots(rows=len(parts), cols=1, shared_xaxes=True, vertical_spacing=.13 if len(parts) < 3 else .09, subplot_titles=[p[0] for p in parts])
    for i, (name, kind, ys, unit) in enumerate(parts, 1):
        tip = f"%{{x}}<br>%{{y:,.2f}} {unit}<extra></extra>" if unit in ("%", "元", "倍", "百萬", "點") else f"%{{x}}<br>%{{y:,.0f}} {unit}<extra></extra>"
        if kind == "line":
            fig.add_trace(go.Scatter(x=x, y=ys, mode="lines", line=dict(color=c["a"], width=2), hovertemplate=tip), row=i, col=1)
        else:
            col = [c["up"] if (v or 0) >= 0 else c["dn"] for v in ys] if kind == "bar" else c["a"]
            fig.add_trace(go.Bar(x=x, y=ys, marker_color=col, marker_line_width=0, hovertemplate=tip), row=i, col=1)
            fig.update_yaxes(zeroline=True, zerolinecolor=c["soft"], zerolinewidth=1, row=i, col=1)
    style(fig, c, height * len(parts) + 40)
    st.plotly_chart(fig, width="stretch", theme=None, key=key, config=dict(displayModeBar=False, scrollZoom=False))


def style(fig, c, height):
    fig.update_layout(height=height, showlegend=False, margin=dict(l=4, r=4, t=30, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", dragmode=False,
                      font=dict(color=c["soft"], size=12), bargap=.25, hoverlabel=dict(font_size=13))
    fig.update_xaxes(type="category", nticks=6, showgrid=False, fixedrange=True, color=c["soft"], automargin=True)
    fig.update_yaxes(gridcolor=c["grid"], fixedrange=True, color=c["soft"], automargin=True, nticks=5, tickformat=",.10~g")
    for a in fig.layout.annotations:
        a.update(x=0, xanchor="left", font=dict(color=c["ink"], size=13))


def closes(price, days):
    m = dict(zip(price["days"], price["close"])) if price else {}
    return [m.get(d) for d in days]


def alert_html(index, code, today) -> str:
    """處置與注意股放在最上面；清單外或沒抓到公告時明說，不當成沒事。"""
    alerts = (index or {}).get("alerts")
    if alerts is None or code not in ((index or {}).get("rows") or {}):
        return '<p class="cp-how">處置與注意股公告：★待核對</p>'
    lines = chips.alert_lines(alerts.get(code), today)
    return "".join(f'<div class="cp-alert"><b>⚠️ 官方公告</b>　{escape(t)}</div>' for t in lines)


def tug_bar_html(good_n: int, bad_n: int, mid_n: int, dark: bool) -> str:
    """多空因素拔河進度卡（紅＝有利條件・灰＝中性・綠＝留意條件）。"""
    c = colors(dark)
    tot = max(1, good_n + bad_n + mid_n)
    gw, mw, bw = good_n / tot * 100, mid_n / tot * 100, bad_n / tot * 100
    adv = "多方條件占優" if good_n >= bad_n + 2 else ("留意條件較多" if bad_n >= good_n + 2 else "多空條件拉鋸")
    tone = "up" if good_n >= bad_n + 2 else ("dn" if bad_n >= good_n + 2 else "na")
    return (
        f'<div class="cp-tug-card" role="region" aria-label="多空條件拔河">'
        f'<div class="cp-tug-top">'
        f'<span><b>⚖️ 多空條件對照：{adv}</b>　{pill(f"有利 {good_n} 項", "up")} {pill(f"留意 {bad_n} 項", "dn")}</span>'
        f'{pill(adv, tone)}</div>'
        f'<div class="cp-tug-track">'
        f'<i style="width:{gw:.1f}%;background:{c["up"]}"></i>'
        f'<i style="width:{mw:.1f}%;background:{c["grid"]}"></i>'
        f'<i style="width:{bw:.1f}%;background:{c["dn"]}"></i>'
        f'</div></div>'
    )


# ---------------------------------------------------------------- 各區
TONE = {"up": ("有利", "cp-good"), "dn": ("留意", "cp-bad"), "na": ("中性", "")}


def insight_html(rows) -> str:
    def one(r):
        word, cls = TONE[r["tone"]]
        day = f' <small>{chips._md(r["day"])}</small>' if r["day"] else ""
        return f'<div class="cp-ask"><span class="cp-tag {cls}">{"待核對" if NA in r["text"] else word}</span><b>{escape(r["title"])}{day}</b><p>{escape(r["text"])}</p></div>'
    body = "".join(map(one, rows))
    return f'<div class="cp-list">{body}</div>'


def _overview(stock, x, etf, price, dark):
    rows = chips.checks(x, etf)
    good = [r for r in rows if r["state"] == "good"]
    bad = [r for r in rows if r["state"] == "bad"]
    rest = [r for r in rows if r["state"] in ("mid", "na")]

    st.markdown(tug_bar_html(len(good), len(bad), len(rest), dark), unsafe_allow_html=True)
    st.markdown("##### 先看這幾句")
    st.markdown(insight_html(chips.insights(x, etf)), unsafe_allow_html=True)

    # 依四大構面（籌碼／價格／營收獲利／估值股利）分組對照有利與留意條件
    def box(title, items, cls):
        body = "".join(f'<div class="cp-item"><b>{escape(r["name"])}</b>　{escape(r["text"])}<small>{escape(r["group"])}・{escape(r["rule"])}</small></div>' for r in items)
        return f'<div class="cp-box"><h5><span class="cp-tag {cls}">{len(items)} 項</span> {title}</h5>{body or "<div class=cp-item>目前沒有符合的項目</div>"}</div>'

    st.markdown("##### 有利與留意條件（依籌碼・價格・基本面逐項核對）")
    st.markdown(f'<div class="cp-two">{box("有利條件", good, "cp-good")}{box("要留意", bad, "cp-bad")}</div>', unsafe_allow_html=True)
    if rest:
        with st.expander(f"沒有明顯方向或資料不足的 {len(rest)} 項"):
            body = "".join(f'<div class="cp-item"><b>{escape(r["name"])}</b>　{escape(r["text"])}<small>{escape(r["rule"])}</small></div>' for r in rest)
            st.markdown(f'<div class="cp-box">{body}</div>', unsafe_allow_html=True)
    st.caption("項目多寡不等於漲跌機率。門檻是常見的觀察標準，沒有回測證明能預測股價；要不要進場與防守價，一律以個股頁的主結論為準。")


def _health_and_style(stock, x, etf, price, dark):
    """六維度綜合體質健診・財務掃雷 ＋ 三維投資屬性適配雷達（長期存股 × 波段價值 × 短線價差）。"""
    import plotly.graph_objects as go
    hc = chips_plus.health_check(stock, price, x, etf)
    prof = chips_plus.shared_profile(stock, price, x, etf)
    c = colors(dark)

    say("體質健檢與投資屬性適配度", f"綜合評語：{hc['verdict']}")

    # 1. 六維健診卡片
    tr_pills = " ".join(pill(f"{t['name'].split()[0]} {t['word']}" + (f" ({t['gap']:+.1f}%)" if t["gap"] is not None else ""), t["tone"]) for t in hc["trends"])
    vb_w, vb_t = hc["val_badge"]
    qb_w, qb_t = hc["quality_badge"]
    scan_pill = pill("無明顯異常", "up") if hc["scan_clean"] else pill(f"留意 {len(hc['red_flags'])} 項", "dn")
    fit_pills = " ".join(pill(f"{k} {prof['scores'][k]}%", "ac") for k in prof["fits"] if prof["scores"].get(k) is not None) or pill(NA, "na")

    hc_html = (
        f'<div class="cp-box" style="margin:6px 0 14px">'
        f'<div class="cp-hc-row"><span><b>技術趨勢（短／中／長均線）</b></span><span>{tr_pills}</span></div>'
        f'<div class="cp-hc-row"><span><b>歷史與同業評價位階</b></span><span>{pill(vb_w, vb_t)}</span></div>'
        f'<div class="cp-hc-row"><span><b>營運與獲利體質</b></span><span>{pill(qb_w, qb_t)}</span></div>'
        f'<div class="cp-hc-row"><span><b>財務與籌碼掃雷</b></span><span>{scan_pill}</span></div>'
        f'<div class="cp-hc-row"><span><b>較契合的觀察屬性</b></span><span>{fit_pills}</span></div>'
        f'</div>'
    )
    st.markdown(hc_html, unsafe_allow_html=True)

    if hc["red_flags"]:
        flags_body = "".join(f'<div class="cp-item">⚠️ {escape(f)}</div>' for f in hc["red_flags"])
        st.markdown(f'<div class="cp-box" style="margin-bottom:12px"><h5>財務與籌碼掃雷提醒</h5>{flags_body}</div>', unsafe_allow_html=True)

    # 2. 三維投資屬性三角雷達圖 + 三卡並排
    st.markdown("##### 📐 三維投資屬性適配雷達（波段價值 × 長期存股 × 短線價差）")
    sc = prof["scores"]
    cats = ["長期存股", "波段價值", "短線價差"]
    vals = [sc.get(k) or 0 for k in cats]

    cards = []
    for k in ("波段價值", "長期存股", "短線價差"):
        v = sc.get(k)
        v_txt = f"{v}%" if v is not None else NA
        bar_w = v if v is not None else 0
        col = c["up"] if (v or 0) >= 70 else (c["a"] if (v or 0) >= 50 else c["soft"])
        cards.append(
            f'<div class="cp-box"><span>{escape(k)}適配度</span><div style="font-size:1.35rem;font-weight:700;margin-top:2px">{v_txt}</div>'
            f'<div class="cp-meter"><i style="width:{bar_w}%;background:{col}"></i></div></div>'
        )
    st.markdown(f'<div class="cp-three">{"".join(cards)}</div>', unsafe_allow_html=True)

    if any(sc.get(k) is not None for k in cats):
        fig = go.Figure(go.Scatterpolar(
            r=[*vals, vals[0]],
            theta=[*cats, cats[0]],
            fill="toself",
            fillcolor="rgba(79,179,200,0.24)" if dark else "rgba(15,92,110,0.18)",
            line=dict(color=c["a"], width=2.5),
            marker=dict(size=7, color=c["up"]),
            hovertemplate="%{theta}：%{r}%<extra></extra>",
        ))
        fig.update_layout(
            height=290,
            showlegend=False,
            margin=dict(l=28, r=28, t=26, b=22),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color=c["ink"], size=12.5),
            polar=dict(
                bgcolor="rgba(0,0,0,0)",
                radialaxis=dict(visible=True, range=[0, 100], gridcolor=c["grid"], tickfont=dict(color=c["soft"], size=10)),
                angularaxis=dict(gridcolor=c["grid"], tickfont=dict(color=c["ink"], size=13)),
            ),
        )
        st.plotly_chart(fig, width="stretch", theme=None, key="chips_fig_radar", config=dict(displayModeBar=False, scrollZoom=False))

    dim = st.radio("檢視單一屬性的計分特徵明細", ["波段價值", "長期存股", "短線價差"], horizontal=True, key="chips_style_dim")
    det_rows = [[r["name"], r["value"], NA if r["score"] is None else f"{r['score']} 分"] for r in prof["details"][dim]]
    st.markdown(table(["評估特徵", "這檔表現", "單項得分（0～100）"], det_rows), unsafe_allow_html=True)
    st.caption(f"屬性分數以 {(prof.get('day') or x['day'] or NA).replace('-', '/')} 收盤資料計算，與「持股體檢」同一份。" "依公開財報、配息填息、估值百分位與近期價量籌碼換算，僅協助辨識股票性格，不是未來報酬預測。")


def _institutions(stock, x, etf, price, dark):
    d = stock["d"]
    win = st.radio("籌碼日報統計區間", [1, 3, 5, 10, 20, 60], index=2, horizontal=True, key="chips_win", format_func=lambda v: f"近 {v} 日")
    rep = chips_plus.chip_daily_report(stock, price, window=win)
    reg = rep["regime"]
    pos_w, pos_t = rep["posture"]

    # 土洋對作／同步診斷卡 + 多週期籌碼日報摘要
    dt_warn = f"　｜　短線當沖占比 <b>{rep['dt_pct']:.0f}%</b>" if rep["dt_pct"] is not None else ""
    st.markdown(
        f'<div class="cp-banner">'
        f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">'
        f'<b>🧭 {escape(reg["title"])}</b><span>{pill(f"近 {rep['window']} 日：{pos_w}", pos_t)}</span></div>'
        f'<div style="margin-top:4px;font-size:.92rem;color:var(--qt-ink-2)">{escape(reg["desc"])}{dt_warn}</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown(numbers([
        (f"近 {rep['window']} 日三大法人", signed(rep["all_net"], chips.lots(rep["all_net"])) if rep["all_net"] is not None else NA),
        ("法人籌碼集中度", signed(rep["conc_pct"], f"{rep['conc_pct']:+.2f}%") if rep["conc_pct"] is not None else NA),
        ("區間成交總量", fmt(rep["vol_sum"], 0, " 張")),
        ("占發行股數比", signed(rep["share_pct"], f"{rep['share_pct']:+.2f}%") if rep["share_pct"] is not None else NA),
        ("區間週轉率", fmt(rep["turn_pct"], 2, "%")),
    ]), unsafe_allow_html=True)

    who = st.radio("看哪一種法人", ["三大法人合計", "外資", "投信", "自營商"], horizontal=True, key="chips_who")
    total = [None if None in v else sum(v) for v in zip(d["f"], d["t"], d["s"])]
    ys = {"三大法人合計": total, "外資": d["f"], "投信": d["t"], "自營商": d["s"]}[who]
    s5, s20, run = chips.tail_sum(ys, 5), chips.tail_sum(ys, 20), chips.streak(ys)
    word = "" if s5 is None else "買超" if s5 > 0 else "賣超"
    head = f"{who}近 5 日{word} {abs(s5):,.0f} 張" if s5 is not None else f"{who}近 5 日 {NA}"
    if abs(run) >= 2:
        head += f"，已連{abs(run)}日{'買' if run > 0 else '賣'}超"
    say(head, "紅柱是買進多於賣出，綠柱相反。下方同時附上 5 日法人籌碼集中度（法人合計買賣超 ÷ 同期成交量），正值擴大代表法人吸納力道增強。")
    v5 = chips.tail_sum(chips.volumes(stock, price), 5)
    st.markdown(numbers([("最近一日", signed(ys[-1] if ys else None)), ("近 5 日", signed(s5)), ("近 20 日", signed(s20)),
                         ("近 5 日占成交量", NA if s5 is None or not v5 else signed(s5, f"{s5 / v5 * 100:+.1f}%"))]), unsafe_allow_html=True)
    n = 60
    chart_parts = [
        ("收盤價（元）", "line", closes(price, d["dates"][-n:]), "元"),
        (f"{who}買賣超（張）", "bar", ys[-n:], "張"),
    ]
    if any(v is not None for v in rep["conc5"][-n:]):
        chart_parts.append(("5 日法人籌碼集中度（%）", "bar", rep["conc5"][-n:], "%"))
    panels([a[5:] for a in d["dates"][-n:]], chart_parts, dark, "chips_fig_inst", 150)
    show_table(["日期", "外資", "投信", "自營商", "合計", "5日集中%"],
               [[a[5:], (f, None), (t, None), (s, None), (z, None), None if c5 is None else (c5, f"{c5:+.1f}%")]
                for a, f, t, s, z, c5 in zip(*(list(reversed(v)) for v in (d["dates"], d["f"], d["t"], d["s"], total, rep["conc5"])))])
    st.caption("單位：張。外資不含外資自營商，與證交所、櫃買中心日報相同；分點券商明細需付費授權，本站不以推估值代替。")


def _margin(stock, x, etf, price, dark):
    d = stock["d"]
    ma = chips_plus.margin_analytics(stock, price)
    g = x["mg20"]
    head = f"融資餘額 {fmt(x['mg'], 0)} 張" + ("" if g is None else f"，20 日{'增加' if g > 0 else '減少'} {abs(g):.1f}%")
    say(head, "融資是散戶借錢買股票。股價跌、融資卻一直增加，代表攤平的人變多，遇到急跌容易出現追繳壓力；當沖比重越高，短線籌碼越浮動。")

    maint = ma["est_maint_pct"]
    maint_str = NA if maint is None else signed(maint - 166.0, f"{maint:.0f}%")
    st.markdown(numbers([
        ("融資餘額", fmt(x["mg"], 0, " 張")),
        ("融資占股本", fmt(ma["mg_share_pct"], 2, "%")),
        ("融券餘額", fmt(x["ms"], 0, " 張")),
        ("券資比", fmt(x["short_ratio"], 2, "%")),
        ("借券賣出餘額", fmt(d["sl"][-1] if d["sl"] else None, 0, " 張")),
        ("當沖比重", fmt(x["day1"], 0, "%")),
        ("估算融資均價", fmt(ma["est_cost"], 1, " 元")),
        ("估算整戶維持率", maint_str),
    ]), unsafe_allow_html=True)

    sub = st.radio("切換資券與當沖視角", ["融資", "融券", "券資比", "借券賣出", "當沖"], horizontal=True, key="chips_margin_sub")
    n = 60
    xs = [a[5:] for a in d["dates"][-n:]]
    cls_n = closes(price, d["dates"][-n:])
    if sub == "融資":
        pts = [("收盤價（元）", "line", cls_n, "元"), ("融資餘額（張）", "line", d["mg"][-n:], "張"), ("融資單日增減（張）", "bar", ma["mg_diff"][-n:], "張")]
    elif sub == "融券":
        pts = [("收盤價（元）", "line", cls_n, "元"), ("融券餘額（張）", "line", d["ms"][-n:], "張"), ("融券單日增減（張）", "bar", ma["ms_diff"][-n:], "張")]
    elif sub == "券資比":
        pts = [("收盤價（元）", "line", cls_n, "元"), ("券資比（%）", "line", ma["short_ratio"][-n:], "%"), ("融資單日增減（張）", "bar", ma["mg_diff"][-n:], "張")]
    elif sub == "借券賣出":
        pts = [("收盤價（元）", "line", cls_n, "元"), ("借券賣出餘額（張）", "line", d["sl"][-n:], "張"), ("當沖占成交量（%）", "vbar", ma["dt_ratio"][-n:], "%")]
    else:
        pts = [("收盤價（元）", "line", cls_n, "元"), ("當沖成交張數（張）", "vbar", d["dt"][-n:], "張"), ("當沖占成交量（%）", "vbar", ma["dt_ratio"][-n:], "%")]

    panels(xs, pts, dark, "chips_fig_margin", 145)
    show_table(["日期", "融資餘額", "融資增減", "融券餘額", "券資比", "當沖比重", "借券賣出餘額"],
               [[a[5:], fmt(m, 0), (k, None), fmt(s, 0), fmt(sr, 1, "%"), fmt(r, 0, "%"), fmt(q, 0)]
                for a, m, k, s, sr, r, q in zip(*(list(reversed(v)) for v in (d["dates"], d["mg"], ma["mg_diff"], d["ms"], ma["short_ratio"], ma["dt_ratio"], d["sl"])))])
    st.caption("單位：張。估算融資均價與維持率係依近 60 日融資增加張數與收盤價加權推算（非個別帳戶實際維持率，低於 166% 代表近期融資平均處於套牢區）。本站不鼓勵融資、融券或當沖。")


def _owners(stock, x, etf, price, dark):
    import plotly.graph_objects as go
    d = stock["d"]
    ob = chips_plus.ownership_breakdown(stock, x)
    head = f"外資持有 {fmt(x['fr'], 2, '%')}" + ("" if x["fr20"] is None else f"，20 日{'增加' if x['fr20'] > 0 else '減少'} {abs(x['fr20']):.2f} 個百分點")
    say(head, "外資持股比率是官方每天公布的實際持有比例，比單日買賣超更能看出長線資金方向。")

    st.markdown(numbers([
        ("總發行張數", fmt(ob["total_lots"], 0, " 張")),
        ("外資持股張數", fmt(ob["foreign_lots"], 0, " 張")),
        ("外資占股本比", fmt(ob["foreign_pct"], 2, "%")),
        ("融資占股本比", fmt(ob["margin_pct"], 2, "%")),
        ("借券賣占股本比", fmt(ob["sbl_pct"], 2, "%")),
    ]), unsafe_allow_html=True)

    n = 60
    panels([a[5:] for a in d["dates"][-n:]], [("收盤價（元）", "line", closes(price, d["dates"][-n:]), "元"), ("外資持股比率（%）", "line", d["fr"][-n:], "%")], dark, "chips_fig_owner")
    st.markdown("##### 大戶與散戶籌碼分佈（集保，每週一次）")
    if not stock["h"]:
        st.info("★待核對　還沒有這檔的集保資料。清單外的股票目前不收集。")
        return
    a, b, m_col = st.columns([1.2, 1.2, 1.0])
    big = a.radio("大戶：持有超過", list(chips.BIG), index=3, horizontal=True, key="chips_big", format_func=lambda v: f"{v} 張")
    small = b.radio("散戶：持有以下", list(chips.SMALL), index=3, horizontal=True, key="chips_small", format_func=lambda v: f"{v} 張")
    metric_mode = m_col.radio("檢視口徑", ["張數比例", "持股人數"], horizontal=True, key="chips_holder_mode")
    rows = chips.holders(stock, big, small)
    h = rows[-1]
    mid = max(0.0, 100 - h["big"] - h["small"])
    say(f"超過 {big} 張的 {h['big_n']:,} 位大戶，合計持有 {h['big']:.2f}%", f"{h['day'][5:].replace('-', '/')} 集保資料。大戶比例上升、散戶人數下降，代表籌碼往少數大股東集中。")
    c = colors(dark)
    seg = "".join(f'<div style="width:{v:.2f}%;background:{col}"></div>' for v, col in ((h["big"], c["up"]), (mid, c["a"]), (h["small"], c["dn"])))
    st.markdown(f'<div style="display:flex;height:18px;border-radius:6px;overflow:hidden;gap:2px" role="img" aria-label="大戶 {h["big"]:.1f}%，中實戶 {mid:.1f}%，散戶 {h["small"]:.1f}%">{seg}</div>'
                + numbers([(f"大戶（>{big} 張）", f'{h["big"]:.2f}%（{h["big_n"]:,} 人）'), ("中實戶", f"{mid:.2f}%"),
                           (f"散戶（≤{small} 張）", f'{h["small"]:.2f}%（{h["small_n"]:,} 人）'), ("股東總人數", f'{h["all_n"]:,} 人')]), unsafe_allow_html=True)

    if len(rows) >= 2:
        if metric_mode == "持股人數":
            panels([r["day"][5:] for r in rows], [("大戶人數（人）", "line", [r["big_n"] for r in rows], "人"), ("散戶人數（人）", "line", [r["small_n"] for r in rows], "人")], dark, "chips_fig_big", 150)
        else:
            panels([r["day"][5:] for r in rows], [("大戶持股（%）", "line", [r["big"] for r in rows], "%"), ("散戶持股（%）", "line", [r["small"] for r in rows], "%")], dark, "chips_fig_big", 150)

    show_table(["日期", "大戶持股", "較上次", "散戶持股", "大戶人數", "散戶人數", "總人數"],
               [[r["day"][5:], f'{r["big"]:.2f}%', (r["chg"], None if r["chg"] is None else f'{r["chg"]:+.2f}%'), f'{r["small"]:.2f}%', f'{r["big_n"]:,}', f'{r["small_n"]:,}', f'{r["all_n"]:,}'] for r in reversed(rows)])

    # 集保 15 級距完整金字塔
    tiers = chips_plus.tdcc_15_tiers(stock)
    if tiers:
        with st.expander("🏛️ 展開集保 15 級距完整籌碼金字塔（零股族 ～ 千張大戶）", expanded=len(rows) < 3):
            t_cols = [c["up"] if t["bucket"] == "大戶" else (c["a"] if t["bucket"] == "中實戶" else c["b"]) for t in tiers]
            y_vals = [t["pct"] if metric_mode == "張數比例" else t["holders"] for t in tiers]
            unit_lbl = "%" if metric_mode == "張數比例" else "人"
            fig_t = go.Figure(go.Bar(
                y=[t["label"] for t in tiers],
                x=y_vals,
                orientation="h",
                marker_color=t_cols,
                hovertemplate="%{y}<br>%{x:,.2f} " + unit_lbl + "<extra></extra>",
            ))
            style(fig_t, c, 410)
            fig_t.update_xaxes(type="linear", showgrid=True, gridcolor=c["grid"], nticks=5)
            fig_t.update_yaxes(type="category", showgrid=False, tickmode="linear", tick0=0, dtick=1, nticks=None)
            st.plotly_chart(fig_t, width="stretch", theme=None, key="chips_fig_tdcc15", config=dict(displayModeBar=False, scrollZoom=False))
            st.markdown(table(["級距", "群體", "持股占比", "較上次占比", "股東人數", "較上次人數"],
                              [[t["label"], t["bucket"], f"{t['pct']:.2f}%", None if t["diff_pct"] is None else (t["diff_pct"], f"{t['diff_pct']:+.2f}%"),
                                f"{t['holders']:,}", None if t["diff_holders"] is None else (t["diff_holders"], f"{t['diff_holders']:+,}")]
                               for t in reversed(tiers)]), unsafe_allow_html=True)

    if len(rows) < 4:
        st.caption(f"集保只公開最近一週，本站從 2026/12 開始每週累積，目前 {len(rows)} 筆；歷史變化趨勢圖會隨時間自動補齊。")


def _revenue(stock, x, etf, price, dark):
    import plotly.graph_objects as go
    r = chips.revenue(stock)
    if not r:
        st.info("★待核對　這檔沒有月營收資料。")
        return
    q = r[-1]
    say(f"{int(q['ym'][5:])} 月營收 {q['rev'] / 100:,.1f} 億元，年增 {chips._p(q['yoy'])}" + ("，創這段期間新高" if q["high"] else ""),
        "看年增率比看月增率準，因為很多行業有淡旺季。單月會跳動，連續 3 個月同方向才比較可信。")
    st.markdown(numbers([("月增", signed(q["mom"], chips._p(q["mom"]))), ("年增", signed(q["yoy"], chips._p(q["yoy"]))), ("今年累計年增", signed(q["cum"], chips._p(q["cum"]))),
                         ("近 3 月年增", signed(x["rev3"], chips._p(x["rev3"]))), ("連續年增月數", f"{x['rev_run']} 個月")]), unsafe_allow_html=True)

    view_mode = st.radio("營收圖表視角", ["近 3 年月營收與年增率", "歷年 1～12 月同月季節性比較"], horizontal=True, key="chips_rev_mode")
    if view_mode == "歷年 1～12 月同月季節性比較":
        seas = chips_plus.revenue_seasonal(stock, max_years=4)
        c = colors(dark)
        pal = ("#94A3B8", "#E9A23B", "#4FB3C8", "#FF6B7D") if dark else ("#94A3B8", "#A15C07", "#0F5C6E", "#C4243D")
        fig = go.Figure()
        months = [f"{m}月" for m in range(1, 13)]
        yrs = list(seas.keys())
        for idx, yr in enumerate(yrs):
            is_last = idx == len(yrs) - 1
            fig.add_trace(go.Scatter(
                x=months, y=seas[yr], name=f"{yr} 年", mode="lines+markers",
                line=dict(color=pal[idx % len(pal)], width=2.8 if is_last else 1.8),
                hovertemplate=f"{yr}年 %{{x}}<br>%{{y:,.2f}} 億元<extra></extra>",
            ))
        style(fig, c, 310)
        fig.update_layout(showlegend=True, legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0), margin=dict(l=4, r=4, t=42, b=8))
        st.plotly_chart(fig, width="stretch", theme=None, key="chips_fig_rev_seas", config=dict(displayModeBar=False, scrollZoom=False))
    else:
        s = r[-36:]
        panels([a["ym"][2:].replace("-", "/") for a in s], [("月營收（億元）", "vbar", [a["rev"] / 100 for a in s], "億元"), ("年增率（%）", "bar", [a["yoy"] for a in s], "%")], dark, "chips_fig_rev")
    show_table(["月份", "營收（億元）", "月增", "年增", "累計年增"], [[a["ym"].replace("-", "/") + ("　🔥新高" if a["high"] else ""), f'{a["rev"] / 100:,.2f}', *((a[k], chips._p(a[k])) for k in ("mom", "yoy", "cum"))] for a in reversed(r)])


def _profit(stock, x, etf, price, dark):
    q = chips.quarters(stock)
    if not q:
        st.info("★待核對　這檔沒有季報資料。")
        return
    z = q[-1]
    old = z["yoy"] or {}
    say(f"{z['q']} 每股盈餘 {fmt(z['eps'])} 元" + ("" if old.get("eps") is None else f"，去年同季 {old['eps']:.2f} 元"),
        "毛利率看產品好不好賺，營業利益率看本業賺不賺，淨利率還包含業外。三條一起往上最健康；只有淨利率上升，可能是一次性的業外收入。")
    st.markdown(numbers([("近四季每股盈餘", fmt(z["ttm_eps"], 2, " 元")), ("股東權益報酬率", fmt(z["roe"], 1, "%")), ("毛利率", fmt(z["gm"], 1, "%")), ("營業利益率", fmt(z["om"], 1, "%")),
                         ("業外占稅前淨利", fmt(z["nonop_pct"], 0, "%")), ("負債比", fmt(z["debt_pct"], 0, "%"))]), unsafe_allow_html=True)

    p_view = st.radio("財報檢視模式", ["三率與每股盈餘走勢", "損益與財務矩陣（金額）", "損益與財務矩陣（季增率）", "損益與財務矩陣（年增率）"], horizontal=True, key="chips_fin_mode")
    if p_view == "三率與每股盈餘走勢":
        s = q[-16:]
        parts = [("每股盈餘（元）", "bar", [a["eps"] for a in s], "元")]
        if any(a["om"] is not None for a in s):
            parts += [("毛利率（%）", "line", [a["gm"] for a in s], "%"), ("營業利益率（%）", "line", [a["om"] for a in s], "%")]
        panels([a["q"][2:] for a in s], [*parts, ("淨利率（%）", "line", [a["nm"] for a in s], "%")], dark, "chips_fig_fin", 135)
        show_table(["季度", "營收（億）", "毛利率", "營益率", "淨利率", "淨利（億）", "EPS"], [[a["q"], fmt(a["rev"] / 100, 1), fmt(a["gm"], 1, "%"), fmt(a["om"], 1, "%"), fmt(a["nm"], 1, "%"),
                                                                      (a["net"], None if a["net"] is None else f'{a["net"] / 100:,.1f}'), (a["eps"], None if a["eps"] is None else f'{a["eps"]:.2f}')] for a in reversed(q)])
    else:
        mode_key = "金額" if "金額" in p_view else ("季增率" if "季增率" in p_view else "年增率")
        m_head, m_rows = chips_plus.statement_matrix(stock, mode=mode_key, max_quarters=8)
        if m_head:
            st.markdown(table(m_head, m_rows), unsafe_allow_html=True)
            st.caption("比率類科目（三率、ROE、負債比）於季增率／年增率模式下以百分點差（pp）呈現，避免百分比再取百分比造成失真。增減達 10 倍以上代表對照期數字太小，只標「基期過低」。")
    if z["gm"] is None:
        st.caption("銀行、保險等金融業沒有毛利與營業利益，這兩欄會空著，不是資料錯誤。")


def _dividend(stock, x, etf, price, dark):
    import plotly.graph_objects as go
    today = datetime.now(TAIPEI).date()
    v, dv = x["val"], chips.dividends(stock)
    if v and v.get("pe") is not None:
        rank = v["pe_rank"]
        say(f"本益比 {v['pe']:.1f} 倍" + ("" if rank is None else f"，在近 3 年排第 {rank} 百分位"), "百分位越低，代表和自己過去比越便宜。便宜也可能是市場預期獲利要下滑，要搭配營收與獲利一起看。")
        lo, mid, hi = v["pe_range"]
        if hi > lo:
            at = min(100, max(0, (v["pe"] - lo) / (hi - lo) * 100))
            st.markdown(f'<div class="cp-bar" role="img" aria-label="近 3 年本益比區間，目前位置 {at:.0f}%"><i style="left:calc({at:.1f}% - 2px)"></i></div>'
                        f'<p class="cp-how">近 3 年每月取樣：最低 {lo:.1f} 倍　中間 {mid:.1f} 倍　最高 {hi:.1f} 倍</p>', unsafe_allow_html=True)
    elif not etf:
        say("沒有本益比可比較", "近四季虧損或官方未公布時，本益比沒有意義，改看股價淨值比與營收是否回升。")

    avg10 = (sum(a["cash"] + a["stock"] for a in dv[-10:]) / len(dv[-10:])) if dv else None
    st.markdown(numbers([("股價淨值比", fmt(v.get("pb"), 2, " 倍")), ("官方殖利率", fmt(v.get("dy"), 2, "%")), ("近一年現金股利", fmt(x["cash12"], 2, " 元")),
                         ("近 10 年平均股利", fmt(avg10, 2, " 元")), ("連續配息", f'{x["div_years"]} 年'),
                         ("同族群本益比", fmt(x["peer_pe"], 1, " 倍") if x["peer_pe"] else "樣本不足"), ("配息占獲利", fmt(x["payout"], 0, "%"))]), unsafe_allow_html=True)
    if x["next_ex"]:
        st.info(f"下次除息日 {x['next_ex'][0].replace('-', '/')}，每股現金 {x['next_ex'][1]:g} 元。除息當天股價會扣掉股利，不是真的下跌。")
    fs = x["fill"]
    if fs:
        st.markdown("##### 除息後多久漲回來（填息）")
        say(f"近 5 年除息 {fs['n']} 次，{fs['done']} 次已填息（{fs['rate']:.0f}%）", "填息是股價漲回除息前一天的收盤。沒有填息，等於左手領股利、右手賠價差。")
        st.markdown(numbers([("填息率", f"{fs['rate']:.0f}%"), ("平均天數", fmt(fs["avg"], 0, " 個交易日")), ("一半在幾天內", fmt(fs["mid"], 0, " 個交易日"))]), unsafe_allow_html=True)
        show_table(["除息日", "現金股利", "填息天數"], [[d.replace("-", "/"), f"{cash:g}", "尚未填息" if n is None else f"{n} 天"] for d, cash, n in reversed(stock["fill"])], 6)
    if x["close"] and len([a for a in dv if a["year"] < today.year]) >= 3:
        full = [a["cash"] for a in dv if a["year"] < today.year][-5:]
        st.markdown("##### 股利試算")
        money = st.number_input("投入金額（元）", 1000, 100_000_000, 100_000, 10_000, key="chips_money")
        shares = int(money // x["close"])
        st.markdown(numbers([("可買股數", f"{shares:,} 股"), ("一年約領", f"{shares * sum(full) / len(full):,.0f} 元"), ("最少到最多", f"{shares * min(full):,.0f}～{shares * max(full):,.0f} 元")]), unsafe_allow_html=True)
        st.caption(f"用最新收盤 {x['close']:,.2f} 元與最近 {len(full)} 個完整年度的現金股利估算，未扣手續費、所得稅與補充保費。過去配多少，不代表以後也會。")
    if dv:
        s = dv[-10:]
        c = colors(dark)
        fig = go.Figure()
        yrs = [str(a["year"]) for a in s]
        fig.add_trace(go.Bar(x=yrs, y=[a["cash"] for a in s], name="現金股利（元）", marker_color=c["a"], hovertemplate="%{x} 現金股利 %{y:.2f} 元<extra></extra>"))
        if any(a["stock"] > 0 for a in s):
            fig.add_trace(go.Bar(x=yrs, y=[a["stock"] for a in s], name="股票股利（元）", marker_color=c["b"], hovertemplate="%{x} 股票股利 %{y:.2f} 元<extra></extra>"))
        style(fig, c, 230)
        fig.update_layout(barmode="stack", showlegend=True, legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0), margin=dict(l=4, r=4, t=40, b=8))
        st.plotly_chart(fig, width="stretch", theme=None, key="chips_fig_div", config=dict(displayModeBar=False, scrollZoom=False))
        show_table(["除息年度", "現金股利", "股票股利", "合計", "次數"],
                   [[f'{a["year"]}{"（至今）" if a["year"] == today.year else "（已公告）" if a["year"] > today.year else ""}', f'{a["cash"]:.2f}', f'{a["stock"]:.2f}', f'{a["cash"] + a["stock"]:.2f}', a["n"]] for a in reversed(dv)])
    else:
        st.caption("近 10 年查無除息或除權紀錄。")
    if etf:
        st.caption("ETF 若曾分割，分割前的每股配息沒有換算，不能直接和分割後比較。")


def _kline(stock, x, etf, price, dark):
    if not price:
        st.info("★待核對　目前沒有可核對的日線。")
        return
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    k_top1, k_top2, k_top3 = st.columns([1.0, 1.2, 0.9])
    tf = k_top1.radio("K 線週期", ["日", "週", "月"], horizontal=True, key="chips_tf", format_func=lambda v: f"{v} K")
    n = k_top2.radio("範圍", [30, 60, 110], index=1, horizontal=True, key="chips_range", format_func=lambda v: f"近 {v} 根")
    show_ev = k_top3.checkbox("顯示事件標記", value=True, key="chips_show_ev")

    sub_c1, sub_c2 = st.columns(2)
    sub1_kind = sub_c1.selectbox("副圖一（對齊每根 K 棒）", list(chips_plus.SUBPANEL_OPTIONS), index=0, key="chips_sub1")
    sub2_opts = ["不顯示", *chips_plus.SUBPANEL_OPTIONS]
    sub2_default = sub2_opts.index("外資買賣超") if tf == "日" else 0
    sub2_kind = sub_c2.selectbox("副圖二（籌碼／資券／技術自由配對）", sub2_opts, index=sub2_default, key="chips_sub2")

    p_tf = chips_plus.resample_price(price, tf=tf) or price
    c = colors(dark)
    days = p_tf["days"][-n:]
    lab = [a[5:] if tf != "月" else a[:7] for a in days]
    ev = chips.events(stock, days[0], days[-1]) if show_ev else []

    gap20, gap60 = chips.pct(x["close"], x["ma20"]), chips.pct(x["close"], x["ma60"])
    say(f"收盤{'站上' if (gap20 or 0) >= 0 else '低於'}月線 {chips._p(gap20)}、{'站上' if (gap60 or 0) >= 0 else '低於'}季線 {chips._p(gap60)}" if gap20 is not None and gap60 is not None else "均線資料不足 60 天",
        "副圖可自由切換法人、外資持股、融資增減、當沖或 MACD／KD／RSI 與上方 K 線逐根對照；下方並附區間分價量籌碼密集區。")
    t = x["traits"]
    run = "—" if not t["run"] else f"連{abs(t['run'])}日{'漲' if t['run'] > 0 else '跌'}"
    peak = f"{t['high']} 日新高" if t["high"] else f"{t['low']} 日新低" if t["low"] else "沒有創新高低"
    st.markdown(numbers([("連續方向", run), ("收盤位置", peak), ("量是 20 日均量的", fmt(t["volx"], 1, " 倍")), ("當日週轉率", fmt(x["turn1"], 2, "%")), ("近 60 日週轉率", fmt(x["turn60"], 0, "%"))]), unsafe_allow_html=True)

    active_subs = [chips_plus.kline_subpanel(stock, p_tf, days, sub1_kind)]
    if sub2_kind != "不顯示":
        active_subs.append(chips_plus.kline_subpanel(stock, p_tf, days, sub2_kind))

    rows_cnt = 1 + len(active_subs)
    heights = [0.60, 0.20, 0.20] if rows_cnt == 3 else [0.74, 0.26]
    sub_titles = [f"{tf} K 線（含均線）", *(s[0] for s in active_subs)]
    fig = make_subplots(rows=rows_cnt, cols=1, shared_xaxes=True, vertical_spacing=.055, row_heights=heights, subplot_titles=sub_titles)

    o, h, l, k = (p_tf[q][-n:] for q in ("open", "high", "low", "close"))
    fig.add_trace(go.Candlestick(x=lab, open=o, high=h, low=l, close=k, name=f"{tf} K", increasing=dict(line_color=c["up"], fillcolor=c["up"]), decreasing=dict(line_color=c["dn"], fillcolor=c["dn"])), row=1, col=1)
    s = pd.Series(p_tf["close"])
    ma_names = ("5MA", "20MA（月線）", "60MA（季線）") if tf == "日" else tuple(f"{n_} {tf}均線" for n_ in (5, 20, 60))
    ma_specs = ((5, ma_names[0], "#9887EF", "dot"), (20, ma_names[1], c["a"], "solid"), (60, ma_names[2], c["b"], "dash"))
    for w, name, col, dash in ma_specs:
        if len(s) >= w:
            fig.add_trace(go.Scatter(x=lab, y=s.rolling(w).mean().iloc[-len(days):], mode="lines", name=name, line=dict(color=col, width=1.8 if w == 5 else 2.0, dash=dash), hovertemplate=name + " %{y:,.2f}<extra></extra>"), row=1, col=1)

    for r_idx, (s_title, s_kind, s_ys, s_unit) in enumerate(active_subs, start=2):
        tip = f"%{{x}}<br>%{{y:,.2f}} {s_unit}<extra></extra>" if s_unit in ("%", "點") else f"%{{x}}<br>%{{y:,.0f}} {s_unit}<extra></extra>"
        if s_title.startswith("成交量"):
            bar_cols = [c["up"] if b >= a else c["dn"] for a, b in zip(o, k)]
            fig.add_trace(go.Bar(x=lab, y=s_ys, marker_color=bar_cols, marker_line_width=0, name=s_title, hovertemplate=tip), row=r_idx, col=1)
        elif s_kind == "line":
            fig.add_trace(go.Scatter(x=lab, y=s_ys, mode="lines", line=dict(color=c["a"], width=2), name=s_title, hovertemplate=tip), row=r_idx, col=1)
        else:
            bar_cols = [c["up"] if (v or 0) >= 0 else c["dn"] for v in s_ys] if s_kind == "bar" else c["b"]
            fig.add_trace(go.Bar(x=lab, y=s_ys, marker_color=bar_cols, marker_line_width=0, name=s_title, hovertemplate=tip), row=r_idx, col=1)
            fig.update_yaxes(zeroline=True, zerolinecolor=c["soft"], zerolinewidth=1, row=r_idx, col=1)

    span = max(h) - min(l) if h and l else 0
    marks, rows_at = [], []             # rows_at：每一排最後一個編號的位置，太近就往下一排放
    apart = max(1, round(len(days) * .09))
    for i, e in enumerate(ev, 1):
        at = next((j for j, a in enumerate(days) if a >= e["day"]), None)
        if at is not None:
            line = next((r for r, p in enumerate(rows_at) if at - p >= apart), len(rows_at))
            rows_at[line:line + 1] = [at]
            marks.append((lab[at], min(l) - span * (.07 + .11 * line), str(i), e["text"]))
    if marks:
        fig.add_trace(go.Scatter(x=[m[0] for m in marks], y=[m[1] for m in marks], mode="markers+text", text=[m[2] for m in marks], textfont=dict(color="#FFFFFF" if not dark else "#0E1217", size=11),
                                 marker=dict(size=19, color=c["ink"] if not dark else c["soft"]), customdata=[m[3] for m in marks], hovertemplate="%{customdata}<extra></extra>", name="事件"), row=1, col=1)
    style(fig, c, 560 if rows_cnt == 3 else 470)
    fig.update_layout(xaxis_rangeslider_visible=False, showlegend=False)
    fig.update_xaxes(tickangle=0)
    st.plotly_chart(fig, width="stretch", theme=None, key="chips_fig_k", config=dict(displayModeBar=False, scrollZoom=False))
    st.markdown(f'<p class="cp-how"><b style="color:#9887EF">┈┈</b> {ma_names[0]}　<b style="color:{c["a"]}">━</b> {ma_names[1]}　<b style="color:{c["b"]}">╍</b> {ma_names[2]}</p>', unsafe_allow_html=True)
    if tf != "日":
        st.caption(f"法人買賣超、融資增減與當沖是整{tf}加總，最近一根算到 {x['day'][5:].replace('-', '/')}；期間內缺任何一天就留空，不用部分天數代替。最左邊一根可能不是完整的一{tf if tf == '週' else '個月'}。")

    if ev:
        st.markdown(table(["編號", "日期", "事件"], [[i, e["day"][5:].replace("-", "/"), e["text"]] for i, e in enumerate(ev, 1)]).replace('class="cp-wrap"', 'class="cp-wrap cp-text"'), unsafe_allow_html=True)
    elif show_ev:
        st.caption("這段期間沒有除息、除權或可確認公布日的月營收。")

    # 區間分價量支撐壓力圖（POC 最大量價區 & 70% 核心密集區）
    vbp = chips_plus.volume_by_price(price, n_days=min(len(price["days"]), n if tf == "日" else 110))
    if vbp:
        st.markdown("##### 📊 區間分價量累積密集區（POC 最大換手價位與 70% 核心區間）")
        st.markdown(numbers([
            ("最大量密集價 (POC)", f"{vbp['poc_price']:,.2f} 元"),
            ("70% 核心籌碼區間", f"{vbp['va_low']:,.1f} ～ {vbp['va_high']:,.1f} 元"),
            ("目前收盤位階", vbp["status"]),
        ]), unsafe_allow_html=True)
        v_cols = [c["up"] if idx == vbp["poc_index"] else (c["a"] if vbp["va_low"] <= vbp["centers"][idx] <= vbp["va_high"] else c["grid"]) for idx in range(len(vbp["volumes"]))]
        fig_vp = go.Figure(go.Bar(
            y=vbp["labels"], x=vbp["volumes"], orientation="h", marker_color=v_cols,
            hovertemplate="價位區間 %{y}<br>累積成交 %{x:,.0f} 張<extra></extra>",
        ))
        style(fig_vp, c, 360)
        fig_vp.update_xaxes(type="linear", showgrid=True, gridcolor=c["grid"], nticks=5)
        fig_vp.update_yaxes(type="category", showgrid=False, tickmode="linear", tick0=0, dtick=1, nticks=None)
        st.plotly_chart(fig_vp, width="stretch", theme=None, key="chips_fig_vbp", config=dict(displayModeBar=False, scrollZoom=False))
        st.caption("紅柱為區間最大成交量密集區（POC），青色為涵蓋 70% 成交量之核心換手區；依日線典型價估算。")


SORTS = {"近 5 日外資買賣超": "f5", "近 5 日投信買賣超": "t5", "近 5 日外資占成交量": "f5v", "外資持股 20 日變化": "fr20", "近 3 月營收年增": "rev3", "股東權益報酬率": "roe",
         "本益比百分位（低到高）": "pe_rank", "殖利率": "dy", "近一週報酬": "r5", "近一月報酬": "r21", "近一季報酬": "r63", "近一年報酬": "r252", "近 5 年填息率": "fill", "年化波動（低到高）": "vola", "近 60 日週轉率": "turn60"}


LISTS = ("排序比較", "快速選股", "持股體檢", "族群資金", "走勢比較", "行事曆")


def _name(c, r, index) -> str:
    warn = chips.alert_lines((index.get("alerts") or {}).get(c), datetime.now(TAIPEI).date())
    return f"{'⚠️ ' if warn else ''}{c} {r['name']}"


def _clean(group) -> str:
    return re.sub(r"^\W+", "", group)


def _lists(index, code, dark):
    if not index:
        st.info("★待核對　清單資料還在更新，請稍後再看。")
        return
    view = st.radio("看清單的方式", LISTS, horizontal=True, key="chips_list")
    if view == "排序比較":
        _compare(index, code)
    elif view == "快速選股":
        _presets(index)
    elif view == "持股體檢":
        _portfolio_health(index, dark)
    elif view == "族群資金":
        _flows(index, dark)
    elif view == "走勢比較":
        _race(index, code, dark)
    else:
        _calendar(index)


def _portfolio_health(index, dark):
    """持股風格契合度圓環 ＋ 持股體檢（評價 × 體質 × 法人動向 × 週月季年還原報酬）。"""
    import plotly.graph_objects as go
    rows = index["rows"]
    mine = [c for c in held_codes() if c in rows]
    default_codes = mine if mine else list(rows)[:8]
    st.session_state.setdefault("chips_pf_pick", default_codes)
    c1, c2 = st.columns([2.2, 1.0])
    picked = c1.multiselect("選擇要體檢的持股或觀察清單", list(rows), key="chips_pf_pick", format_func=lambda c: f"{c} {rows[c]['name']}")
    pref = c2.selectbox("您的投資風格偏好", ["波段價值", "長期存股", "短線價差"], key="chips_pf_pref")

    suite = chips_plus.portfolio_suite(rows, picked or default_codes, pref=pref)
    say(f"風格契合度：{suite['match_pct']:.0f}%（共檢視 {suite['count']} 檔）",
        "自動比對每檔股票的『波段價值・長期存股・短線價差』三維得分與您的偏好是否契合，並列出歷史評價位階、體質評級與四期還原報酬。")

    c = colors(dark)
    dist = suite["dist"]
    d_col1, d_col2 = st.columns([1.0, 1.5])
    with d_col1:
        fig = go.Figure(go.Pie(
            labels=[k for k, v in dist.items() if v["count"]],       # 0 檔的不畫，標籤才不會被切掉
            values=[v["count"] for v in dist.values() if v["count"]],
            hole=0.62,
            marker=dict(colors=[col for col, v in zip((c["b"], c["a"], c["up"], c["grid"]), dist.values()) if v["count"]]),
            textinfo="label+percent",
            hovertemplate="%{label}：%{value} 檔 (%{percent})<extra></extra>",
        ))
        fig.update_layout(height=230, showlegend=False, margin=dict(l=8, r=8, t=12, b=12), paper_bgcolor="rgba(0,0,0,0)", font=dict(color=c["ink"], size=12))
        st.plotly_chart(fig, width="stretch", theme=None, key="chips_fig_pf_donut", config=dict(displayModeBar=False))
    with d_col2:
        bars_html = []
        for k, info in dist.items():
            bars_html.append(
                f'<div style="margin:8px 0"><div style="display:flex;justify-content:space-between;font-size:.88rem">'
                f'<b>{escape(k)}</b><span>{info["weight_pct"]:.1f}%（{info["count"]} 檔）</span></div>'
                f'<div class="cp-meter"><i style="width:{info["weight_pct"]:.1f}%;background:{c["a"] if k != pref else c["b"]}"></i></div></div>'
            )
        st.markdown(f'<div class="cp-box">{"".join(bars_html)}</div>', unsafe_allow_html=True)

    def _ret_cell(val):
        return (val, None if val is None else f"{val:+.1f}%")

    t_rows = []
    for r in suite["rows"]:
        fit_txt = "✓ 契合" if r["is_fit"] else "風格不同"
        best_txt = f"{r['best']} {r['best_score']}%" if r["best_score"] is not None else r["best"]
        t_rows.append([
            _name(r["code"], rows[r["code"]], index),
            fmt(r["px"]),
            fit_txt,
            best_txt,
            r["val_badge"][0],
            r["quality_badge"][0],
            r["chip_badge"][0],
            _ret_cell(r["r5"]),
            _ret_cell(r["r21"]),
            _ret_cell(r["r63"]),
            _ret_cell(r["r252"]),
        ])
    show_table(["股票", "收盤", "偏好匹配", "主屬性得分", "評價位階", "體質", "法人5日", "週報酬", "月報酬", "季報酬", "年報酬"], t_rows, 25)
    st.caption("週／月／季／年報酬皆已還原除權息與分割。體檢評級依公開財報與本益比歷史百分位計算，僅供組合檢視，不改變個股頁主結論。")


def _presets(index):
    rows = index["rows"]
    hits = {n: [(c, r) for c, r in rows.items() if f(r)] for n, (_, f) in chips.PRESETS.items()}
    pick = st.radio("條件", list(hits), horizontal=True, key="chips_preset", format_func=lambda n: f"{n}（{len(hits[n])}）")
    say(f"{pick}：{len(hits[pick])} 檔符合", chips.PRESETS[pick][0] + "。")
    if hits[pick]:
        show_table(["股票", "收盤", "外資5日", "投信5日", "營收年增", "本益比", "殖利率", "月報酬"],
                   [[_name(c, r, index), fmt(r.get("px")), (r["f5"], None), (r["t5"], None), (r["rev3"], chips._p(r["rev3"])), fmt(r["pe"], 1), fmt(r["dy"], 2, "%"), (r.get("r21"), chips._p(r.get("r21")))] for c, r in hits[pick]], 25)
    st.caption("這些是方便縮小範圍的條件，沒有回測，不代表會漲。挑到之後，請到台股診斷看主結論與主防守價。缺資料的股票不會列入。")


def _flows(index, dark=False):
    import plotly.graph_objects as go
    f = chips.flows(index["rows"])
    top = next((x for x in f if x["all"] is not None), None)
    if not top:
        st.info("★待核對　還沒有收盤價可以換算金額，今晚更新後再看。")
        return
    valid = [x for x in f if x["all"] is not None]
    low = valid[-1]
    say(f"近 5 日法人買最多的是{_clean(top['group'])}（{top['all']:+,.0f} 億元），賣最多的是{_clean(low['group'])}（{low['all']:+,.0f} 億元）" if top["all"] > 0 > low["all"] else "各族群的法人買賣金額",
        "把同族群每一檔的外資與投信買賣超，用最新收盤換算成金額再相加。錢持續流進、股價也跟著漲，族群才算真的轉強。")
    if len(valid) >= 2:
        c = colors(dark)
        rev_v = list(reversed(valid))
        fig = go.Figure(go.Bar(
            y=[_clean(x["group"]) for x in rev_v],
            x=[x["all"] for x in rev_v],
            orientation="h",
            marker_color=[c["up"] if (x["all"] or 0) >= 0 else c["dn"] for x in rev_v],
            hovertemplate="%{y}<br>法人合計 %{x:+,.1f} 億元<extra></extra>",
        ))
        style(fig, c, max(260, len(rev_v) * 28 + 48))
        fig.update_xaxes(type="linear", showgrid=True, gridcolor=c["grid"], zeroline=True, zerolinecolor=c["soft"], nticks=6)
        fig.update_yaxes(type="category", showgrid=False, tickmode="linear", tick0=0, dtick=1, nticks=None)
        st.plotly_chart(fig, width="stretch", theme=None, key="chips_fig_flows", config=dict(displayModeBar=False, scrollZoom=False))
    show_table(["族群", "法人合計（億）", "外資（億）", "投信（億）", "週報酬", "月報酬", "營收年增", "本益比", "檔數"],
               [[_clean(x["group"]), *((x[k], None if x[k] is None else f"{x[k]:+,.1f}") for k in ("all", "f", "t")), *((x[k], None if x[k] is None else f"{x[k]:+.1f}%") for k in ("r5", "r21", "rev3")), fmt(x["pe"], 1), x["n"]] for x in f], 20)
    st.caption("只計算本站清單內的股票，不是全市場。報酬、營收與本益比取族群中位數；金額是估算值。")


def _race(index, code, dark):
    import plotly.graph_objects as go
    rows = index["rows"]
    st.session_state.setdefault("chips_race", [c for c in dict.fromkeys((code, "0050")) if c in rows])
    pick = st.multiselect("選 2 到 4 檔", list(rows), key="chips_race", max_selections=4, format_func=lambda c: f"{c} {rows[c]['name']}")
    n = st.radio("期間", [20, 60, 110], index=1, horizontal=True, key="chips_race_n", format_func=lambda v: f"近 {v} 天")
    packs = {}
    for c in pick:
        try:
            packs[c] = price_pack(c)
        except Exception:
            packs[c] = None
    good = {c: p for c, p in packs.items() if p}
    miss = [c for c in pick if c not in good]
    if miss:
        st.caption(f"★待核對　{'、'.join(miss)} 目前沒有可核對的日線。")
    days = sorted(set.intersection(*(set(p["days"]) for p in good.values())))[-n:] if good else []
    if len(good) < 2 or len(days) < 5:
        st.info("請至少選 2 檔有日線的股票。")
        return
    tone = ("#4FB3C8", "#E9A23B", "#E24D8B", "#9887EF") if dark else ("#0F5C6E", "#F47230", "#B0357A", "#6A4CE2")
    fig, res = go.Figure(), []
    for (c, p), col, dash in zip(good.items(), tone, ("solid", "dash", "dot", "dashdot")):
        y = closes(p, days)
        z = [(v / y[0] - 1) * 100 for v in y]
        res.append((z[-1], c, col))
        fig.add_trace(go.Scatter(x=[d[5:] for d in days], y=z, mode="lines", name=c, line=dict(color=col, width=2.4, dash=dash), hovertemplate=f"{c} {rows[c]['name']}<br>%{{x}}　%{{y:+.1f}}%<extra></extra>"))
    res.sort(reverse=True)
    say(f"近 {len(days)} 天最強的是 {res[0][1]} {rows[res[0][1]]['name']}（{res[0][0]:+.1f}%），最弱的是 {res[-1][1]} {rows[res[-1][1]]['name']}（{res[-1][0]:+.1f}%）", "全部從第一天的 0% 開始比，看誰走得強。贏過 0050，才代表選這檔比買大盤 ETF 好。")
    c = colors(dark)
    style(fig, c, 330)
    fig.update_yaxes(ticksuffix="%", zeroline=True, zerolinecolor=c["soft"])
    st.plotly_chart(fig, width="stretch", theme=None, key="chips_fig_race", config=dict(displayModeBar=False, scrollZoom=False))
    st.markdown("".join(f'<div class="cp-item"><b style="color:{col}">━━</b> {escape(k)} {escape(rows[k]["name"])}　{signed(v, f"{v:+.1f}%")}</div>' for v, k, col in res), unsafe_allow_html=True)
    st.caption("用一般收盤價計算，期間若有除息，報酬會少算股利。")


def _calendar(index):
    rows, items = index["rows"], index.get("calendar")
    if items is None:
        st.info("★待核對　行事曆還沒有資料，今晚更新後再看。")
        return
    today = datetime.now(TAIPEI).date().isoformat()
    ahead = [i for i in items if i[0] >= today]
    first = next((i for i in ahead if i[2] == "除息"), None)
    say(f"未來 60 天有 {len(ahead)} 件除權息與股利發放" if ahead else "未來 60 天還沒有公告的除權息", (f"最近一次除息是 {chips._md(first[0])} {first[1]} {rows.get(first[1], {}).get('name', '')}。" if first else "") + "要參加除息，最晚要在除息日前一個交易日買進。月營收固定在每月 10 日前公布。")
    if items:
        line = [[f"{chips._md(i[0])}{'（已過）' if i[0] < today else ''}", f"{i[1]} {rows.get(i[1], {}).get('name', '')}　{i[2]}，{i[3]}"] for i in [*ahead, *(i for i in items if i[0] < today)]]
        for k, part in enumerate((line[:20], line[20:])):
            if part:
                body = table(["日期", "股票與內容"], part).replace('class="cp-wrap"', 'class="cp-wrap cp-text"')
                (st.expander(f"看其餘 {len(part)} 件") if k else st).markdown(body, unsafe_allow_html=True)
    st.caption("只列公司已經公告的日期，沒有公告的不推測。")


def held_codes() -> list[str]:
    """行動籌碼室「持股總覽」輸入的持股；只留在這次瀏覽。"""
    frame = st.session_state.get("pf_table")
    if not isinstance(frame, pd.DataFrame) or frame.empty:
        return []
    from mobile_chip_hub import parse_portfolio_rows
    return [r["code"] for r in parse_portfolio_rows(frame)[0]]


def _use_held(codes):
    st.session_state["chips_only"] = codes


def _compare(index, code):
    rows = index["rows"]
    say(f"{len(rows)} 檔放在一起比", "選一個欄位排序。報酬已還原股利與分割，可直接互相比較；要留下特定幾檔，在「只看這些股票」輸入。")
    a, b = st.columns(2)
    key = a.selectbox("排序", list(SORTS), key="chips_sort")
    groups = sorted({r["group"] for r in rows.values()})
    group = b.selectbox("族群", ["全部", *groups], key="chips_group", format_func=lambda g: g if g == "全部" else re.sub(r"^\W+", "", g))
    only = st.multiselect("只看這些股票", list(rows), format_func=lambda c: f"{c} {rows[c]['name']}", key="chips_only", placeholder="不選就看全部")
    mine = [c for c in held_codes() if c in rows]
    if mine:
        st.button(f"只看我的持股（{len(mine)} 檔）", key="chips_mine", on_click=_use_held, args=(mine,))
    f = SORTS[key]
    pick = [(c, r) for c, r in rows.items() if (c in only if only else group in ("全部", r["group"]))]
    known = sorted((p for p in pick if p[1].get(f) is not None), key=lambda p: p[1][f], reverse=f not in ("pe_rank", "vola"))

    def ret(r, k):
        return (r.get(k), None if r.get(k) is None else f"{r[k]:+.1f}%")
    cols = {"f5": ("外資5日", lambda r: (r["f5"], None)), "t5": ("投信5日", lambda r: (r["t5"], None)), "f5v": ("外資占量", lambda r: ret(r, "f5v")),
            "fr20": ("外資持股20日", lambda r: (r["fr20"], None if r["fr20"] is None else f"{r['fr20']:+.2f}")), "rev3": ("營收年增", lambda r: ret(r, "rev3")), "roe": ("ROE", lambda r: fmt(r["roe"], 1, "%")),
            "pe": ("本益比", lambda r: fmt(r["pe"], 1)), "pe_rank": ("百分位", lambda r: "—" if r["pe_rank"] is None else str(r["pe_rank"])), "dy": ("殖利率", lambda r: fmt(r["dy"], 2, "%")),
            "r5": ("週", lambda r: ret(r, "r5")), "r21": ("月", lambda r: ret(r, "r21")), "r63": ("季", lambda r: ret(r, "r63")), "r252": ("年", lambda r: ret(r, "r252")),
            "fill": ("填息率", lambda r: fmt(r.get("fill"), 0, "%")), "vola": ("年化波動", lambda r: fmt(r.get("vola"), 0, "%")), "turn60": ("60日週轉", lambda r: fmt(r.get("turn60"), 0, "%"))}
    order = [f, *(k for k in cols if k != f)]          # 排序的欄位放最前面，手機不用往右滑才看得到
    show_table(["股票", *(cols[k][0] for k in order)], [[_name(c, r, index), *(cols[k][1](r) for k in order)] for c, r in known], 25)
    miss = len(pick) - len(known)
    st.caption(f"買賣超單位：張。{f'另有 {miss} 檔缺這個欄位，不列入排序。' if miss else ''}⚠️ 代表官方公告的處置股或近一週注意股。往右滑可看完整欄位。")


VIEWS = {"總覽": _overview, "體質與屬性": _health_and_style, "法人": _institutions, "資券當沖": _margin, "大戶與外資": _owners, "營收": _revenue, "獲利": _profit, "股利與估值": _dividend, "K 線與事件": _kline}


# ---------------------------------------------------------------- 頁面
def parse_code(raw) -> str | None:
    m = re.match(r"\s*([0-9]{4,6}[A-Z]?)\b", str(raw or "").upper())
    return m[1] if m else None


def _dark() -> bool:
    theme = str((st.session_state.get("user_data") or {}).get("ui_theme", ""))
    return "極淨白" not in theme and bool(theme)


def render():
    st.markdown("### 📊 籌碼與財報全覽")
    st.markdown(CSS, unsafe_allow_html=True)
    now, dark = datetime.now(TAIPEI), _dark()
    from .chips_job import universe
    names = {c: n for c, _, n, *_ in universe()}
    want = st.session_state.pop("chips_code", None)
    options = [f"{c} {n}" for c, n in names.items()]
    if want:
        st.session_state["chips_pick"] = f"{want} {names[want]}" if want in names else want
    st.session_state.setdefault("chips_pick", "2330 台積電")
    raw = st.selectbox("選股票，或直接輸入代號", options, key="chips_pick", accept_new_options=True)
    code = parse_code(raw)
    section = st.radio("看哪一項", SECTIONS, horizontal=True, key="chips_section")
    try:
        index = load_index()
    except Exception:
        index = None
    if section == "清單選股":
        _lists(index, code, dark)
        _sources(index, None)
        return
    if not code:
        st.info("請輸入 4 到 6 碼的台股代號，例如 2330。")
        return
    reason = policy.no_diagnosis_text(code)
    if reason:
        st.warning(reason)
        return
    try:
        if code in names:
            stock = load_stock(code)
        else:
            with st.spinner("清單外的股票，正在整理公開資料（約 5 到 15 秒）…"):
                stock = load_other(code)
    except Exception:
        st.warning(f"★待核對　{code} 目前讀不到籌碼與財報資料，可能是資料還在更新、免費額度用完，或代號不存在。請稍後再試。")
        return
    try:
        price = price_pack(code)
    except Exception:
        price = None
    x, etf = full_facts(stock, price, index, now.date())
    st.markdown(header(code, names.get(code, ""), price, x, now, stock=stock, etf=etf) + alert_html(index, code, now.date()), unsafe_allow_html=True)
    if etf and section in STOCK_ONLY:
        st.info(f"ETF 沒有{section}資料，請看法人、資券、股利或 K 線。")
    elif not x["day"] and section in ("法人", "資券當沖", "大戶與外資", "總覽", "體質與屬性"):
        st.info("★待核對　這檔還沒有每日籌碼資料，今晚更新後再看。")
    else:
        VIEWS[section](stock, x, etf, price, dark)
    _sources(index, stock)


def header(code, name, price, x, now, *, stock=None, etf=False) -> str:
    px = ""
    if price and len(price["close"]) >= 2:
        c0, c1 = price["close"][-2:]
        diff = c1 - c0
        cls = "cp-up" if diff > 0 else "cp-dn" if diff < 0 else ""
        vol_day = price["days"][-1]
        v_now = price["volume"].get(vol_day)
        vol_txt = f"　<small>總量 {v_now:,.0f} 張</small>" if v_now is not None else ""
        px = f'<strong class="{cls}">{c1:,.2f}</strong><span class="{cls}">{diff:+,.2f}（{diff / c0 * 100:+.2f}%）</span><small>{vol_day[5:].replace("-", "/")} 日線</small>{vol_txt}'
    late = lag(x["day"], now)
    day = f'<small>籌碼資料 {x["day"].replace("-", "/")}{f"　★落後 {late} 個交易日" if late > 1 else ""}</small>' if x["day"] else ""

    badges = []
    if x.get("group"):
        badges.append(pill(_clean(x["group"]), "na"))
    if stock is not None and x.get("day"):
        prof = chips_plus.shared_profile(stock, price, x, etf)
        if prof["best_score"] is not None:
            badges.append(pill(f"屬性：{prof['best']} {prof['best_score']}%", "ac"))
        hc = chips_plus.health_check(stock, price, x, etf)
        vb_w, vb_t = hc["val_badge"]
        if vb_w != NA:
            badges.append(pill(f"評價：{vb_w}", vb_t))
        for t in chips_plus.smart_tags(stock, price, x, etf)[:8]:
            badges.append(pill(t["label"], t["tone"]))
    tags_html = f'<div class="cp-tags">{"".join(badges)}</div>' if badges else ""
    return f'<div class="cp-head"><b>{escape(code)} {escape(name)}</b>{px}{day}</div>{tags_html}'


def _sources(index, stock):
    with st.expander("資料來源與限制"):
        when = "" if not index else f"清單最近更新：{index['generated'][:16].replace('T', ' ')}（{index['coverage']['have']}／{index['coverage']['want']} 檔）。"
        fund = f"這檔財報更新：{stock['fund_at']}。" if stock and stock.get("fund_at") else ""
        st.markdown(f"""{when}{fund}

- **三大法人、外資持股、融資融券、當沖、借券、本益比**：證交所與櫃買中心官方日報，每個交易日晚上 9:47 左右更新，隔天早上 7:17 再補一次。
- **處置股與注意股**：證交所與櫃買中心公告，隨每日更新。
- **大戶與散戶（15 級距）**：集保官方開放資料，每週一次，只公開最近一週，所以由本站逐週累積。
- **月營收、季報、股利**：公司公開申報，經 FinMind 免費公開資料整理，約每週更新；每月上旬會優先補營收。
- **日線、分價量與填息**：Yahoo Finance，缺最新收盤時用官方日報補；填息只計現金股利，分價量與融資成本均價皆以公開日線估算。

**這裡沒有的資料**：分點主力與買賣前 15 名、八大行庫、盤中大戶散戶、個別券商報告、各基金持股。這些需要付費授權，本站不用推估數字代替。""")


# ---------------------------------------------------------------- 個股頁的摘要卡
def _open(code):
    st.session_state["chips_code"] = code
    st.session_state["chips_section"] = "總覽"
    st.session_state["main_mode"] = "chips"


def summary(code: str, price: dict | None, key: str, timeout=0.0) -> None:
    """放在台股診斷與行動籌碼室：幾句話看重點，按鈕進完整頁。資料還沒好就不顯示，不擋主畫面。"""
    code = policy.bare(code)
    if not code or policy.no_diagnosis_text(code):
        return
    stock, index = ready(code, timeout)
    if stock and stock["d"]["dates"]:
        now = datetime.now(TAIPEI)
        x, etf = full_facts(stock, price, index, now.date())
        rows = chips.checks(x, etf)
        good, bad = (sum(r["state"] == s for r in rows) for s in ("good", "bad"))
        late = lag(x["day"], now)
        hc = chips_plus.health_check(stock, price, x, etf)
        prof = chips_plus.shared_profile(stock, price, x, etf)
        rep = chips_plus.chip_daily_report(stock, price, window=5)
        quick_pills = []
        if prof["best_score"] is not None:
            quick_pills.append(pill(f"{prof['best']} {prof['best_score']}%", "ac"))
        if hc["val_badge"][0] != NA:
            quick_pills.append(pill(f"評價：{hc['val_badge'][0]}", hc["val_badge"][1]))
        if hc["quality_badge"][0] != NA:
            quick_pills.append(pill(f"體質：{hc['quality_badge'][0]}", hc["quality_badge"][1]))
        quick_pills.append(pill(rep["regime"]["title"], rep["regime"]["tone"]))
        pills_row = f'<div class="cp-tags" style="margin:6px 0">{"".join(quick_pills)}</div>'
        st.markdown(f'{CSS}<section aria-label="籌碼與財報重點"><b>籌碼與財報重點</b>　<small style="color:var(--qt-ink-2)">有利 {good} 項・留意 {bad} 項'
                    f'{f"・★籌碼落後 {late} 個交易日" if late > 1 else ""}；只列現況，不改變主結論</small>{pills_row}{alert_html(index, code, now.date())}{insight_html(chips.insights(x, etf))}</section>', unsafe_allow_html=True)
    st.button("看完整籌碼與財報", key=key, on_click=_open, args=(code,), width="stretch")
