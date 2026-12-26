"""V11.12.0 R13.8 — 全站股票查詢與量化決策圖形視覺化引擎（Quiet Precision v2.0）.

涵蓋全站所有原本缺少視覺化圖表或純文字呈現之核心模組：
1. 個股查詢 3 秒體檢儀表板（台股／美股／ETF／期貨／大盤共用）：決策總分半圓儀表 ＋ 價格／主防守價／目標價視覺尺 ＋ 三維白話燈號。
2. 十大技術指標 × 葛蘭碧（stock_analysis_v117）：方向分數半圓儀表、10 指標多空橫條圖、風險停損停利價位尺、進出場／葛蘭碧視覺卡。
3. 全市場上市條件選股器（market_screener_v1110）：殖利率 × 本益比 × 外資買超四象限氣泡散點圖 ＋ 外資近 5 日買超前 12 名橫條圖。
4. 量化三引擎（quant_enhancer）：DCF 3×3 敏感度熱力圖、101 檔折溢價排行、CANSLIM Top 15、跨資產 6 指標強弱圖、FinRL 亂流雙儀表、回撤熔斷安全條、ATR 佔比圖、IS vs OOS 回測對比圖。
5. 交易員風控（tradermonty_suite）：做頭風險儀表、6 項紀律完成條、三階出場價位尺、波動率對比圖、高息防禦榜圖。
6. AI 研究員總部（ai_research_agents）：投組資產配置甜甜圈圖、-20% 壓力衝擊條狀圖、交易日誌逐筆與累計損益圖。
7. 次日漲跌預報（next_day_forecast）：常態機率鐘形分布圖（68% CI ＋ 紅漲綠跌面積）＋ 美股隔夜因子貢獻圖。
8. 模擬盤監控（sim_monitor_panel）與籌碼分價量（chip_views）：各帳本損益對比、累計淨值曲線、互動橫向分價量（POC 標示）。
"""
from __future__ import annotations

from html import escape
import math
from typing import Any

import numpy as np
import pandas as pd

REFRESH_REVISION = "11120-r170"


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
            "slate": "#64748B",
            "up_fill": "rgba(242,107,126,0.20)",
            "dn_fill": "rgba(54,201,153,0.18)",
            "teal_fill": "rgba(86,180,198,0.16)",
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
        "slate": "#94A3B8",
        "up_fill": "rgba(200,35,63,0.13)",
        "dn_fill": "rgba(4,120,87,0.13)",
        "teal_fill": "rgba(15,92,110,0.10)",
    }


def _num(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _layout(fig, *, title: str = "", height: int = 280, dark: bool = False, x_suffix: str = "", y_suffix: str = "", has_legend: bool = False):
    p = _pal(dark)
    top_pad = 58 if (title and has_legend) else (44 if title else 16)
    fig.update_layout(
        title=dict(text=title, font=dict(size=13.5, color=p["ink"]), x=0.0, xanchor="left", y=0.98, yanchor="top") if title else None,
        height=height,
        margin=dict(l=12, r=28, t=top_pad, b=16),
        paper_bgcolor=p["bg"],
        plot_bgcolor=p["bg"],
        font=dict(color=p["ink"], family="JetBrains Mono, monospace", size=12),
        hovermode="closest",
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0),
        xaxis=dict(showgrid=False, linecolor=p["grid"], ticksuffix=x_suffix, automargin=True),
        yaxis=dict(showgrid=True, gridcolor=p["grid"], ticksuffix=y_suffix, automargin=True),
    )
    return fig


def _pad_range(vals: list[float], *, min_pad: float = 1.5) -> list[float]:
    lo = min(min(vals, default=0.0), 0.0)
    hi = max(max(vals, default=0.0), 0.0)
    span = max(hi - lo, min_pad)
    return [lo - span * 0.26, hi + span * 0.30]


# ============================================================================
# 1. 核心股票查詢 3 秒體檢儀表板（台股／美股／ETF／期貨／大盤共用）
# ============================================================================

def stock_scorecard_html(
    *,
    label: str,
    score: float | None,
    close: float | None,
    stop_loss: float | None,
    target_price: float | None,
    currency: str = "元",
    ma20: float | None = None,
    is_downtrend: bool = False,
    no_stop: bool = False,
    dark: bool = False,
) -> str:
    """核心個股查詢 3 秒體檢儀表板：綜合總分半圓表 ＋ 價格／防守／目標價視覺尺 ＋ 白話燈號。"""
    from desk_ui.clarity import speedometer_svg

    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    sc = _num(score)
    px = _num(close)
    st_px = _num(stop_loss) if not no_stop else None
    tg_px = _num(target_price) if not no_stop else None

    sc_val = max(0.0, min(100.0, sc)) if sc is not None else 50.0
    svg = speedometer_svg(sc_val, 0.0, 100.0, label="決策總分", dark=dark)

    if sc is None:
        tone_cls, verdict_txt = "nh-tone-neu", "分數★待核對"
    elif sc >= 70 and not is_downtrend:
        tone_cls, verdict_txt = "nh-tone-bull", f"偏強格局（{sc:.0f} 分）"
    elif sc <= 40 or is_downtrend:
        tone_cls, verdict_txt = "nh-tone-risk", f"偏弱警戒（{sc:.0f} 分）"
    else:
        tone_cls, verdict_txt = "nh-tone-warn", f"區間震盪（{sc:.0f} 分）"

    # 價格／防守／目標區間視覺尺
    if px is not None and st_px is not None and 0 < st_px < px:
        cushion_pct = (px - st_px) / px * 100.0
        hi_ref = tg_px if (tg_px is not None and tg_px > px) else px * 1.10
        span = max(hi_ref - st_px, 1e-6)
        px_pos = max(8.0, min(92.0, (px - st_px) / span * 100.0))
        bar_col = p["dn"] if cushion_pct < 3.0 else (p["warn"] if cushion_pct < 6.0 else p["up"])
        tgt_txt = f"目標參考 {tg_px:,.2f}" if tg_px is not None else "停利待觀察"
        ruler_html = (
            f'<div class="nh-tug-labels">'
            f'<span>主防守 <b>{st_px:,.2f}</b></span>'
            f'<span>現價 <b>{px:,.2f} {escape(currency)}</b>（安全墊 {cushion_pct:.1f}%）</span>'
            f'<span><b>{tgt_txt}</b></span>'
            f'</div>'
            f'<div class="cl-meter-track" style="height:8px">'
            f'<div class="cl-meter-fill" style="width:{px_pos:.1f}%;background:{bar_col}"></div>'
            f'</div>'
        )
    else:
        px_str = f"{px:,.2f} {escape(currency)}" if px is not None else "★待核對"
        ruler_html = (
            f'<div class="nh-tug-labels">'
            f'<span>現價 <b>{px_str}</b></span>'
            f'<span>主防守價：<b>{"★待核對" if no_stop else "無有效停損基準"}</b></span>'
            f'</div>'
            f'<div class="cl-meter-track" style="height:8px">'
            f'<div class="cl-meter-fill" style="width:12%;background:{p["slate"]}"></div>'
            f'</div>'
        )

    ma_v = _num(ma20)
    if px is not None and ma_v is not None and ma_v > 0:
        ma_gap = (px - ma_v) / ma_v * 100.0
        ma_pill = (
            f'<span class="nh-tone-pill nh-tone-bull">月線之上 ({ma_gap:+.1f}%)</span>'
            if px >= ma_v
            else f'<span class="nh-tone-pill nh-tone-risk">月線之下 ({ma_gap:+.1f}%)</span>'
        )
    else:
        ma_pill = '<span class="nh-tone-pill nh-tone-neu">月線位階★待核對</span>'

    trend_pill = (
        '<span class="nh-tone-pill nh-tone-risk">防追高・偏弱整理</span>'
        if is_downtrend
        else '<span class="nh-tone-pill nh-tone-bull">多頭結構運作中</span>'
    )

    return (
        f'<section class="nh-pulse cl-enter{dk}" aria-label="個股 3 秒體檢儀表板">'
        f'<div class="nh-vix-wrap">'
        f'<div class="nh-vix-gauge">{svg}</div>'
        f'<div class="nh-vix-body">'
        f'<div class="nh-p-head">'
        f'<span class="nh-p-title">🎯 3 秒視覺體檢：{escape(label or "查詢標的")}</span>'
        f'<span class="nh-tone-pill {tone_cls}">{escape(verdict_txt)}</span>'
        f'</div>'
        f'<div style="display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 10px">{trend_pill}{ma_pill}'
        f'<span class="nh-topic-pill">現股波段・不做空・零槓桿</span></div>'
        f'{ruler_html}'
        f'<div class="nh-p-foot">左端＝主防守價、進度條＝現價安全緩衝、右端＝1.5R 參考目標；操作仍以上方主結論為準。</div>'
        f'</div></div></section>'
    )


