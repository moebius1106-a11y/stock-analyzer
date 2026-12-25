"""V11.12.0 R13.7 — 跨市場 10 頁宏觀研究台視覺化與動態 Plotly 圖表引擎。

設計原則（Quiet Precision Terminal v2.0 + Taste-Design）：
- 3 秒掃描：即時連線燈號、市場溫度計半圓儀表、兩大關鍵防線動態距離條、事件倒數時間軸。
- 全互動 Plotly 圖表：取代靜態/暗色不協調的 Altair 舊圖，全 10 頁全面支援亮暗雙主題、十字線 hover、等寬數字與台股紅漲綠跌。
- 誠實透明：任何缺失即時報價嚴格顯示「★待核對」，絕不以靜態基準價冒充即時值。
- 無障礙保護：所有微動畫限定 transform / opacity 並包覆 prefers-reduced-motion: no-preference；零左側粗色條。
"""
from __future__ import annotations

from datetime import datetime
from html import escape
import math
from typing import Any

import pandas as pd

REFRESH_REVISION = "11120-r155"


def _pal(dark: bool) -> dict[str, str]:
    if dark:
        return {
            "bg": "#151B23",
            "sub": "#1B232E",
            "grid": "#252F3D",
            "ink": "#F0F3F6",
            "mut": "#9AA5B4",
            "teal": "#56B4C6",
            "up": "#F26B7E",
            "dn": "#36C999",
            "warn": "#E8A849",
            "up_fill": "rgba(242,107,126,0.16)",
            "dn_fill": "rgba(54,201,153,0.16)",
            "teal_fill": "rgba(86,180,198,0.14)",
        }
    return {
        "bg": "#FFFFFF",
        "sub": "#F7F7F5",
        "grid": "#E7EAEE",
        "ink": "#14171A",
        "mut": "#4A5460",
        "teal": "#0F5C6E",
        "up": "#C8233F",
        "dn": "#047857",
        "warn": "#B45309",
        "up_fill": "rgba(200,35,63,0.10)",
        "dn_fill": "rgba(4,120,87,0.10)",
        "teal_fill": "rgba(15,92,110,0.09)",
    }


