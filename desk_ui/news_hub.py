"""V11.12.0 R13.6 — 即時外電與法說會情報視覺化引擎 ＋ 動態 Plotly 均線／匯率圖表。

設計原則：
- 3 秒掃描：把 12 則文字標題彙整成「即時新聞脈動總覽（偏多／中性／警戒比例條 ＋ 主題分布條）」。
- 視覺化與動態化：卡片依序淡入（stagger）、2 小時內即時快訊帶動態呼吸點、每則新聞附一句話白話連動解讀。
- 誠實透明：偏多／警戒標籤僅為「標題關鍵字速覽分類」，絕非買賣建議；缺資料一律標 ★待核對。
- 嚴守台股紅漲（#C8233F / #F26B7E）綠跌（#047857 / #36C999）與 prefers-reduced-motion 無障礙保護。
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import escape
import math
import re
from typing import Any

import pandas as pd

REFRESH_REVISION = "11120-r151"

_TOPIC_RULES: tuple[tuple[str, str, str], ...] = (
    ("AI・半導體", r"台積電|TSM|輝達|NVDA|NVIDIA|費半|半導體|ASML|AI|伺服器|CoWoS|HBM|美光|博通|AMD|晶片|聯發科|鴻海|廣達|緯創", "連動半導體與 AI 供應鏈情緒，留意次日電子權值開盤跳空。"),
    ("總經・利率", r"聯準會|Fed|CPI|PCE|降息|升息|美債|殖利率|非農|通膨|鮑爾|央行|關稅|匯率|日圓|台幣|國安基金", "影響美債殖利率與外資匯率流向，建議同步核對 VIX 水位。"),
    ("法說・財報", r"法說|財報|營收|EPS|毛利率|展望|配息|股利|除息|財測|業績|獲利", "公司基本面與財測指引焦點，法說前後短線波動常放大。"),
    ("台股・籌碼", r"台股|加權|外資|投信|台指期|融資|官股|ETF|櫃買|買超|賣超|限空", "反映台股本土資金與法人籌碼動向，搭配大盤主防守價觀察。"),
    ("美股・國際", r"美股|那斯達克|標普|道瓊|華爾街|特斯拉|蘋果|微軟|Google|Meta|亞馬遜|油價|黃金|地緣", "影響隔夜美股收盤表現與次日亞股開盤風險偏好。"),
)

_BULL_RE = re.compile(
    r"大漲|飆漲|創高|新高|亮眼|優於預期|上修|強勁|買超|回流|反彈|翻紅|突破|利多|擴產|滿載|受惠|降息預期|看旺|激勵|成長|增溫|走揚|收紅"
)
_RISK_RE = re.compile(
    r"大跌|重挫|暴跌|下修|不如預期|賣超|提款|承壓|走弱|警戒|恐慌|升息|通膨升溫|關稅|制裁|裁員|利空|跌破|翻黑|跳水|衰退|緊縮|砍單|虧損|警示|震盪加劇"
)


def parse_freshness(pub_rfc: str, pub_fallback: str = "", now: datetime | None = None) -> tuple[str, bool]:
    """將 RSS pubDate 轉成直覺的相對時間（剛剛／X 分鐘前／X 小時前）與是否屬 2 小時內即時快訊。"""
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if pub_rfc:
        try:
            dt = parsedate_to_datetime(pub_rfc)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt_utc = dt.astimezone(timezone.utc)
            diff_sec = (now_utc - dt_utc).total_seconds()
            if -300 <= diff_sec < 180:
                return "剛剛", True
            if 0 <= diff_sec < 3600:
                return f"{max(1, int(diff_sec // 60))} 分鐘前", True
            if 0 <= diff_sec < 7200:
                return f"{int(diff_sec // 3600)} 小時前", True
            if 0 <= diff_sec < 86400:
                return f"{int(diff_sec // 3600)} 小時前", False
            if 0 <= diff_sec < 172800:
                return "昨日", False
            return dt_utc.strftime("%m/%d"), False
        except Exception:
            pass
    clean = str(pub_fallback or "").strip()
    return (clean[:16] if clean else "即時"), False


def classify_article(article: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """依標題與時間產生白話分類標籤、情緒傾向與一句話市場連動解讀（不竄改原標題）。"""
    title = str(article.get("title") or "無標題")
    source = str(article.get("source") or article.get("publisher") or "外電快訊")
    link = str(article.get("link") or "#")
    pub_rfc = str(article.get("published_rfc") or "")
    pub_fallback = str(article.get("pub_date") or article.get("time") or "")

    fresh_label, is_hot = parse_freshness(pub_rfc, pub_fallback, now=now)

    topic, impact_hint = "市場快訊", "追蹤即時消息變化，操作仍以各股主結論與主防守價為準。"
    for t_name, pattern, hint in _TOPIC_RULES:
        if re.search(pattern, title, flags=re.IGNORECASE):
            topic, impact_hint = t_name, hint
            break

    has_bull = bool(_BULL_RE.search(title))
    has_risk = bool(_RISK_RE.search(title))
    if has_bull and not has_risk:
        tone, tone_label = "bull", "偏多焦點"
    elif has_risk and not has_bull:
        tone, tone_label = "risk", "警戒留意"
    elif has_bull and has_risk:
        tone, tone_label = "mixed", "多空交錯"
    else:
        tone, tone_label = "neutral", "中性追蹤"

    return {
        "title": title,
        "source": source,
        "link": link,
        "fresh": fresh_label,
        "is_hot": is_hot,
        "topic": topic,
        "tone": tone,
        "tone_label": tone_label,
        "impact_hint": impact_hint,
        "raw_date": pub_fallback or fresh_label,
    }


def news_pulse_html(
    articles: list[dict[str, Any]],
    channel_label: str = "",
    *,
    dark: bool = False,
    now: datetime | None = None,
) -> str:
    """3 秒外電脈動總覽卡：總則數、2 小時即時數、紅／灰／綠情緒拔河條與前三大熱門主題分布條。"""
    dk = " cl-dark" if dark else ""
    if not articles:
        return (
            f'<section class="nh-pulse cl-enter{dk}" aria-label="外電脈動總覽">'
            f'<div class="nh-p-title">即時外電總覽：<b>★待核對</b>（目前暫無新聞回傳）</div>'
            f'<div class="nh-p-sub">請稍候點擊「刷新外電」或切換其他情報頻道。</div></section>'
        )

    enriched = [classify_article(a, now=now) for a in articles]
    total = len(enriched)
    hot_cnt = sum(1 for x in enriched if x["is_hot"])
    bull_cnt = sum(1 for x in enriched if x["tone"] == "bull")
    risk_cnt = sum(1 for x in enriched if x["tone"] == "risk")
    neu_cnt = total - bull_cnt - risk_cnt

    bull_w = bull_cnt / total * 100.0
    neu_w = neu_cnt / total * 100.0
    risk_w = risk_cnt / total * 100.0

    # 前三大主題分布
    topic_counts: dict[str, int] = {}
    for x in enriched:
        topic_counts[x["topic"]] = topic_counts.get(x["topic"], 0) + 1
    top_topics = sorted(topic_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    top_max = max((c for _, c in top_topics), default=1)

    if bull_cnt > risk_cnt + 1:
        summary_line = "本頻道標題偏多訊號較多，留意領漲族群延續性，切忌開盤追高。"
    elif risk_cnt > bull_cnt + 1:
        summary_line = "本頻道警戒訊息偏多，建議優先核對持股主防守價與現金比例。"
    else:
        summary_line = "本頻道多空訊息均衡，聚焦法說展望與個股技術位階即可。"

    up = "#F26B7E" if dark else "#C8233F"
    dn = "#36C999" if dark else "#047857"
    neu = "#64748B" if dark else "#94A3B8"
    teal = "#56B4C6" if dark else "#0F5C6E"

    topic_rows = "".join(
        f'<div class="nh-t-row">'
        f'<span class="nh-t-name">{escape(t)}</span>'
        f'<div class="cl-meter-track"><div class="cl-meter-fill" style="width:{c / top_max * 100:.0f}%;background:{teal}"></div></div>'
        f'<span class="nh-t-cnt">{c} 則</span></div>'
        for t, c in top_topics
    )

    hot_pill = (
        f'<span class="nh-hot-pill"><span class="cl-live-dot" aria-hidden="true"></span>2 小時內即時 {hot_cnt} 則</span>'
        if hot_cnt > 0
        else f'<span class="nh-src-pill">共 {total} 則快訊</span>'
    )
    ch_txt = f" · {escape(channel_label)}" if channel_label else ""

    return (
        f'<section class="nh-pulse cl-enter{dk}" aria-label="即時外電 3 秒脈動總覽">'
        f'<div class="nh-p-grid">'
        f'<div class="nh-p-left">'
        f'<div class="nh-p-head"><span class="nh-p-title">3 秒外電情緒與主題總覽{ch_txt}</span>{hot_pill}</div>'
        f'<div class="nh-p-summary">{escape(summary_line)}</div>'
        f'<div class="nh-tug-labels">'
        f'<span style="color:{up};font-weight:700">偏多焦點 {bull_cnt}</span>'
        f'<span>中性／交錯 {neu_cnt}</span>'
        f'<span style="color:{dn};font-weight:700">警戒留意 {risk_cnt}</span></div>'
        f'<div class="nh-tug-bar" role="img" aria-label="偏多 {bull_cnt} 則、中性 {neu_cnt} 則、警戒 {risk_cnt} 則">'
        + (f'<i class="cl-meter-fill" style="width:{bull_w:.1f}%;background:{up}"></i>' if bull_cnt else "")
        + (f'<i class="cl-meter-fill" style="width:{neu_w:.1f}%;background:{neu}"></i>' if neu_cnt else "")
        + (f'<i class="cl-meter-fill" style="width:{risk_w:.1f}%;background:{dn}"></i>' if risk_cnt else "")
        + f'</div><div class="nh-p-foot">標題關鍵字速覽分類（紅偏多・綠警戒），輔助快速掃描，非買賣建議。</div></div>'
        f'<div class="nh-p-right"><div class="nh-r-title">熱門焦點主題分布</div>{topic_rows}</div>'
        f'</div></section>'
    )


def news_card_html(
    article: dict[str, Any],
    idx: int = 0,
    *,
    dark: bool = False,
    now: datetime | None = None,
) -> str:
    """單則視覺化即時外電卡片：動態進場 stagger、即時呼吸點、主題＋情緒膠囊、一句白話連動提示。"""
    c = classify_article(article, now=now)
    dk = " cl-dark" if dark else ""
    delay = min(idx * 45, 360)

    tone_cls = {
        "bull": "nh-tone-bull",
        "risk": "nh-tone-risk",
        "mixed": "nh-tone-warn",
        "neutral": "nh-tone-neu",
    }[c["tone"]]

    fresh_html = (
        f'<span class="nh-hot-pill"><span class="cl-live-dot" aria-hidden="true"></span>{escape(c["fresh"])}</span>'
        if c["is_hot"]
        else f'<span class="nh-time-pill">{escape(c["fresh"])}</span>'
    )
    safe_link = c["link"] if c["link"].startswith(("http://", "https://")) else "#"

    return (
        f'<article class="nh-card cl-enter{dk}" style="animation-delay:{delay}ms">'
        f'<div class="nh-meta">'
        f'{fresh_html}'
        f'<span class="nh-topic-pill">{escape(c["topic"])}</span>'
        f'<span class="nh-tone-pill {tone_cls}">{escape(c["tone_label"])}</span>'
        f'<span class="nh-source">{escape(c["source"])}</span>'
        f'</div>'
        f'<a class="nh-title" href="{escape(safe_link)}" target="_blank" rel="noopener noreferrer">{escape(c["title"])}</a>'
        f'<div class="nh-hint"><b>白話連動：</b>{escape(c["impact_hint"])}</div>'
        f'</article>'
    )


def earnings_timeline_html(calls: list[dict[str, Any]], *, dark: bool = False) -> str:
    """台股指標龍頭法說會視覺化時間軸卡片網格。"""
    dk = " cl-dark" if dark else ""
    if not calls:
        return f'<div class="nh-pulse{dk}">目前暫無已登錄法說會時程（★待核對）。</div>'
    cards = []
    for i, call in enumerate(calls):
        delay = min(i * 55, 330)
        comp = escape(str(call.get("公司") or ""))
        imp = str(call.get("重要性") or "")
        period = escape(str(call.get("期間") or "待公布"))
        focus = escape(str(call.get("重點觀測") or ""))
        is_top = "極高" in imp or "最高" in imp or "風向球" in imp
        imp_cls = "nh-tone-bull" if is_top else "nh-tone-warn"
        cards.append(
            f'<div class="nh-ec-card cl-enter{dk}" style="animation-delay:{delay}ms">'
            f'<div class="nh-ec-head"><b>{comp}</b>'
            f'<span class="nh-tone-pill {imp_cls}">{escape(imp)}</span></div>'
            f'<div class="nh-ec-period">常態期間：{period}</div>'
            f'<div class="nh-ec-focus"><b>核心看點：</b>{focus}</div></div>'
        )
    return f'<div class="nh-ec-grid" role="region" aria-label="台股龍頭法說會時程">{"".join(cards)}</div>'


def vix_visual_panel_html(
    vix_info: dict[str, Any] | None,
    vix_day: str = "",
    vix_late: bool = False,
    *,
    dark: bool = False,
) -> str:
    """外匯與 VIX 頁專用：動態半圓 VIX 儀表 ＋ 252 日歷史百分位視覺條 ＋ 白話解讀。"""
    from desk_ui.clarity import speedometer_svg

    dk = " cl-dark" if dark else ""
    if not vix_info or not vix_info.get("has_data"):
        return (
            f'<section class="nh-pulse cl-enter{dk}" aria-label="VIX 恐慌溫度計">'
            f'<div class="nh-p-title">VIX 恐慌溫度計：<b>★待核對</b></div>'
            f'<div class="nh-p-sub">目前暫時無法取得 ^VIX 歷史行情數據，絕不代入預設數值。</div></section>'
        )

    px = float(vix_info["vix_price"])
    pct = max(0.0, min(100.0, float(vix_info["vix_pct"])))
    ma20 = float(vix_info["vix_ma20"])
    status = str(vix_info.get("status") or "")

    if px >= 25 or pct > 80:
        tone_cls, plain = "nh-tone-risk", "恐慌位階偏高，市場劇烈震盪，建議提高現金緩衝、嚴守防守價。"
        bar_col = "#F26B7E" if dark else "#C8233F"
    elif px >= 20 or pct > 60:
        tone_cls, plain = "nh-tone-warn", "市場進入警戒區間，操作放慢腳步、逢拉回再分批不追價。"
        bar_col = "#E8A849" if dark else "#B45309"
    else:
        tone_cls, plain = "nh-tone-neu", "VIX 處於平靜健康區間（<20），沒有系統性恐慌賣壓。"
        bar_col = "#36C999" if dark else "#047857"

    svg = speedometer_svg(px, 10.0, 40.0, label="VIX", dark=dark)
    late_txt = "（資料源尚未更新最近收盤，以上數值★待核對）" if vix_late else ""

    return (
        f'<section class="nh-pulse cl-enter{dk}" aria-label="VIX 恐慌溫度計與 252 日歷史百分位">'
        f'<div class="nh-vix-wrap">'
        f'<div class="nh-vix-gauge">{svg}</div>'
        f'<div class="nh-vix-body">'
        f'<div class="nh-p-head"><span class="nh-p-title">VIX 市場恐慌溫度計　<b style="font-family:\'JetBrains Mono\',monospace">{px:.2f}</b></span>'
        f'<span class="nh-tone-pill {tone_cls}">{escape(status)}</span></div>'
        f'<div class="nh-p-summary">{escape(plain)}</div>'
        f'<div class="nh-tug-labels"><span>252 日歷史百分位 <b>{pct:.1f}%</b></span>'
        f'<span>20 日均價 MA20：<b>{ma20:.2f}</b></span></div>'
        f'<div class="cl-meter-track"><div class="cl-meter-fill" style="width:{pct:.1f}%;background:{bar_col}"></div></div>'
        f'<div class="nh-p-foot">VIX 收盤日：{escape(vix_day)}{escape(late_txt)} · 20 以下穩健・20–25 警戒・25 以上高防禦。</div>'
        f'</div></div></section>'
    )


def plotly_ma_chart_fig(
    df: pd.DataFrame,
    cols: list[str],
    *,
    title: str = "",
    y_suffix: str = "",
    dark: bool = False,
):
    """將傳統靜態 st.line_chart 升級為互動式 Plotly 動態均線圖（支援滑鼠十字線、亮暗主題與等寬數字）。"""
    import plotly.graph_objects as go

    if df is None or df.empty:
        return None
    use_cols = [c for c in cols if c in df.columns]
    if not use_cols:
        return None
    sub = df[use_cols].dropna(how="all").tail(60)
    if sub.empty:
        return None

    palette = {
        "Close": ("#F26B7E" if dark else "#C8233F", 2.6, "solid", "收盤價"),
        "MA5": ("#56B4C6" if dark else "#0F5C6E", 1.5, "solid", "5日線 MA5"),
        "MA20": ("#E8A849" if dark else "#B45309", 1.9, "dash", "月線 MA20"),
        "MA60": ("#9AA5B4" if dark else "#4A5460", 1.5, "dot", "季線 MA60"),
    }
    bg = "#151B23" if dark else "#FFFFFF"
    grid = "#252F3D" if dark else "#EEF0F3"
    ink = "#F0F3F6" if dark else "#14171A"
    fill = "rgba(242,107,126,0.10)" if dark else "rgba(200,35,63,0.07)"

    x_vals = [pd.Timestamp(i).strftime("%m/%d") if hasattr(i, "strftime") else str(i) for i in sub.index]
    fig = go.Figure()
    for col in use_cols:
        color, width, dash, label = palette.get(col, ("#56B4C6" if dark else "#0F5C6E", 1.6, "solid", col))
        s = pd.to_numeric(sub[col], errors="coerce")
        fig.add_trace(
            go.Scatter(
                x=x_vals,
                y=s,
                name=label,
                mode="lines",
                line=dict(color=color, width=width, dash=dash),
                fill="tozeroy" if col == "Close" else None,
                fillcolor=fill if col == "Close" else None,
                hovertemplate=f"{label}: %{{y:,.2f}}{y_suffix}<extra></extra>",
            )
        )

    fig.update_layout(
        title=dict(text=title, font=dict(size=14, color=ink)) if title else None,
        height=320,
        margin=dict(l=8, r=14, t=34 if title else 12, b=10),
        paper_bgcolor=bg,
        plot_bgcolor=bg,
        font=dict(color=ink, family="JetBrains Mono, monospace", size=12),
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="left", x=0),
        xaxis=dict(showgrid=False, nticks=8, linecolor=grid),
        yaxis=dict(showgrid=True, gridcolor=grid, side="right", ticksuffix=y_suffix),
    )
    return fig