# ============================================================================
# 2. 十大技術指標 × 葛蘭碧視覺組（stock_analysis_v117）
# ============================================================================

def indicator_score_panel_html(
    final_score: float,
    tech_score: float,
    ind: dict[str, dict[str, Any]],
    *,
    overnight_score: float | None = None,
    paused: bool = False,
    dark: bool = False,
) -> str:
    """十大指標總分半圓儀表（-100～+100 直接顯示帶正負號原值）＋ 白話行動指引 ＋ 偏多／中立／偏空拔河條。"""
    from desk_ui.clarity import speedometer_svg

    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    svg = speedometer_svg(float(final_score), -100.0, 100.0, label="方向分數", dark=dark)

    up_cnt = sum(1 for v in ind.values() if (v.get("score") or 0) > 0)
    dn_cnt = sum(1 for v in ind.values() if (v.get("score") or 0) < 0)
    neu_cnt = max(0, len(ind) - up_cnt - dn_cnt)
    tot = max(1, len(ind))

    if paused:
        status_pill = '<span class="nh-tone-pill nh-tone-neu">暫停判讀（★待核對）</span>'
        plain_call = "目前資料時效或風險濾網待核對，僅供結構檢視，不建議據以進出。"
    elif final_score >= 35:
        status_pill = '<span class="nh-tone-pill nh-tone-bull">偏多架構（仍核對主防守價）</span>'
        plain_call = "技術指標整體偏多，但公式未通過歷史回測；實際進場仍以個股頁主結論與主防守價為準。"
    elif final_score <= -35:
        status_pill = '<span class="nh-tone-pill nh-tone-risk">偏空警戒（不追價・不做空）</span>'
        plain_call = "指標多數偏空，建議先觀望並嚴守現金防禦，不建議買進亦不做空。"
    else:
        status_pill = '<span class="nh-tone-pill nh-tone-warn">⚪ 方向不明，先觀望</span>'
        plain_call = "目前多空指標力道拉鋸，缺乏明確單邊共識，先觀望即可、不必急於動作。"

    formula_line = (
        f"公式拆解：個股技術 <b>{tech_score:+.1f}</b> × 80% ＋ 美股隔夜 <b>{overnight_score:+.1f}</b> × 20% ＝ <b>{final_score:+.1f}</b>"
        if overnight_score is not None
        else f"純個股技術面得分 <b>{tech_score:+.1f}</b>（範圍 -100 ～ +100）"
    )

    return (
        f'<section class="nh-pulse cl-enter{dk}" aria-label="十大技術指標多空總覽">'
        f'<div class="nh-vix-wrap">'
        f'<div class="nh-vix-gauge">{svg}</div>'
        f'<div class="nh-vix-body">'
        f'<div class="nh-p-head">'
        f'<span class="nh-p-title">🔬 十大指標多空拔河　<b style="font-family:\'JetBrains Mono\',monospace">{final_score:+.1f}</b></span>'
        f'{status_pill}'
        f'</div>'
        f'<div class="nh-p-summary">{escape(plain_call)}</div>'
        f'<div class="nh-p-foot" style="margin:0 0 8px">{formula_line}</div>'
        f'<div class="nh-tug-labels">'
        f'<span style="color:{p["up"]}">▲ 偏多指標 <b>{up_cnt}</b> 項</span>'
        f'<span>⚪ 中立 <b>{neu_cnt}</b> 項</span>'
        f'<span style="color:{p["dn"]}">▼ 偏空指標 <b>{dn_cnt}</b> 項</span>'
        f'</div>'
        f'<div class="nh-tug-bar">'
        f'<i style="width:{up_cnt/tot*100:.1f}%;background:{p["up"]}"></i>'
        f'<i style="width:{neu_cnt/tot*100:.1f}%;background:{p["slate"]}"></i>'
        f'<i style="width:{dn_cnt/tot*100:.1f}%;background:{p["dn"]}"></i>'
        f'</div></div></div></section>'
    )