def _clean_num(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def live_status_strip_html(
    live_count: int,
    total_count: int,
    latest_trade_date: str,
    updated_at: str,
    *,
    dark: bool = False,
    subtitle: str = "先看週報雷達 → 天氣（利率）→ 潮水（類股寬度）→ 最後才看船（個股）",
) -> str:
    """跨市場研究台頂部即時狀態條（帶動態呼吸綠點／警戒點與最新市場日）。"""
    dk = " cl-dark" if dark else ""
    if total_count > 0 and live_count == total_count:
        pill_cls = "md-pill-live"
        dot = '<span class="cl-live-dot"></span>'
        status_txt = f"{live_count}/{total_count} 即時連線"
    elif live_count > 0:
        pill_cls = "md-pill-warn"
        dot = '<span class="cl-live-dot"></span>'
        status_txt = f"{live_count}/{total_count} 部分即時（缺項標★待核對）"
    else:
        pill_cls = "md-pill-off"
        dot = ""
        status_txt = "離線／★待核對"

    date_txt = latest_trade_date or "★待核對"
    return (
        f'<div class="md-strip cl-enter{dk}" role="status" aria-label="跨市場即時連線狀態">'
        f'<div class="md-strip-left">'
        f'<span class="md-status-pill {pill_cls}">{dot}{escape(status_txt)}</span>'
        f'<span class="md-meta-chip">最新市場日 <b>{escape(date_txt)}</b></span>'
        f'<span class="md-meta-chip">刷新 <b>{escape(updated_at)}</b></span>'
        f'</div>'
        f'<div class="md-strip-sub">{escape(subtitle)}</div>'
        f'</div>'
    )


def thermometer_hero_html(
    temp_emoji: str,
    temp_label: str,
    temp_desc: str,
    score: int,
    *,
    breadth_text: str,
    breadth_pct: float | None,
    vix_price: float | None,
    updated_at: str,
    dark: bool = False,
) -> str:
    """第 1 頁「市場溫度計」動態半圓儀表 ＋ 11 類股寬度進度條。"""
    from desk_ui.clarity import speedometer_svg

    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    # score 介於 -4 ~ +3，映射到 0 ~ 100
    gauge_val = max(5.0, min(95.0, (score + 4.0) / 7.0 * 100.0))
    svg = speedometer_svg(gauge_val, 0.0, 100.0, label="市場熱度", dark=dark)
    bp = max(0.0, min(100.0, float(breadth_pct))) if breadth_pct is not None else 0.0
    bp_label = f"{breadth_text}（{bp:.0f}% 站上月線）" if breadth_pct is not None else "★待核對"
    vix_str = f"{vix_price:.2f}" if vix_price is not None else "★待核對"

    if score <= -2:
        tone_cls, bar_col = "nh-tone-risk", p["dn"]
    elif score >= 2:
        tone_cls, bar_col = "nh-tone-bull", p["up"]
    else:
        tone_cls, bar_col = "nh-tone-warn", p["teal"]

    return (
        f'<section class="nh-pulse cl-enter{dk}" aria-label="跨市場溫度計">'
        f'<div class="nh-vix-wrap">'
        f'<div class="nh-vix-gauge">{svg}</div>'
        f'<div class="nh-vix-body">'
        f'<div class="nh-p-head">'
        f'<span class="nh-p-title">{escape(temp_emoji)} 市場溫度計：{escape(temp_label)}</span>'
        f'<span class="nh-tone-pill {tone_cls}">VIX {escape(vix_str)}</span>'
        f'</div>'
        f'<div class="nh-p-summary">{escape(temp_desc)}</div>'
        f'<div class="nh-tug-labels">'
        f'<span>美股 11 大類股月線寬度</span>'
        f'<span><b>{escape(bp_label)}</b></span>'
        f'</div>'
        f'<div class="cl-meter-track"><div class="cl-meter-fill" style="width:{bp:.1f}%;background:{bar_col}"></div></div>'
        f'<div class="nh-p-foot">更新時間：{escape(updated_at)} · 寬度 ≥70% 偏強・40%–70% 輪動・&lt;40% 偏弱警戒。</div>'
        f'</div></div></section>'
    )


def defense_card_html(
    title: str,
    live_price: float | None,
    defense_level: float,
    warn_level: float,
    *,
    prefix: str = "",
    fmt: str = ",.1f",
    guard_text: str = "",
    guard_tone: str = "acc",
    ma20: float | None = None,
    ma60: float | None = None,
    note: str = "",
    dark: bool = False,
) -> str:
    """關鍵防守位動態緩衝卡片（嚴格離線顯示 ★待核對，同時標示即時 20MA／60MA 動態均線）。"""
    dk = " cl-dark" if dark else ""
    p = _pal(dark)

    tone_map = {
        "dn": ("nh-tone-risk", p["dn"]),
        "wn": ("nh-tone-warn", p["warn"]),
        "up": ("nh-tone-bull", p["up"]),
        "acc": ("nh-tone-neu", p["teal"]),
    }
    pill_cls, bar_col = tone_map.get(guard_tone, ("nh-tone-neu", p["teal"]))

    if live_price is None:
        val_html = "★待核對"
        gap_txt = "即時報價未取得"
        bar_w = 0.0
    else:
        gap_pct = (live_price - defense_level) / defense_level * 100.0 if defense_level > 0 else 0.0
        val_html = f"{escape(prefix)}{format(live_price, fmt)}"
        gap_txt = f"距防線 {prefix}{format(defense_level, fmt)}：{gap_pct:+.2f}%"
        # 視覺緩衝條：-5% -> 8%, 0% -> 45%, +10% -> 95%
        bar_w = max(8.0, min(96.0, 45.0 + gap_pct * 5.0))

    dyn_parts: list[str] = []
    if ma20 is not None:
        dyn_parts.append(f"即時 20MA：{prefix}{format(ma20, fmt)}")
    if ma60 is not None:
        dyn_parts.append(f"即時 60MA：{prefix}{format(ma60, fmt)}")
    dyn_html = f'<div class="md-dyn-ma">{" ｜ ".join(dyn_parts)}</div>' if dyn_parts else ""

    return (
        f'<article class="md-def-card cl-enter{dk}">'
        f'<div class="md-def-top">'
        f'<span class="md-def-lbl">{escape(title)}</span>'
        f'<span class="nh-tone-pill {pill_cls}">{escape(guard_text)}</span>'
        f'</div>'
        f'<div class="md-def-val">{val_html} <span class="md-def-gap">{escape(gap_txt)}</span></div>'
        f'<div class="cl-meter-track" style="margin:8px 0 6px">'
        f'<div class="cl-meter-fill" style="width:{bar_w:.1f}%;background:{bar_col}"></div>'
        f'</div>'
        f'{dyn_html}'
        f'<div class="md-def-note">{escape(note)}</div>'
        f'</article>'
    )


def upcoming_events_html(
    events: list[dict[str, Any]],
    *,
    dark: bool = False,
    title: str = "近期全球總經與休市倒數時間軸",
    empty_note: str = "目前尚無已排定之近期待公布事件（★待核對）。",
) -> str:
    """未來真實總經與休市事件卡片時間軸（自動附倒數標籤，不顯示已過期事件）。"""
    dk = " cl-dark" if dark else ""
    if not events:
        return (
            f'<section class="nh-pulse cl-enter{dk}">'
            f'<div class="nh-p-title">📅 {escape(title)}</div>'
            f'<div class="nh-p-sub">{escape(empty_note)}</div></section>'
        )

    cards = []
    for idx, ev in enumerate(events):
        delay = min(idx * 45, 360)
        imp = str(ev.get("impact") or "中")
        if imp in ("極高", "高"):
            imp_cls = "nh-tone-bull"
        elif imp == "休市":
            imp_cls = "nh-tone-neu"
        else:
            imp_cls = "nh-tone-warn"
        countdown = str(ev.get("countdown") or "")
        cd_html = f'<span class="nh-hot-pill"><span class="cl-live-dot"></span>{escape(countdown)}</span>' if countdown else ""
        watch = str(ev.get("watch") or "")
        watch_html = f'<div class="nh-ec-focus">{escape(watch)}</div>' if watch else ""
        cards.append(
            f'<article class="nh-ec-card cl-enter{dk}" style="animation-delay:{delay}ms">'
            f'<div class="nh-ec-head">'
            f'<strong>{escape(str(ev.get("event") or ""))}</strong>'
            f'<span class="nh-tone-pill {imp_cls}">衝擊：{escape(imp)}</span>'
            f'</div>'
            f'<div class="nh-ec-period" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">'
            f'<span>🗓️ {escape(str(ev.get("label") or ""))}</span>{cd_html}'
            f'</div>'
            f'{watch_html}'
            f'</article>'
        )
    return f'<div class="nh-ec-grid">{"".join(cards)}</div>'


def range_52w_bar_html(
    price: float | None,
    lo52: float | None,
    hi52: float | None,
    *,
    currency: str = "",
    dark: bool = False,
) -> str:
    """52 週高低位階動態進度條（第 4 頁個股研究 & 第 5 頁三張紙共用）。"""
    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    if price is None or lo52 is None or hi52 is None or hi52 <= lo52:
        return f'<div class="md-strip{dk}">52 週位階：<b>★待核對</b></div>'

    pos = max(0.0, min(100.0, (price - lo52) / (hi52 - lo52) * 100.0))
    from_hi = (price / hi52 - 1.0) * 100.0 if hi52 > 0 else 0.0
    bar_col = p["up"] if pos >= 75 else (p["dn"] if pos <= 25 else p["teal"])
    zone = "高位區（留意獲利賣壓）" if pos >= 80 else ("低位區（留意支撐築底）" if pos <= 25 else "中段整理區")

    return (
        f'<div class="md-def-card cl-enter{dk}" style="margin:8px 0 12px">'
        f'<div class="nh-tug-labels">'
        f'<span>52 週低點 <b>{lo52:,.2f}</b></span>'
        f'<span>現價位階 <b>{pos:.0f}%</b>（{zone} · 距年高 {from_hi:+.1f}%）</span>'
        f'<span>52 週高點 <b>{hi52:,.2f} {escape(currency)}</b></span>'
        f'</div>'
        f'<div class="cl-meter-track" style="height:8px">'
        f'<div class="cl-meter-fill" style="width:{pos:.1f}%;background:{bar_col}"></div>'
        f'</div></div>'
    )


def data_health_cards_html(checks: list[dict[str, Any]], *, dark: bool = False) -> str:
    """第 9 頁資料來源與品管即時健康度稽核卡。"""
    dk = " cl-dark" if dark else ""
    cards = []
    for idx, item in enumerate(checks):
        st_code = item.get("status", "off")
        if st_code == "ok":
            badge = '<span class="md-status-pill md-pill-live"><span class="cl-live-dot"></span>即時連線</span>'
        elif st_code == "warn":
            badge = '<span class="md-status-pill md-pill-warn">部分缺失</span>'
        else:
            badge = '<span class="md-status-pill md-pill-off">待核對</span>'
        cards.append(
            f'<article class="nh-ec-card cl-enter{dk}" style="animation-delay:{min(idx*40, 280)}ms">'
            f'<div class="nh-ec-head"><strong>{escape(str(item.get("name", "")))}</strong>{badge}</div>'
            f'<div class="nh-ec-period">{escape(str(item.get("source", "")))}</div>'
            f'<div class="nh-ec-focus">{escape(str(item.get("detail", "")))}</div>'
            f'</article>'
        )
    return f'<div class="nh-ec-grid">{"".join(cards)}</div>'


# ============================================================================
# 互動式 Plotly 圖表群（亮暗雙主題・台股紅漲綠跌・十字線 Hover）
# ============================================================================

def _base_layout(fig, *, title: str, height: int, dark: bool, y_suffix: str = "", x_suffix: str = "", has_legend: bool = True):
    p = _pal(dark)
    top_pad = 60 if (title and has_legend) else (44 if title else 16)
    fig.update_layout(
        title=dict(text=title, font=dict(size=13.5, color=p["ink"]), x=0.0, xanchor="left", y=0.98, yanchor="top") if title else None,
        height=height,
        margin=dict(l=12, r=28, t=top_pad, b=16),
        paper_bgcolor=p["bg"],
        plot_bgcolor=p["bg"],
        font=dict(color=p["ink"], family="JetBrains Mono, monospace", size=12),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0),
        xaxis=dict(showgrid=False, linecolor=p["grid"], ticksuffix=x_suffix, automargin=True),
        yaxis=dict(showgrid=True, gridcolor=p["grid"], ticksuffix=y_suffix, automargin=True),
    )
    return fig