def category_weights_html(
    cats: dict[str, float],
    categories: tuple[tuple[str, float, tuple[str, ...]], ...],
    *,
    dark: bool = False,
) -> str:
    """四大類加權小計視覺卡（趨勢 35%・動能 25%・波動 20%・量能 20%）— 外部站未顯示之進階拆解。"""
    if not cats:
        return ""
    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    cards = []
    for name, weight, _ in categories:
        val = float(cats.get(name, 0.0))
        contrib = val * weight * 50.0
        col = p["up"] if val > 0.05 else (p["dn"] if val < -0.05 else p["slate"])
        tone = "nh-tone-bull" if val > 0.05 else ("nh-tone-risk" if val < -0.05 else "nh-tone-neu")
        w_pct = max(8.0, min(100.0, abs(val) / 2.0 * 100.0)) if abs(val) > 0.01 else 10.0
        cards.append(
            f'<article class="md-def-card cl-enter{dk}">'
            f'<div class="md-def-top"><span class="md-def-lbl">{escape(name)}（權重 {int(weight*100)}%）</span>'
            f'<span class="nh-tone-pill {tone}">貢獻 {contrib:+.1f} 分</span></div>'
            f'<div class="md-def-val" style="font-size:16px;color:{col}">類均分 {val:+.2f}</div>'
            f'<div class="cl-meter-track" style="margin-top:6px"><div class="cl-meter-fill" style="width:{w_pct:.0f}%;background:{col}"></div></div>'
            f'</article>'
        )
    return f'<div class="nh-ec-grid" style="grid-template-columns:repeat(auto-fit,minmax(195px,1fr));margin:6px 0 10px">{"".join(cards)}</div>'


def plotly_10_indicators_fig(ind: dict[str, dict[str, Any]], names: dict[str, str], *, dark: bool = False):
    """十大技術指標分數（-2～+2）互動橫條圖，紅偏多／綠偏空／灰中立。"""
    import plotly.graph_objects as go

    if not ind:
        return None
    p = _pal(dark)
    items = [(names.get(k, k), float(v.get("score") or 0), str(v.get("value") or "")) for k, v in ind.items()]
    items.sort(key=lambda x: x[1])
    labels = [x[0] for x in items]
    scores = [x[1] for x in items]
    vals = [x[2] for x in items]
    cols = [p["up"] if s > 0 else (p["dn"] if s < 0 else p["slate"]) for s in scores]

    fig = go.Figure(
        go.Bar(
            y=labels,
            x=scores,
            orientation="h",
            marker_color=cols,
            text=[f"{s:+.0f} ({v.split('（')[0].strip()})" for s, v in zip(scores, vals)],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>分數: %{x:+.0f}<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_width=1, line_color=p["grid"])
    _layout(fig, title="十大技術指標單項評分對照（-2 偏空 ～ +2 偏多）", height=340, dark=dark)
    fig.update_layout(showlegend=False, xaxis=dict(range=[-3.2, 3.2], showgrid=True, gridcolor=p["grid"], automargin=True), yaxis=dict(showgrid=False, automargin=True))
    return fig


def plotly_risk_ruler_fig(close_now: float, stop_8: float, atr_stop: float | None, tp_16: float, *, dark: bool = False):
    """停損／現價／停利視覺價位尺（Plotly 水平價位圖）。"""
    import plotly.graph_objects as go

    if not close_now or close_now <= 0:
        return None
    p = _pal(dark)
    rows = [("固定停損 (-8%)", stop_8, p["dn"])]
    if atr_stop is not None and atr_stop > 0:
        rows.append(("2×ATR 波動停損", atr_stop, p["warn"]))
    rows.append(("目前收盤價", close_now, p["teal"]))
    rows.append(("固定停利 (+16%)", tp_16, p["up"]))
    rows.sort(key=lambda x: x[1])

    fig = go.Figure(
        go.Bar(
            y=[r[0] for r in rows],
            x=[r[1] for r in rows],
            orientation="h",
            marker_color=[r[2] for r in rows],
            text=[f"{r[1]:,.2f} ({(r[1]/close_now - 1)*100:+.1f}%)" for r in rows],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x:,.2f}<extra></extra>",
        )
    )
    lo = min(r[1] for r in rows) * 0.94
    hi = max(r[1] for r in rows) * 1.12
    _layout(fig, title="停損與停利價位視覺對照尺（相對現價%）", height=230, dark=dark)
    fig.update_layout(showlegend=False, xaxis=dict(range=[lo, hi], showgrid=True, gridcolor=p["grid"], automargin=True), yaxis=dict(showgrid=False, automargin=True))
    return fig


def _clean_ind_val(raw_val: str) -> str:
    """保留指標核心主數值（截去括號附註但絕不從數字中間切斷）。"""
    s = str(raw_val or "").strip()
    if "（" in s:
        s = s.split("（", 1)[0].strip()
    return s


def indicators_bar_html(ind: dict[str, dict[str, Any]], names: dict[str, str], *, dark: bool = False) -> str:
    """十大技術指標多空分數（-2～+2）動態視覺長條圖（完整呈現主數值、絕不截字斷行）。"""
    if not ind:
        return ""
    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    items = [(names.get(k, k), float(v.get("score") or 0), _clean_ind_val(str(v.get("value") or ""))) for k, v in ind.items()]
    items.sort(key=lambda x: x[1], reverse=True)
    rows = []
    for lbl, sc, val in items:
        col = p["up"] if sc > 0 else (p["dn"] if sc < 0 else p["slate"])
        pill_cls = "nh-tone-bull" if sc > 0 else ("nh-tone-risk" if sc < 0 else "nh-tone-neu")
        w = max(12.0, min(100.0, abs(sc) / 2.0 * 100.0)) if sc != 0 else 10.0
        tag = f"{sc:+.0f}" if sc != 0 else "0"
        short_lbl = lbl.split("(")[0].strip()
        rows.append(
            f'<div style="display:grid;grid-template-columns:minmax(108px,11em) 1fr auto;align-items:center;gap:10px;margin:7px 0;font-size:12.5px">'
            f'<span class="nh-t-name" style="overflow:hidden;text-overflow:ellipsis">{escape(short_lbl)}</span>'
            f'<div class="cl-meter-track" style="height:7px"><div class="cl-meter-fill" style="width:{w:.0f}%;background:{col}"></div></div>'
            f'<span style="display:inline-flex;align-items:center;gap:7px;white-space:nowrap;font-family:\'JetBrains Mono\',monospace;font-variant-numeric:tabular-nums">'
            f'<span style="color:{p["mut"]};font-size:12px">{escape(val)}</span>'
            f'<span class="nh-tone-pill {pill_cls}" style="min-width:2.6em;justify-content:center">{tag}</span>'
            f'</span></div>'
        )
    return (
        f'<div class="md-def-card cl-enter{dk}" style="margin:6px 0 12px">'
        f'<div class="nh-r-title">📊 十大技術指標單項多空力道（紅＝偏多 ＋1/＋2 · 灰＝中立 0 · 綠＝偏空 －1/－2）</div>'
        f'{"".join(rows)}</div>'
    )


def risk_ruler_html(close_now: float, stop_8: float, atr_stop: float | None, tp_16: float, *, dark: bool = False) -> str:
    """停損／現價／停利視覺價位對照尺（純 HTML 動態進度條，清晰對比風險與報酬距離）。"""
    if not close_now or close_now <= 0:
        return ""
    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    entries = [("固定停利 (+16%)", tp_16, p["up"]), ("目前收盤價", close_now, p["teal"])]
    if atr_stop is not None and atr_stop > 0:
        entries.append(("2×ATR 停損", atr_stop, p["warn"]))
    entries.append(("固定停損 (-8%)", stop_8, p["dn"]))
    entries.sort(key=lambda x: x[1], reverse=True)
    lo = min(e[1] for e in entries) * 0.96
    hi = max(e[1] for e in entries)
    span = max(hi - lo, 1e-6)
    rows = []
    for lbl, px, col in entries:
        w = max(12.0, min(100.0, (px - lo) / span * 100.0))
        gap = (px / close_now - 1.0) * 100.0
        rows.append(
            f'<div style="display:grid;grid-template-columns:minmax(108px,9.5em) 1fr auto;align-items:center;gap:10px;margin:7px 0;font-size:12.5px">'
            f'<span class="nh-t-name">{escape(lbl)}</span>'
            f'<div class="cl-meter-track" style="height:8px"><div class="cl-meter-fill" style="width:{w:.1f}%;background:{col}"></div></div>'
            f'<span class="nh-t-cnt" style="color:{col};white-space:nowrap">{px:,.2f} ({gap:+.1f}%)</span>'
            f'</div>'
        )
    return (
        f'<div class="md-def-card cl-enter{dk}" style="margin:8px 0 12px">'
        f'<div class="nh-r-title">📏 停損停利價位視覺對照尺（相對現價距離%）</div>'
        f'{"".join(rows)}</div>'
    )


def rule_cards_html(items: list[dict[str, Any]], *, kind: str = "entry", dark: bool = False) -> str:
    """進出場規則／葛蘭碧八大法則動態卡片網格。"""
    dk = " cl-dark" if dark else ""
    cards = []
    for idx, r in enumerate(items):
        trig = bool(r.get("triggered"))
        if trig:
            pill = '<span class="nh-tone-pill nh-tone-bull">▲ 已觸發</span>' if kind == "entry" else '<span class="nh-tone-pill nh-tone-risk">▼ 已觸發</span>'
        else:
            pill = '<span class="nh-tone-pill nh-tone-neu">未觸發</span>'
        extra = f' <span class="nh-topic-pill">{escape(str(r["badge"]))}</span>' if r.get("badge") else ""
        cards.append(
            f'<article class="nh-ec-card cl-enter{dk}" style="animation-delay:{min(idx*35, 240)}ms">'
            f'<div class="nh-ec-head"><strong>{escape(str(r.get("name", "")))}</strong><span>{pill}{extra}</span></div>'
            f'<div class="nh-ec-focus">{escape(str(r.get("note", "")))}</div>'
            f'</article>'
        )
    return f'<div class="nh-ec-grid">{"".join(cards)}</div>'


# ============================================================================
# 3. 全市場上市條件選股器（market_screener_v1110）
# ============================================================================

def plotly_screener_quadrant_fig(df: pd.DataFrame, *, dark: bool = False):
    """全市場選股四象限氣泡圖：X=本益比(PE)、Y=殖利率(%)、顏色＝外資近 5 日買賣超（紅買綠賣）。"""
    import plotly.graph_objects as go

    if df is None or df.empty:
        return None
    sub = df.copy()
    sub["pe_n"] = pd.to_numeric(sub.get("本益比(PE)"), errors="coerce")
    sub["y_n"] = pd.to_numeric(sub.get("殖利率(%)"), errors="coerce")
    sub["f5_n"] = pd.to_numeric(sub.get("外資近5日(張)"), errors="coerce").fillna(0.0)
    sub = sub.dropna(subset=["pe_n", "y_n"]).head(80)
    if sub.empty:
        return None

    p = _pal(dark)
    cols = [p["up"] if v > 0 else (p["dn"] if v < 0 else p["teal"]) for v in sub["f5_n"]]
    max_abs = max(float(sub["f5_n"].abs().max()), 1.0)
    sizes = [10.0 + min(22.0, abs(v) / max_abs * 22.0) for v in sub["f5_n"]]
    labels = [f"{c} {n}" for c, n in zip(sub["代號"], sub["名稱"])]

    fig = go.Figure(
        go.Scatter(
            x=sub["pe_n"],
            y=sub["y_n"],
            mode="markers",
            text=labels,
            customdata=np.stack([sub["f5_n"], sub["外資連買(日)"].fillna(0)], axis=-1),
            marker=dict(size=sizes, color=cols, opacity=0.82, line=dict(width=1, color=p["bg"])),
            hovertemplate="<b>%{text}</b><br>本益比 PE: %{x:.1f}x<br>殖利率: %{y:.2f}%<br>外資5日: %{customdata[0]:+,.0f} 張 (連買 %{customdata[1]:.0f} 日)<extra></extra>",
        )
    )
    med_pe = float(sub["pe_n"].median())
    med_y = float(sub["y_n"].median())
    fig.add_vline(x=med_pe, line_dash="dot", line_color=p["grid"])
    fig.add_hline(y=med_y, line_dash="dot", line_color=p["grid"])
    _layout(fig, title="選股四象限氣泡圖（左上＝低PE＋高息黃金區｜紅泡＝外資買超・綠泡＝賣超）", height=330, dark=dark, x_suffix="x", y_suffix="%")
    fig.update_layout(xaxis=dict(title="本益比 (PE)", showgrid=True, gridcolor=p["grid"]), yaxis=dict(title="殖利率 (%)", showgrid=True, gridcolor=p["grid"]))
    return fig