def _padded_range(vals: list[float], *, min_pad: float = 1.2) -> list[float]:
    lo = min(min(vals, default=0.0), 0.0)
    hi = max(max(vals, default=0.0), 0.0)
    span = max(hi - lo, min_pad)
    return [lo - span * 0.28, hi + span * 0.30]


def plotly_spx_5d_shock_fig(dates: list[str], rets: list[float], *, dark: bool = False):
    """第 0 頁：S&P 500 近 5 日單日漲跌衝擊動態柱狀圖。"""
    import plotly.graph_objects as go

    if not dates or not rets or len(dates) != len(rets):
        return None
    p = _pal(dark)
    colors = [p["up"] if v >= 0 else p["dn"] for v in rets]
    fig = go.Figure(
        go.Bar(
            x=dates,
            y=rets,
            marker_color=colors,
            marker_line_width=0,
            text=[f"{v:+.2f}%" for v in rets],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="日期 %{x}<br>單日漲跌 %{y:+.2f}%<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_width=1, line_color=p["grid"])
    _base_layout(fig, title="S&P 500 近 5 日單日漲跌分布（紅漲綠跌）", height=265, dark=dark, y_suffix="%", has_legend=False)
    fig.update_layout(showlegend=False, yaxis=dict(range=_padded_range(rets, min_pad=0.6), showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True))
    return fig


def plotly_global_9assets_fig(bench_rows: list[dict[str, Any]], *, dark: bool = False):
    """第 0 頁：全球 9 大跨市場資產「單日% vs 近 5 日%」互動對比橫條圖。"""
    import plotly.graph_objects as go

    valid = [r for r in bench_rows if _clean_num(r.get("week_pct")) is not None]
    if not valid:
        return None
    valid = sorted(valid, key=lambda r: float(r["week_pct"]))
    p = _pal(dark)
    names = [r["name"] for r in valid]
    wk = [float(r["week_pct"]) for r in valid]
    day = [float(r["day_pct"]) if _clean_num(r.get("day_pct")) is not None else 0.0 for r in valid]
    x_rng = _padded_range(wk + day, min_pad=2.0)

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=names,
            x=wk,
            name="近 5 日%",
            orientation="h",
            marker_color=[p["up"] if v >= 0 else p["dn"] for v in wk],
            text=[f"{v:+.1f}%" for v in wk],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>近 5 日: %{x:+.2f}%<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            y=names,
            x=day,
            name="最新單日%",
            mode="markers",
            marker=dict(size=8, color=p["teal"], line=dict(width=1.5, color=p["bg"])),
            hovertemplate="%{y}<br>最新單日: %{x:+.2f}%<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_width=1, line_color=p["grid"])
    _base_layout(fig, title="全球 9 大資產即時動能（柱＝近 5 日% · 點＝單日%）", height=350, dark=dark, x_suffix="%", has_legend=True)
    fig.update_layout(
        hovermode="y unified",
        xaxis=dict(range=x_rng, showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def plotly_yield_curve_fig(ydf: pd.DataFrame, *, source_label: str = "FRED", dark: bool = False):
    """第 2 頁：美國 10Y vs 2Y 公債殖利率雙線互動圖。"""
    import plotly.graph_objects as go

    if ydf is None or ydf.empty or "10Y美債" not in ydf or "2Y美債" not in ydf:
        return None
    sub = ydf[["10Y美債", "2Y美債"]].dropna().tail(180)
    if sub.empty:
        return None
    p = _pal(dark)
    x_vals = [pd.Timestamp(i).strftime("%Y-%m-%d") for i in sub.index]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x_vals, y=sub["10Y美債"], name="10Y 美債殖利率", mode="lines", line=dict(color=p["up"], width=2.4), hovertemplate="10Y: %{y:.2f}%<extra></extra>"))
    fig.add_trace(go.Scatter(x=x_vals, y=sub["2Y美債"], name="2Y 美債殖利率", mode="lines", line=dict(color=p["teal"], width=2.0, dash="dash"), hovertemplate="2Y: %{y:.2f}%<extra></extra>"))
    _base_layout(fig, title=f"美國 10Y vs 2Y 公債殖利率走勢（{source_label}）", height=285, dark=dark, y_suffix="%", has_legend=True)
    return fig


def plotly_yield_spread_fig(ydf: pd.DataFrame, *, dark: bool = False):
    """第 2 頁：10Y - 2Y 殖利率利差互動圖（含 0% 倒掛警戒基準線）。"""
    import plotly.graph_objects as go

    if ydf is None or ydf.empty or "10Y-2Y利差" not in ydf:
        return None
    sub = ydf["10Y-2Y利差"].dropna().tail(180)
    if sub.empty:
        return None
    p = _pal(dark)
    x_vals = [pd.Timestamp(i).strftime("%Y-%m-%d") for i in sub.index]
    latest = float(sub.iloc[-1])
    line_col = p["up"] if latest < 0 else p["dn"]
    fill_col = p["up_fill"] if latest < 0 else p["dn_fill"]

    fig = go.Figure(
        go.Scatter(
            x=x_vals,
            y=sub.values,
            name="10Y - 2Y 利差",
            mode="lines",
            line=dict(color=line_col, width=2.2),
            fill="tozeroy",
            fillcolor=fill_col,
            hovertemplate="10Y-2Y 利差: %{y:+.2f}%<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_width=1.4, line_dash="dot", line_color=p["warn"], annotation_text="0% 倒掛分界線")
    _base_layout(fig, title="10Y - 2Y 殖利率利差（負值＝倒掛警戒）", height=235, dark=dark, y_suffix="%", has_legend=False)
    fig.update_layout(showlegend=False)
    return fig


def plotly_sector_rotation_fig(sec_df: pd.DataFrame, metric_col: str = "20日%", *, dark: bool = False):
    """第 3 頁：美股 11 大類股相對強弱動態分歧橫條圖（支援 單日%／5日%／20日% 切換）。"""
    import plotly.graph_objects as go

    if sec_df is None or sec_df.empty or metric_col not in sec_df.columns:
        return None
    valid = sec_df.dropna(subset=[metric_col]).sort_values(by=metric_col, ascending=True)
    if valid.empty:
        return None
    p = _pal(dark)
    vals = valid[metric_col].astype(float).tolist()
    fig = go.Figure(
        go.Bar(
            y=valid["類股"].tolist(),
            x=vals,
            orientation="h",
            marker_color=[p["up"] if v >= 0 else p["dn"] for v in vals],
            text=[f"{v:+.2f}%" for v in vals],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>" + metric_col + ": %{x:+.2f}%<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_width=1, line_color=p["grid"])
    _base_layout(fig, title=f"美股 11 大類股強弱輪動（{metric_col}・紅強綠弱）", height=360, dark=dark, x_suffix="%", has_legend=False)
    fig.update_layout(
        showlegend=False,
        hovermode="y",
        xaxis=dict(range=_padded_range(vals, min_pad=1.5), showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def plotly_stock_relative_fig(rel_df: pd.DataFrame, symbol: str, bench_name: str, *, dark: bool = False):
    """第 4 頁：近 60 日個股 vs 大盤歸一化相對績效互動圖。"""
    import plotly.graph_objects as go

    if rel_df is None or rel_df.empty or symbol not in rel_df or bench_name not in rel_df:
        return None
    p = _pal(dark)
    x_vals = [pd.Timestamp(d).strftime("%m/%d") for d in rel_df["Date"]]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x_vals,
            y=rel_df[symbol],
            name=f"{symbol}（研究標的）",
            mode="lines",
            line=dict(color=p["up"], width=2.6),
            fill="tozeroy",
            fillcolor=p["up_fill"],
            hovertemplate=f"{symbol}: %{{y:+.2f}}%<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x_vals,
            y=rel_df[bench_name],
            name=f"{bench_name}（基準大盤）",
            mode="lines",
            line=dict(color=p["teal"], width=2.0, dash="dash"),
            hovertemplate=f"{bench_name}: %{{y:+.2f}}%<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_width=1, line_color=p["grid"])
    _base_layout(fig, title=f"近 60 日累積報酬對比（{symbol} vs {bench_name}）", height=295, dark=dark, y_suffix="%", has_legend=True)
    return fig


def plotly_dual_currency_bar_fig(stock_pnl_twd: float, fx_pnl_twd: float, total_pnl_twd: float, *, dark: bool = False):
    """第 6 頁：美股雙幣別「股票損益 ＋ 匯率損益 ＝ 總台幣損益」視覺拆解圖。"""
    import plotly.graph_objects as go

    p = _pal(dark)
    labels = ["股票價差損益 (NT$)", "匯率波動損益 (NT$)", "台幣淨總損益 (NT$)"]
    vals = [stock_pnl_twd, fx_pnl_twd, total_pnl_twd]
    cols = [p["up"] if v >= 0 else p["dn"] for v in vals]
    fig = go.Figure(
        go.Bar(
            x=labels,
            y=vals,
            marker_color=cols,
            text=[f"NT${v:+,.0f}" for v in vals],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{x}<br>NT$%{y:+,.0f}<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_width=1, line_color=p["grid"])
    _base_layout(fig, title="雙幣損益拆解：股票賺賠 vs 匯率影響", height=260, dark=dark, has_legend=False)
    fig.update_layout(
        showlegend=False,
        yaxis=dict(range=_padded_range(vals, min_pad=1000.0), showgrid=True, gridcolor=p["grid"], automargin=True),
    )
    return fig


def plotly_adr_premium_fig(adr_rows: list[dict[str, Any]], *, dark: bool = False):
    """第 7 頁：台股四大 ADR 即時折溢價互動橫條圖。"""
    import plotly.graph_objects as go

    valid = [r for r in adr_rows if _clean_num(r.get("折溢價%")) is not None]
    if not valid:
        return None
    valid = sorted(valid, key=lambda r: float(r["折溢價%"]))
    p = _pal(dark)
    names = [f"{r['公司']} ({r['ADR代碼']})" for r in valid]
    vals = [float(r["折溢價%"]) for r in valid]
    fig = go.Figure(
        go.Bar(
            y=names,
            x=vals,
            orientation="h",
            marker_color=[p["up"] if v >= 0 else p["dn"] for v in vals],
            text=[f"{v:+.2f}%" for v in vals],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>ADR 折溢價: %{x:+.2f}%<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_width=1, line_color=p["grid"])
    _base_layout(fig, title="四大台股 ADR 即時折溢價（正數＝ADR 溢價・負數＝折價）", height=235, dark=dark, x_suffix="%", has_legend=False)
    fig.update_layout(
        showlegend=False,
        hovermode="y",
        xaxis=dict(range=_padded_range(vals, min_pad=2.0), showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def plotly_tax_savings_fig(div_gross: float, *, years: int = 10, dark: bool = False):
    """第 7 頁：美國 ETF (30% 稅) vs 愛爾蘭 UCITS ETF (15% 稅) 多年累計實領股利對比圖。"""
    import plotly.graph_objects as go

    p = _pal(dark)
    yrs = list(range(1, years + 1))
    us_cum = [div_gross * 0.70 * y for y in yrs]
    ie_cum = [div_gross * 0.85 * y for y in yrs]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=[f"第{y}年" for y in yrs], y=ie_cum, name="愛爾蘭 UCITS (扣15%)", marker_color=p["teal"], hovertemplate="累計實領: $%{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Bar(x=[f"第{y}年" for y in yrs], y=us_cum, name="美國註冊 ETF (扣30%)", marker_color=p["mut"], hovertemplate="累計實領: $%{y:,.0f}<extra></extra>"))
    _base_layout(fig, title=f"10 年累計稅後股利對比（10 年共省 ${(div_gross * 0.15 * years):,.0f} USD）", height=255, dark=dark, has_legend=True)
    fig.update_layout(barmode="group")
    return fig