def plotly_screener_foreign_top_fig(df: pd.DataFrame, *, dark: bool = False):
    """篩選結果中「外資近 5 日買超前 12 名」橫條圖。"""
    import plotly.graph_objects as go

    if df is None or df.empty or "外資近5日(張)" not in df.columns:
        return None
    sub = df.copy()
    sub["f5"] = pd.to_numeric(sub["外資近5日(張)"], errors="coerce")
    sub = sub.dropna(subset=["f5"]).sort_values("f5", ascending=False).head(12).iloc[::-1]
    if sub.empty:
        return None
    p = _pal(dark)
    vals = sub["f5"].tolist()
    names = [f"{c} {n}" for c, n in zip(sub["代號"], sub["名稱"])]
    fig = go.Figure(
        go.Bar(
            y=names,
            x=vals,
            orientation="h",
            marker_color=[p["up"] if v >= 0 else p["dn"] for v in vals],
            text=[f"{v:+,.0f}張" for v in vals],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>外資近 5 日: %{x:+,.0f} 張<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_width=1, line_color=p["grid"])
    _layout(fig, title="篩選標的：外資近 5 日淨買超排行（張）", height=325, dark=dark)
    fig.update_layout(
        showlegend=False,
        xaxis=dict(range=_pad_range(vals, min_pad=100.0), showgrid=True, gridcolor=p["grid"], automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


# ============================================================================
# 4. 量化三引擎（quant_enhancer — 全 5 分頁）
# ============================================================================

def plotly_dcf_heatmap_fig(sens_rows: list[dict[str, Any]], current_price: float | None = None, *, dark: bool = False):
    """Tab 1：DCF 3×3 WACC × 終端成長率合理價敏感度熱力圖。"""
    import plotly.graph_objects as go

    if not sens_rows:
        return None
    df = pd.DataFrame(sens_rows)
    if df.shape[1] < 2:
        return None
    row_labels = df.iloc[:, 0].astype(str).tolist()
    col_labels = list(df.columns[1:])
    z = df.iloc[:, 1:].apply(pd.to_numeric, errors="coerce").values
    if np.isnan(z).all():
        return None

    p = _pal(dark)
    txt = []
    for row in z:
        r_txt = []
        for v in row:
            if not math.isfinite(v):
                r_txt.append("—")
            elif current_price and current_price > 0:
                gap = (v / current_price - 1.0) * 100.0
                r_txt.append(f"{v:,.1f}<br>({gap:+.1f}%)")
            else:
                r_txt.append(f"{v:,.1f}")
        txt.append(r_txt)

    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=col_labels,
            y=row_labels,
            text=txt,
            texttemplate="%{text}",
            colorscale=[[0, p["dn"]], [0.5, p["sub"]], [1, p["up"]]],
            showscale=False,
            hovertemplate="WACC %{y} · 終端成長 %{x}<br>合理價: %{z:,.2f}<extra></extra>",
        )
    )
    _layout(fig, title="DCF 3×3 合理價敏感度熱力圖（紅＝相對現價空間大・綠＝保守）", height=250, dark=dark)
    fig.update_layout(yaxis=dict(autorange="reversed", showgrid=False, automargin=True), xaxis=dict(showgrid=False, automargin=True))
    return fig


def plotly_dcf_upside_fig(items: list[dict[str, Any]], *, dark: bool = False):
    """Tab 1：101 檔清單中已算出 DCF 之折溢價空間 Top 12 橫條圖。"""
    import plotly.graph_objects as go

    valid = [r for r in items if r.get("dcf_status") == "OK" and _num(r.get("upside_pct")) is not None]
    if not valid:
        return None
    valid.sort(key=lambda r: float(r["upside_pct"]), reverse=True)
    top = valid[:12][::-1]
    p = _pal(dark)
    vals = [float(r["upside_pct"]) for r in top]
    names = [f"{r.get('code')} {r.get('name')}" for r in top]
    fig = go.Figure(
        go.Bar(
            y=names,
            x=vals,
            orientation="h",
            marker_color=[p["up"] if v >= 0 else p["dn"] for v in vals],
            text=[f"{v:+.1f}%" for v in vals],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>DCF 潛在空間: %{x:+.1f}%<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_width=1, line_color=p["grid"])
    _layout(fig, title="DCF 估值折溢價空間 Top 12 排行（%）", height=325, dark=dark, x_suffix="%")
    fig.update_layout(
        showlegend=False,
        xaxis=dict(range=_pad_range(vals, min_pad=5.0), showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def plotly_canslim_top_fig(leaders: list[dict[str, Any]], *, dark: bool = False):
    """Tab 2：CANSLIM 動能領頭羊 Top 15 橫條圖（紅＝Stage 2 多頭排列）。"""
    import plotly.graph_objects as go

    if not leaders:
        return None
    top = leaders[:15][::-1]
    p = _pal(dark)
    names = [str(r["ticker"]) for r in top]
    scores = [float(r.get("canslim_score") or 0) for r in top]
    cols = [p["up"] if r.get("is_stage2") else p["teal"] for r in top]
    fig = go.Figure(
        go.Bar(
            y=names,
            x=scores,
            orientation="h",
            marker_color=cols,
            text=[f"{s:.0f}分 {'Stage2' if r.get('is_stage2') else ''}" for s, r in zip(scores, top)],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>CANSLIM: %{x:.0f} 分<extra></extra>",
        )
    )
    _layout(fig, title="CANSLIM 動能總分 Top 15（紅柱＝Stage 2 多頭排列）", height=365, dark=dark)
    fig.update_layout(
        showlegend=False,
        xaxis=dict(range=[0, max(126.0, max(scores, default=100.0) * 1.28)], showgrid=True, gridcolor=p["grid"], automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def plotly_macro_regime_ratios_fig(ratios: dict[str, Any], *, dark: bool = False):
    """Tab 3：跨資產 6 大 ETF 強弱比（20 日變動%）分歧橫條圖。"""
    import plotly.graph_objects as go

    pairs = [(k.replace("_", " "), _num(v)) for k, v in (ratios or {}).items() if _num(v) is not None]
    if not pairs:
        return None
    pairs.sort(key=lambda x: x[1])
    p = _pal(dark)
    vals = [x[1] for x in pairs]
    fig = go.Figure(
        go.Bar(
            y=[x[0] for x in pairs],
            x=vals,
            orientation="h",
            marker_color=[p["up"] if v >= 0 else p["dn"] for v in vals],
            text=[f"{v:+.2f}%" for v in vals],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x:+.2f}%<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_width=1, line_color=p["grid"])
    _layout(fig, title="跨資產宏觀體制：6 大 ETF 強弱比（20 日變動%）", height=265, dark=dark, x_suffix="%")
    fig.update_layout(
        showlegend=False,
        xaxis=dict(range=_pad_range(vals, min_pad=1.0), showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def turbulence_gauge_html(title: str, turb: dict[str, Any], *, dark: bool = False) -> str:
    """Tab 3：FinRL 市場亂流指數半圓儀表卡。"""
    from desk_ui.clarity import speedometer_svg

    dk = " cl-dark" if dark else ""
    if not turb or not turb.get("has_data"):
        return f'<div class="md-def-card{dk}"><b>{escape(title)}</b>：★待核對</div>'
    sc = float(turb["turbulence_score"])
    svg = speedometer_svg(min(sc, 3.0), 0.0, 3.0, label="亂流", dark=dark)
    tone = "nh-tone-risk" if sc >= 1.5 else ("nh-tone-warn" if sc >= 1.0 else "nh-tone-neu")
    return (
        f'<div class="md-def-card cl-enter{dk}">'
        f'<div class="nh-vix-wrap">'
        f'<div class="nh-vix-gauge">{svg}</div>'
        f'<div class="nh-vix-body">'
        f'<div class="md-def-top"><span class="md-def-lbl">{escape(title)}</span>'
        f'<span class="nh-tone-pill {tone}">{escape(str(turb.get("regime_label", "")))}</span></div>'
        f'<div class="md-def-val">{sc:.2f}</div>'
        f'<div class="md-def-note">近 5 日波動 {turb["annualized_vol_5d_pct"]:.1f}% ｜ 60 日基準 {turb["annualized_vol_60d_pct"]:.1f}%</div>'
        f'</div></div></div>'
    )


def circuit_breaker_bars_html(daily_pct: float, weekly_pct: float, monthly_pct: float, *, dark: bool = False) -> str:
    """Tab 4：帳戶回撤熔斷安全水位動態進度條（單日 -2% / 單週 -5% / 單月 -8%）。"""
    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    rows = [
        ("單日回撤警戒（上限 -2.0%）", daily_pct, 2.0),
        ("單週回撤警戒（上限 -5.0%）", weekly_pct, 5.0),
        ("單月回撤警戒（上限 -8.0%）", monthly_pct, 8.0),
    ]
    bars = []
    for lbl, val, lim in rows:
        used = max(0.0, -val) / lim * 100.0
        w = min(100.0, used)
        col = p["up"] if used >= 100 else (p["warn"] if used >= 60 else p["dn"])
        bars.append(
            f'<div style="margin:6px 0">'
            f'<div class="nh-tug-labels"><span>{lbl}</span><span>目前 <b>{val:+.1f}%</b>（已用額度 {used:.0f}%）</span></div>'
            f'<div class="cl-meter-track"><div class="cl-meter-fill" style="width:{max(w, 4.0):.1f}%;background:{col}"></div></div>'
            f'</div>'
        )
    return f'<div class="md-def-card cl-enter{dk}" style="margin:8px 0 12px">{"".join(bars)}</div>'


def plotly_atr_buffer_fig(atr_rows: list[dict[str, Any]], *, dark: bool = False):
    """Tab 4：核心指標股 14 日 ATR 波動佔比（%）互動橫條圖。"""
    import plotly.graph_objects as go

    if not atr_rows:
        return None
    p = _pal(dark)
    ordered = sorted(atr_rows, key=lambda r: float(r["ATR 波動佔比(%)"]))
    vals = [float(r["ATR 波動佔比(%)"]) for r in ordered]
    hi_x = max(vals, default=3.0) * 1.65
    fig = go.Figure(
        go.Bar(
            y=[r["標的代碼"] for r in ordered],
            x=vals,
            orientation="h",
            marker_color=[p["up"] if v >= 3.5 else p["teal"] for v in vals],
            text=[f"{v:.2f}% (下緣 {r['建議防插針警示下緣']})" for v, r in zip(vals, ordered)],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}<br>日均震幅 ATR%: %{x:.2f}%<extra></extra>",
        )
    )
    _layout(fig, title="核心股 14 日 ATR 波動強度對比（%・愈長波動愈劇烈）", height=245, dark=dark, x_suffix="%")
    fig.update_layout(
        showlegend=False,
        xaxis=dict(range=[0, hi_x], showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def plotly_is_oos_backtest_fig(bt_lab: dict[str, Any], *, dark: bool = False):
    """Tab 5：樣本內 (IS) vs 樣本外 (OOS) 累積報酬與最大回撤分組對比圖。"""
    import plotly.graph_objects as go

    if not bt_lab or not bt_lab.get("has_data"):
        return None
    p = _pal(dark)
    stages = ["樣本內 IS (60%)", "樣本外 OOS (40%)", "全期間 (2Y)"]
    keys = ["in_sample", "out_of_sample", "full_period"]
    rets = [float(bt_lab[k]["cum_ret_pct"]) for k in keys]
    mdds = [-abs(float(bt_lab[k]["max_drawdown_pct"])) for k in keys]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=stages, y=rets, name="累積淨報酬 (%)", marker_color=p["up"], text=[f"{v:+.1f}%" for v in rets], textposition="outside", cliponaxis=False))
    fig.add_trace(go.Bar(x=stages, y=mdds, name="最大回撤 MDD (%)", marker_color=p["dn"], text=[f"{v:.1f}%" for v in mdds], textposition="outside", cliponaxis=False))
    fig.add_hline(y=0, line_width=1, line_color=p["grid"])
    _layout(fig, title="IS vs OOS 報酬與最大回撤穩健度對比（%）", height=280, dark=dark, y_suffix="%", has_legend=True)
    fig.update_layout(
        barmode="group",
        yaxis=dict(range=_pad_range(rets + mdds, min_pad=5.0), showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True),
    )
    return fig


# ============================================================================
# 5. 交易員風控（tradermonty_suite — 全 5 分頁）
# ============================================================================

def top_risk_gauge_html(exp: dict[str, Any], *, dark: bool = False) -> str:
    """Tab 1：做頭風險分數動態半圓儀表（0～100）。"""
    from desk_ui.clarity import speedometer_svg

    dk = " cl-dark" if dark else ""
    sc = _num(exp.get("risk_score"))
    svg = speedometer_svg(sc if sc is not None else 50.0, 0.0, 100.0, label="做頭風險", dark=dark)
    sc_txt = f"{sc:.0f} / 100" if sc is not None else "★待核對"
    return (
        f'<section class="nh-pulse cl-enter{dk}" aria-label="做頭風險儀表">'
        f'<div class="nh-vix-wrap">'
        f'<div class="nh-vix-gauge">{svg}</div>'
        f'<div class="nh-vix-body">'
        f'<div class="nh-p-head"><span class="nh-p-title">🚦 曝險總教練：{escape(str(exp.get("light", "")))} — {escape(str(exp.get("posture", "")))}</span>'
        f'<span class="nh-topic-pill">風險分 {sc_txt}</span></div>'
        f'<div class="nh-p-summary">建議防禦現金水位：<b>{escape(str(exp.get("cash_band", "")))}</b> ｜ 台股跟進日：{escape(str(exp.get("tw_ftd", "")))}</div>'
        f'<div class="nh-p-foot">更新：{escape(str(exp.get("updated_at", "")))} · &lt;45 穩健・45–69 警戒・≥70 高防禦（啟發式指標，非機率）。</div>'
        f'</div></div></section>'
    )


def discipline_progress_html(checked_count: int, total: int = 6, *, dark: bool = False) -> str:
    """Tab 1：下單前 6 項紀律檢核完成進度條。"""
    dk = " cl-dark" if dark else ""
    p = _pal(dark)
    pct = max(0.0, min(100.0, checked_count / max(1, total) * 100.0))
    col = p["dn"] if checked_count == total else (p["warn"] if checked_count >= 4 else p["up"])
    return (
        f'<div class="md-def-card cl-enter{dk}" style="margin:6px 0 10px">'
        f'<div class="nh-tug-labels"><span>🛡️ 紀律閘門完成度</span><span><b>{checked_count} / {total}</b>（{pct:.0f}%）</span></div>'
        f'<div class="cl-meter-track" style="height:8px"><div class="cl-meter-fill" style="width:{max(pct, 4.0):.0f}%;background:{col}"></div></div>'
        f'</div>'
    )


def plotly_exit_ladder_fig(plan: dict[str, Any], *, dark: bool = False):
    """Tab 2：三階分批出場與防守價位尺（現價 vs 均線 vs ATR vs 主防守價）。"""
    import plotly.graph_objects as go

    if not plan or not plan.get("ok"):
        return None
    p = _pal(dark)
    px = float(plan["price"])
    levels = [
        ("最新現價", px, p["teal"]),
        ("10 日均線 (短線警戒)", float(plan["ma10"]), p["slate"]),
        ("20 日月線 (波段防線)", float(plan["ma20"]), p["warn"]),
        ("1.5×ATR 波動參考", float(plan["stop_15atr"]), p["warn"]),
        ("2.0×ATR 波動參考", float(plan["stop_20atr"]), p["dn"]),
    ]
    if _num(plan.get("main_stop")):
        levels.append(("★ 全站主防守價", float(plan["main_stop"]), p["up"]))
    levels.sort(key=lambda x: x[1])
    min_v = min(x[1] for x in levels)
    max_v = max(x[1] for x in levels)
    lo = min_v * 0.96
    hi = max_v + max((max_v - lo) * 0.42, max_v * 0.06)
    fig = go.Figure(
        go.Bar(
            y=[x[0] for x in levels],
            x=[x[1] for x in levels],
            orientation="h",
            marker_color=[x[2] for x in levels],
            text=[f"{x[1]:,.2f} ({(x[1]/px - 1)*100:+.1f}%)" for x in levels],
            textposition="outside",
            cliponaxis=False,
            hovertemplate="%{y}: %{x:,.2f}<extra></extra>",
        )
    )
    _layout(fig, title=f"{plan['symbol']} 三階出場與防守價位視覺尺", height=265, dark=dark)
    fig.update_layout(
        showlegend=False,
        xaxis=dict(range=[lo, hi], showgrid=True, gridcolor=p["grid"], automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def plotly_vol_compare_fig(vol20: float | None, vol60: float | None, target_vol: float, *, dark: bool = False):
    """Tab 3：實現波動率（20日 / 60日）vs 目標波動上限對比圖。"""
    import plotly.graph_objects as go

    if vol20 is None and vol60 is None:
        return None
    p = _pal(dark)
    xs, ys, cs = [], [], []
    if vol20 is not None:
        xs.append("20 日年化波動")
        ys.append(vol20)
        cs.append(p["up"] if vol20 > target_vol else p["dn"])
    if vol60 is not None:
        xs.append("60 日年化波動")
        ys.append(vol60)
        cs.append(p["up"] if vol60 > target_vol else p["teal"])
    xs.append("目標波動上限")
    ys.append(target_vol)
    cs.append(p["warn"])
    fig = go.Figure(go.Bar(x=xs, y=ys, marker_color=cs, text=[f"{v:.1f}%" for v in ys], textposition="outside", cliponaxis=False))
    fig.add_hline(y=target_vol, line_dash="dash", line_color=p["warn"])
    _layout(fig, title="個股實現波動率 vs 目標波動上限（%）", height=245, dark=dark, y_suffix="%")
    fig.update_layout(showlegend=False, yaxis=dict(range=[0, max(ys, default=10.0) * 1.25], showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True))
    return fig


def plotly_dividend_rank_fig(div_df: pd.DataFrame, *, dark: bool = False):
    """Tab 5：高股息與低波動防禦領息榜 Top 12 互動橫條圖。"""
    import plotly.graph_objects as go

    if div_df is None or div_df.empty:
        return None
    score_col = next((c for c in div_df.columns if "分數" in c or "總分" in c), None)
    name_col = next((c for c in div_df.columns if "標的" in c or "名稱" in c or "代碼" in c), None)
    if not score_col or not name_col:
        return None
    sub = div_df.copy()
    sub["_sc"] = pd.to_numeric(sub[score_col], errors="coerce")
    sub = sub.dropna(subset=["_sc"]).sort_values("_sc", ascending=False).head(12).iloc[::-1]
    if sub.empty:
        return None
    p = _pal(dark)
    fig = go.Figure(
        go.Bar(
            y=sub[name_col].astype(str).tolist(),
            x=sub["_sc"].tolist(),
            orientation="h",
            marker_color=p["teal"],
            text=[f"{v:.0f}分" for v in sub["_sc"]],
            textposition="outside",
            cliponaxis=False,
        )
    )
    _layout(fig, title="高息防禦領息榜 Top 12 評分對比", height=325, dark=dark)
    fig.update_layout(
        showlegend=False,
        xaxis=dict(range=[0, 118], showgrid=True, gridcolor=p["grid"], automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


# ============================================================================
# 6. AI 研究員總部（ai_research_agents — 投組與交易日誌視覺化）
# ============================================================================

def plotly_portfolio_donut_fig(stress_res: dict[str, Any], *, dark: bool = False):
    """Tab 1：投資組合資產配置甜甜圈圖（持股＋現金比例）。"""
    import plotly.graph_objects as go

    if not stress_res or not stress_res.get("has_data"):
        return None
    p = _pal(dark)
    labels, values = [], []
    for h in stress_res.get("holdings_breakdown", []):
        v = _num(h.get("value_ntd"))
        if v and v > 0:
            labels.append(str(h.get("name") or h.get("symbol") or "持股"))
            values.append(v)
    cash_v = _num(stress_res.get("cash_ntd"))
    if cash_v and cash_v > 0:
        labels.append("防禦現金 (NTD)")
        values.append(cash_v)
    if not values:
        return None
    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.52,
            textinfo="label+percent",
            hovertemplate="%{label}<br>約當 NT$%{value:,.0f} (%{percent})<extra></extra>",
        )
    )
    _layout(fig, title="投資組合市值與現金配置比例", height=270, dark=dark)
    fig.update_layout(showlegend=False)
    return fig


def plotly_stress_impact_fig(stress_res: dict[str, Any], *, dark: bool = False):
    """Tab 1：大盤下跌 -20% 時，各單一持股預估損益衝擊橫條圖。"""
    import plotly.graph_objects as go

    holdings = (stress_res or {}).get("holdings_breakdown") or []
    rows = []
    for h in holdings:
        v = _num(h.get("value_ntd"))
        beta = _num(h.get("beta")) or 1.0
        if v and v > 0:
            loss = -v * 0.20 * beta
            rows.append((str(h.get("name") or h.get("symbol")), loss))
    if not rows:
        return None
    rows.sort(key=lambda x: x[1])
    p = _pal(dark)
    vals = [r[1] for r in rows]
    min_loss = min(vals, default=-1000.0)
    fig = go.Figure(
        go.Bar(
            y=[r[0] for r in rows],
            x=vals,
            orientation="h",
            marker_color=p["dn"],
            text=[f"NT${r[1]:,.0f}" for r in rows],
            textposition="outside",
            cliponaxis=False,
        )
    )
    _layout(fig, title="大盤 -20% 壓力測試：各持股預估衝擊（Beta 加權）", height=275, dark=dark)
    fig.update_layout(
        showlegend=False,
        xaxis=dict(range=[min_loss * 1.42, max(0.0, abs(min_loss) * 0.06)], showgrid=True, gridcolor=p["grid"], automargin=True),
        yaxis=dict(showgrid=False, automargin=True),
    )
    return fig


def plotly_journal_pnl_fig(journal_df: pd.DataFrame, *, dark: bool = False):
    """Tab 2：交易日誌逐筆損益（紅賺綠賠）＋ 累計損益走勢折線圖。"""
    import plotly.graph_objects as go

    if journal_df is None or journal_df.empty or "淨損益(元)" not in journal_df.columns:
        return None
    pnls = pd.to_numeric(journal_df["淨損益(元)"], errors="coerce").dropna()
    if pnls.empty:
        return None
    p = _pal(dark)
    labels = [f"#{i+1} {journal_df.iloc[idx].get('標的代碼', '')}" for i, idx in enumerate(pnls.index)]
    vals = pnls.tolist()
    cum = pnls.cumsum().tolist()
    fig = go.Figure()
    fig.add_trace(go.Bar(x=labels, y=vals, name="單筆淨損益", marker_color=[p["up"] if v >= 0 else p["dn"] for v in vals]))
    fig.add_trace(go.Scatter(x=labels, y=cum, name="累計損益", mode="lines+markers", line=dict(color=p["teal"], width=2.4)))
    fig.add_hline(y=0, line_width=1, line_color=p["grid"])
    _layout(fig, title="交易日誌復盤：逐筆損益與累計曲線（NT$）", height=285, dark=dark, has_legend=True)
    return fig


# ============================================================================
# 7. 次日漲跌預報（next_day_forecast）
# ============================================================================

def plotly_next_day_bell_fig(mu: float, sigma: float, ci68: tuple[float, float], *, dark: bool = False):
    """常態機率鐘形分布圖：紅＝收漲機率區間、綠＝下跌機率區間、垂直虛線＝μ 與 68% CI。"""
    import plotly.graph_objects as go

    if sigma is None or sigma <= 1e-6:
        return None
    p = _pal(dark)
    mu_p = mu * 100.0
    sig_p = sigma * 100.0
    xs = np.linspace(mu_p - 3.2 * sig_p, mu_p + 3.2 * sig_p, 160)
    ys = np.exp(-0.5 * ((xs - mu_p) / sig_p) ** 2) / (sig_p * math.sqrt(2.0 * math.pi))

    x_dn, y_dn = xs[xs <= 0], ys[xs <= 0]
    x_up, y_up = xs[xs >= 0], ys[xs >= 0]

    fig = go.Figure()
    if len(x_dn):
        fig.add_trace(go.Scatter(x=x_dn, y=y_dn, name="收跌區間", mode="lines", line=dict(color=p["dn"], width=2), fill="tozeroy", fillcolor=p["dn_fill"]))
    if len(x_up):
        fig.add_trace(go.Scatter(x=x_up, y=y_up, name="收漲區間", mode="lines", line=dict(color=p["up"], width=2), fill="tozeroy", fillcolor=p["up_fill"]))
    fig.add_vline(x=0, line_width=1.2, line_color=p["ink"])
    fig.add_vline(x=mu_p, line_width=1.8, line_dash="dash", line_color=p["teal"], annotation_text=f"預期 μ {mu_p:+.2f}%")
    fig.add_vrect(x0=ci68[0] * 100.0, x1=ci68[1] * 100.0, fillcolor=p["teal_fill"], line_width=0)
    _layout(fig, title="下一個交易日漲跌幅機率分布（陰影＝68% 信心區間）", height=255, dark=dark, x_suffix="%", has_legend=True)
    fig.update_layout(yaxis=dict(showticklabels=False, showgrid=False), xaxis=dict(showgrid=True, gridcolor=p["grid"], ticksuffix="%", automargin=True))
    return fig


# ============================================================================
# 8. 模擬盤監控（sim_monitor_panel）與 9. 籌碼分價量（chip_views）
# ============================================================================

def plotly_sim_equity_fig(df_rounds: pd.DataFrame, pnl_col: str, *, dark: bool = False):
    """模擬盤歷史已平倉累計損益曲線（Equity Curve）與單局柱狀圖。"""
    import plotly.graph_objects as go

    if df_rounds is None or df_rounds.empty or pnl_col not in df_rounds.columns:
        return None
    sub = df_rounds.copy()
    sub["_v"] = pd.to_numeric(sub[pnl_col], errors="coerce")
    sub = sub.dropna(subset=["_v"]).tail(40)
    if sub.empty:
        return None
    p = _pal(dark)
    x_lbl = sub["day"].astype(str).tolist() if "day" in sub.columns else [f"第{i+1}局" for i in range(len(sub))]
    vals = sub["_v"].tolist()
    cum = sub["_v"].cumsum().tolist()
    fig = go.Figure()
    fig.add_trace(go.Bar(x=x_lbl, y=vals, name="單局淨損益", marker_color=[p["up"] if v >= 0 else p["dn"] for v in vals], opacity=0.65))
    fig.add_trace(go.Scatter(x=x_lbl, y=cum, name="累計淨損益", mode="lines+markers", line=dict(color=p["teal"], width=2.5)))
    fig.add_hline(y=0, line_width=1, line_color=p["grid"])
    _layout(fig, title="模擬盤累計損益曲線（最近 40 局・NT$）", height=275, dark=dark, has_legend=True)
    return fig


def plotly_volume_profile_fig(frame: pd.DataFrame, *, dark: bool = False):
    """籌碼研究分價量互動橫向柱狀圖（標記最大量能密集價 POC）。"""
    import plotly.graph_objects as go

    if frame is None or frame.empty or "成交價" not in frame or "成交股數" not in frame:
        return None
    p = _pal(dark)
    prices = frame["成交價"].astype(str).tolist()
    vols = pd.to_numeric(frame["成交股數"], errors="coerce").fillna(0.0).tolist()
    max_v = max(vols) if vols else 0.0
    cols = [p["up"] if (v == max_v and max_v > 0) else p["teal"] for v in vols]
    fig = go.Figure(
        go.Bar(
            y=prices,
            x=vols,
            orientation="h",
            marker_color=cols,
            hovertemplate="成交價 %{y}<br>成交股數: %{x:,.0f}<extra></extra>",
        )
    )
    _layout(fig, title="分價量分布圖（紅柱＝最大量能密集價 POC）", height=320, dark=dark)
    fig.update_layout(showlegend=False, xaxis=dict(showgrid=True, gridcolor=p["grid"], automargin=True), yaxis=dict(showgrid=False, title="成交價", automargin=True))
    return fig
