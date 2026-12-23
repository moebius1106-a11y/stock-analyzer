"""V11.4 全球跨市場五維度週報雷達 × 資金流向 × 事件日曆 × 關鍵防守位監控模組（單檔扁平架構）.

核心功能（模組 39 & 40）：
1. 本週結構與單日集中度診斷：自動計算 S&P 500 近 5 日漲跌分布與「最大單日衝擊比重」，區分事件催化急殺 vs 全面陰跌。
2. 升息 × 長債殖利率 × 油價背離偵測：交叉判讀聯準會政策利率（4.00%–4.25%）與 10Y 殖利率、WTI/布蘭特原油之背離訊號。
3. 跨資產資金避險流向矩陣：即時追蹤美元指數連漲週數、美債價格、日圓（161.4 平倉警戒）、黃金與 BTC 流動性。
4. 下週關鍵事件倒數與兩大全球防線監控：追蹤 12/16 美零售、12/17 台/英/歐央行、12/18 日本央行（BOJ），
   並即時監控標普 500（7,000 / 7,037 修正線）與 BTC（46,000 / 46,400）守位狀態及 12/11 基準收盤對照表。
5. 自動轉譯為台股防禦燈號與操作紀律（零做空、零槓桿、現股零股 ROD 限價、防禦現金 25%–40%）。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import math
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

TAIPEI_TZ = timezone(timedelta(hours=8))

# 2026/12/11 全球跨市場週收盤基準對照表（供下週即時對照變化）
WEEKLY_BASELINE_DATE = "2026/12/11"
WEEKLY_BASELINE_TABLE: list[dict[str, Any]] = [
    {"key": "SPX", "name": "標普 500", "symbol": "^GSPC", "base": 7066.0, "unit": "", "fmt": ",.1f", "key_level": 7000.0, "note": "7,000 關鍵防線 / 7,037 (-10%修正線)"},
    {"key": "SOX", "name": "費城半導體", "symbol": "^SOX", "base": 9168.0, "unit": "", "fmt": ",.1f", "key_level": None, "note": "台股 AI／半導體領先風向"},
    {"key": "VIX", "name": "恐慌指數 VIX", "symbol": "^VIX", "base": 23.30, "unit": "", "fmt": ".2f", "key_level": 25.0, "note": ">=25 進入高警戒防禦區"},
    {"key": "TNX", "name": "10 年美債殖利率", "symbol": "^TNX", "base": 4.88, "unit": "%", "fmt": ".2f", "key_level": 5.00, "note": "由 5.0% 回落至 4.88%（債價反彈）"},
    {"key": "DXY", "name": "美元指數 DXY", "symbol": "DX-Y.NYB", "base": 105.50, "unit": "", "fmt": ".2f", "key_level": 105.0, "note": "連漲 7 週（資金避險核心去處）"},
    {"key": "JPY", "name": "美元兌日圓", "symbol": "JPY=X", "base": 161.40, "unit": "", "fmt": ".2f", "key_level": 160.0, "note": "留意 12/18 日銀決議與平倉賣壓"},
    {"key": "GOLD", "name": "黃金期貨", "symbol": "GC=F", "base": 3744.0, "unit": "$", "fmt": ",.1f", "key_level": None, "note": "本週隨流動性回檔（12月期金 -0.95%）"},
    {"key": "WTI", "name": "WTI 原油", "symbol": "CL=F", "base": 77.20, "unit": "$", "fmt": ".2f", "key_level": 75.0, "note": "週五單日重挫近 6%，創 8 月來新低"},
    {"key": "BTC", "name": "比特幣 BTC", "symbol": "BTC-USD", "base": 46600.0, "unit": "$", "fmt": ",.0f", "key_level": 46000.0, "note": "46,000 關卡 / 46,400 (連10週黑K警戒)"},
]

# 下週關鍵宏觀事件時程表（台灣時間）
UPCOMING_MACRO_EVENTS: list[dict[str, str]] = [
    {
        "dt": "2026-12-16 21:30",
        "label": "12/16 (三) 21:30",
        "event": "🇺🇸 美國零售銷售數據",
        "impact": "高",
        "watch": "檢驗升息後美國消費動能；若轉弱恐加深債市衰退定價，若強勁則壓抑降息預期。",
    },
    {
        "dt": "2026-12-17 16:00",
        "label": "12/17 (四)",
        "event": "🇹🇼 台灣 / 🇬🇧 英國 / 🇪🇺 歐洲央行利率決議",
        "impact": "極高",
        "watch": "超級央行日：關注台灣央行匯率與房市管制態度，以及歐英央行與美利差變化。",
    },
    {
        "dt": "2026-12-18 11:00",
        "label": "12/18 (五)",
        "event": "🇯🇵 日本央行 (BOJ) 利率決議",
        "impact": "極高",
        "watch": "現行 1.25%，市場預期升至 1.50%（預期非定論）；若鷹派升息恐引發日圓急升與全球套利平倉波動。",
    },
]

def events_calendar_expired(now_dt: datetime | None = None) -> bool:
    """V11.7：寫死的「下週事件」日曆在最後一個事件結束後即過期，不可再以「下週」呈現."""
    ref = now_dt or datetime.now(TAIPEI_TZ)
    last = max(datetime.strptime(ev["dt"], "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI_TZ) for ev in UPCOMING_MACRO_EVENTS)
    return ref > last + timedelta(hours=12)


def calendar_status_note(now_dt: datetime | None = None) -> str:
    if events_calendar_expired(now_dt):
        return f"⚠️ 事件日曆已過期（內容為 {WEEKLY_BASELINE_DATE} 週報整理），★待更新，請勿視為下週事件。"
    return ""


# 本週核心宏觀事實摘要（12/7–12/11 全球市場筆記整合）
WEEKLY_MACRO_CONTEXT: dict[str, Any] = {
    "period": "2026/12/07 – 12/11",
    "fed_rate": "4.00% – 4.25%（升息 1 碼・12:0 全票通過・今年第 2 次）",
    "dot_plot": "官員點陣圖中位數估 2027 年再升 2 次（屬官員預估，非政策承諾）",
    "cpi_nov": "美國 11 月 CPI 四項全符預期：月增 -0.1%｜年增 3.7%｜核心月增 +0.2%｜核心年增 2.9%",
    "catalyst": "升息當晚標普收 +0.01%，週四單日重挫 -2.91%；外電點名導火線為英國 AI 雲端商 Nscale 美國維吉尼亞州資料中心停工（公司稱資金尚未到位），屬報導導火線而非唯一結論。",
    "yield_oil": "政策利率上調，但 10Y 美債殖利率由 5.0% 回落至 4.88%（週降約 14 bps，盤中低見 4.853%）；油價週五單日大跌約 6%（布蘭特 84.77 / WTI 77.20，外電指向美國國會表決限制對伊朗軍事行動）。",
    "money_flow": "資金避險流向：美元指數連漲 7 週（2024 年初以來最長，報 105.5）與公債價格上漲（殖利率下行）；黃金週跌約 0.95%（現貨跌 2%～3.7%）；BTC 由 12/9 高點 51,000 兩日回吐至 46,600（ETF 12/10 轉小幅流出 0.41 億美元）。",
}


def _is_dark_mode() -> bool:
    try:
        ud = st.session_state.get("user_data", {})
        if isinstance(ud, dict):
            return "深空曜石" in str(ud.get("ui_theme", ""))
    except Exception:
        pass
    return False


def _safe_num(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _inject_macro_radar_css() -> None:
    """注入 Quiet Precision Terminal 全球週報雷達雙主題響應式樣式."""
    dark = _is_dark_mode()
    if dark:
        c = {
            "card_bg": "#151B23",
            "card_bdr": "#252F3D",
            "sub_bg": "#1B232E",
            "sub_bdr": "#252F3D",
            "txt_p": "#F0F3F6",
            "txt_s": "#CBD5E1",
            "txt_m": "#9AA5B4",
            "acc": "#56B4C6",
            "acc_bg": "rgba(86, 180, 198, 0.14)",
            "acc_bdr": "rgba(86, 180, 198, 0.34)",
            "up_txt": "#F26B7E",
            "up_bg": "rgba(242, 107, 126, 0.14)",
            "dn_txt": "#36C999",
            "dn_bg": "rgba(54, 201, 153, 0.13)",
            "wn_txt": "#E8A849",
            "wn_bg": "rgba(232, 168, 73, 0.14)",
            "shadow": "0 1px 2px rgba(0, 0, 0, 0.25)",
        }
    else:
        c = {
            "card_bg": "#FFFFFF",
            "card_bdr": "#E2E5E9",
            "sub_bg": "#F7F7F5",
            "sub_bdr": "#E2E5E9",
            "txt_p": "#14171A",
            "txt_s": "#525A65",
            "txt_m": "#57606A",
            "acc": "#0F5C6E",
            "acc_bg": "#E5F1F4",
            "acc_bdr": "rgba(15, 92, 110, 0.28)",
            "up_txt": "#C8233F",
            "up_bg": "#FDF0F2",
            "dn_txt": "#037D58",
            "dn_bg": "#EAF7F2",
            "wn_txt": "#A15C07",
            "wn_bg": "#FEF8EC",
            "shadow": "0 1px 2px rgba(20, 23, 26, 0.04)",
        }

    st.markdown(
        f"""
        <style>
        .mw-card {{
            background: {c['card_bg']};
            border: 1px solid {c['card_bdr']};
            border-radius: 12px;
            padding: 12px 14px;
            margin-bottom: 10px;
            color: {c['txt_s']};
            box-shadow: {c['shadow']};
        }}
        .mw-hdr {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
            font-size: 0.86rem;
            font-weight: 700;
            letter-spacing: -0.015em;
            color: {c['txt_p']};
            padding-bottom: 7px;
            margin-bottom: 9px;
            border-bottom: 1px solid {c['sub_bdr']};
        }}
        .mw-pill {{
            font-size: 0.71rem;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 5px;
            white-space: nowrap;
        }}
        .mw-pill-acc {{ background: {c['acc_bg']}; color: {c['acc']}; border: 1px solid {c['acc_bdr']}; }}
        .mw-pill-up {{ background: {c['up_bg']}; color: {c['up_txt']}; border: 1px solid rgba(200,35,63,0.28); }}
        .mw-pill-dn {{ background: {c['dn_bg']}; color: {c['dn_txt']}; border: 1px solid rgba(3,125,88,0.28); }}
        .mw-pill-wn {{ background: {c['wn_bg']}; color: {c['wn_txt']}; border: 1px solid rgba(161,92,7,0.30); }}

        .mw-grid-2 {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 8px;
            margin-top: 4px;
        }}
        .mw-box {{
            background: {c['sub_bg']};
            border: 1px solid {c['sub_bdr']};
            border-radius: 8px;
            padding: 9px 11px;
            min-width: 0;
        }}
        .mw-lbl {{ font-size: 0.73rem; color: {c['txt_m']}; font-weight: 600; }}
        .mw-val {{ font-size: 1.05rem; font-weight: 700; color: {c['txt_p']}; margin-top: 2px; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}
        .mw-sub {{ font-size: 0.73rem; color: {c['txt_s']}; margin-top: 2px; line-height: 1.4; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}

        .mw-ev-row {{
            background: {c['sub_bg']};
            border: 1px solid {c['sub_bdr']};
            border-left: 3.5px solid {c['acc']};
            border-radius: 9px;
            padding: 8px 10px;
            margin-bottom: 6px;
        }}
        .mw-ev-row:last-child {{ margin-bottom: 0; }}
        .mw-ev-top {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 6px;
            flex-wrap: wrap;
            margin-bottom: 3px;
        }}
        .mw-ev-title {{ font-size: 0.8rem; font-weight: 800; color: {c['txt_p']}; }}
        .mw-ev-desc {{ font-size: 0.74rem; color: {c['txt_s']}; line-height: 1.45; }}

        .mw-note {{
            background: {c['wn_bg']};
            border: 1px solid rgba(217, 119, 6, 0.34);
            border-left: 4px solid #D97706;
            border-radius: 10px;
            padding: 8px 10px;
            font-size: 0.76rem;
            color: {c['txt_p']};
            line-height: 1.5;
            margin-top: 6px;
        }}
        .mw-line-item {{
            font-size: 0.77rem;
            line-height: 1.52;
            color: {c['txt_s']};
            padding: 3px 0;
        }}
        .mw-line-item b {{ color: {c['txt_p']}; }}

        @media (max-width: 440px) {{
            .mw-grid-2 {{ grid-template-columns: 1fr; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _fetch_asset_window_raw(symbol: str) -> dict[str, Any]:
    """純執行緒安全抓取單一跨市場資產近 3 個月日線，供即時與週線動能分析."""
    try:
        hist = yf.Ticker(symbol).history(period="3mo", interval="1d")
        if hist is None or hist.empty:
            return {"ok": False, "symbol": symbol}
        if isinstance(hist.columns, pd.MultiIndex):
            hist.columns = hist.columns.get_level_values(0)
        closes = pd.to_numeric(hist["Close"], errors="coerce").dropna()
        if len(closes) < 2:
            return {"ok": False, "symbol": symbol}

        last_px = float(closes.iloc[-1])
        prev_px = float(closes.iloc[-2])
        day_pct = ((last_px - prev_px) / prev_px * 100.0) if prev_px > 0 else 0.0

        # 近 5 個交易日報酬與最大單日衝擊
        tail6 = closes.tail(6)
        week_pct = ((float(tail6.iloc[-1]) / float(tail6.iloc[0]) - 1.0) * 100.0) if len(tail6) >= 6 else day_pct
        daily_rets = (tail6.pct_change().dropna() * 100.0).tolist()
        daily_dates = [idx.strftime("%m/%d") for idx in tail6.index[1:]]

        # 週線連漲／連跌週數（以週五收盤重採樣）
        wk_close = closes.resample("W-FRI").last().dropna()
        wk_rets = wk_close.pct_change().dropna()
        streak = 0
        if len(wk_rets) > 0:
            sign = 1 if float(wk_rets.iloc[-1]) >= 0 else -1
            for r in reversed(wk_rets.tolist()):
                if (r >= 0 and sign == 1) or (r < 0 and sign == -1):
                    streak += sign
                else:
                    break

        return {
            "ok": True,
            "symbol": symbol,
            "price": last_px,
            "day_pct": round(day_pct, 2),
            "week_pct": round(week_pct, 2),
            "daily_rets": [round(x, 2) for x in daily_rets],
            "daily_dates": daily_dates,
            "week_streak": streak,
            "last_date": str(closes.index[-1])[:10],
        }
    except Exception:
        return {"ok": False, "symbol": symbol}


@st.cache_data(ttl=300, show_spinner=False)
def fetch_global_weekly_radar_snapshot() -> dict[str, Any]:
    """平行抓取 10 大跨市場基準（含布蘭特原油）並執行五維度宏觀結構分析."""
    symbols = [item["symbol"] for item in WEEKLY_BASELINE_TABLE] + ["BZ=F"]
    raw_map: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for sym, res in zip(symbols, ex.map(_fetch_asset_window_raw, symbols)):
            raw_map[sym] = res

    # 1. 整理 9 大基準表（即時值 vs 12/11 基準收盤）
    bench_rows: list[dict[str, Any]] = []
    by_key: dict[str, dict[str, Any]] = {}
    for item in WEEKLY_BASELINE_TABLE:
        snap = raw_map.get(item["symbol"], {})
        live_px = _safe_num(snap.get("price")) if snap.get("ok") else None
        base_px = float(item["base"])
        vs_base_pct = round(((live_px - base_px) / base_px) * 100.0, 2) if (live_px is not None and base_px > 0) else None
        row = {
            **item,
            "live_price": live_px,
            "day_pct": snap.get("day_pct") if snap.get("ok") else None,
            "week_pct": snap.get("week_pct") if snap.get("ok") else None,
            "week_streak": snap.get("week_streak", 0) if snap.get("ok") else 0,
            "daily_rets": snap.get("daily_rets", []) if snap.get("ok") else [],
            "daily_dates": snap.get("daily_dates", []) if snap.get("ok") else [],
            "vs_base_pct": vs_base_pct,
            "last_date": snap.get("last_date", "★待核對") if snap.get("ok") else "★待核對",
        }
        bench_rows.append(row)
        by_key[item["key"]] = row

    # 2. 標普 500 單日衝擊集中度分析
    spx = by_key["SPX"]
    spx_px = spx["live_price"] if spx["live_price"] is not None else spx["base"]
    spx_rets = spx.get("daily_rets") or [-1.02, 0.48, 0.01, -2.91, 0.28]
    spx_wk = spx["week_pct"] if spx["week_pct"] is not None else -3.20
    worst_day = min(spx_rets) if spx_rets else -2.91
    conc_ratio = (abs(worst_day) / max(abs(spx_wk), 0.1)) * 100.0 if spx_wk < 0 else 0.0
    if spx_wk < -1.5 and conc_ratio >= 65.0:
        shock_diag = f"⚡ 事件型單日急殺結構（最大單日 {worst_day:+.2f}% 佔全週跌幅 {min(conc_ratio, 100.0):.0f}%，非全面連跌）"
    elif spx_wk < -1.5:
        shock_diag = f"🔻 趨勢性連續修正結構（近 5 日累積 {spx_wk:+.2f}%，賣壓分散於多日）"
    else:
        shock_diag = f"⚖️ 震盪整理結構（近 5 日累積 {spx_wk:+.2f}%，留意事件催化方向）"

    # 3. 利率 × 殖利率 × 油價背離分析
    tnx_px = by_key["TNX"]["live_price"] if by_key["TNX"]["live_price"] is not None else by_key["TNX"]["base"]
    wti_px = by_key["WTI"]["live_price"] if by_key["WTI"]["live_price"] is not None else by_key["WTI"]["base"]
    if tnx_px < 4.95 and wti_px < 80.0:
        div_signal = "📉 升息但長債殖利率與油價同跌（債市定價防禦／成長放緩，非通膨失控）"
        div_tone = "wn"
    elif tnx_px >= 5.00 and wti_px >= 85.0:
        div_signal = "🔥 殖利率破 5% 且油價攀升（二次通膨壓力升溫，壓抑科技股估值）"
        div_tone = "up"
    else:
        div_signal = "⚖️ 殖利率與油價處區間拉鋸（持續緊盯美債 5.0% 與 WTI 80 關卡）"
        div_tone = "acc"

    # 4. 資金避險象限研判
    dxy_px = by_key["DXY"]["live_price"] if by_key["DXY"]["live_price"] is not None else by_key["DXY"]["base"]
    jpy_px = by_key["JPY"]["live_price"] if by_key["JPY"]["live_price"] is not None else by_key["JPY"]["base"]
    btc_px = by_key["BTC"]["live_price"] if by_key["BTC"]["live_price"] is not None else by_key["BTC"]["base"]
    vix_px = by_key["VIX"]["live_price"] if by_key["VIX"]["live_price"] is not None else by_key["VIX"]["base"]

    if dxy_px >= 104.5 and tnx_px < 4.95:
        flow_diag = "💵 避險資金集中湧入「美元現金 ＋ 美債」，黃金與加密貨幣遭流動性調節"
    elif btc_px >= 48000 and vix_px < 20.0:
        flow_diag = "🚀 風險偏好回溫，資金回流高 Beta 科技與加密資產"
    else:
        flow_diag = "⚖️ 跨資產資金分歧避險，美元與日圓匯率波動成為股市最大干擾因子"

    # 5. 兩大關鍵防守位守位判讀
    spx_gap_7000 = round(((spx_px - 7000.0) / 7000.0) * 100.0, 2)
    if spx_px >= 7037.0:
        spx_guard = ("🟢 暫守 7,037 修正線與 7,000 關卡之上", "dn")
    elif spx_px >= 7000.0:
        spx_guard = ("🟡 跌破 7,037 (-10%修正線)・緊守 7,000 關卡", "wn")
    else:
        spx_guard = ("🔴 失守 7,000 關鍵防線（警戒系統性減倉）", "up")

    btc_gap_46k = round(((btc_px - 46000.0) / 46000.0) * 100.0, 2)
    if btc_px >= 46400.0:
        btc_guard = ("🟢 暫守 46,400 與 46,000 關卡", "dn")
    elif btc_px >= 46000.0:
        btc_guard = ("🟡 跌破 46,400（連 10 週黑 K 警戒）", "wn")
    else:
        btc_guard = ("🔴 失守 46,000 關卡（全球風險流動性收緊）", "up")

    # 6. 台股實戰防禦燈號轉譯
    if vix_px >= 25.0 or spx_px < 7000.0:
        tw_light = "🔴 紅燈高防禦（建議保留 35%～40% 防禦現金）"
        tw_rule = "標普跌破 7,000 或 VIX 破 25，嚴禁早盤接刀與追高；靜待 12/18 日本央行決議落地後再看月線站穩訊號。"
    elif vix_px >= 20.0 or jpy_px >= 160.0:
        tw_light = "🟡 黃燈警戒防禦（建議保留 30%～35% 防禦現金）"
        tw_rule = "VIX 偏高且下週面臨美零售、台英歐央行與 12/18 日銀決議；僅限現股零股 ROD 限價分批，槓桿 ETF 00631L 依防守價控管部位。"
    else:
        tw_light = "🟢 綠燈常態控管（建議保留 25%～30% 防禦現金）"
        tw_rule = "跨市場波動受控，可依月線與 2.0×ATR 防守線分批布局具基本面支撐之權值與 AI 供應鏈。"

    # V11.7：任何判讀若用到未取得即時值的基準價（12/11 收盤），一律明確標示，不可呈現為即時結論
    live = {k: row["live_price"] is not None for k, row in by_key.items()}
    stale_tag = f"（★待核對：部分即時報價未取得，以 {WEEKLY_BASELINE_DATE} 基準推估）"
    if not live["SPX"] or not spx.get("daily_rets") or spx.get("week_pct") is None:
        shock_diag += stale_tag
    if not (live["TNX"] and live["WTI"]):
        div_signal += stale_tag
    if not (live["DXY"] and live["TNX"] and live["BTC"] and live["VIX"]):
        flow_diag += stale_tag
    if not live["SPX"]:
        spx_guard = (f"⚪ 標普即時報價★待核對（{WEEKLY_BASELINE_DATE} 基準 {spx_px:,.1f}）", "acc")
    if not live["BTC"]:
        btc_guard = (f"⚪ BTC 即時報價★待核對（{WEEKLY_BASELINE_DATE} 基準 {btc_px:,.0f}）", "acc")
    if not (live["VIX"] and live["SPX"] and live["JPY"]):
        tw_light += stale_tag

    return {
        "live": live,
        "all_live": all(live.values()),
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M CST"),
        "bench_rows": bench_rows,
        "by_key": by_key,
        "shock_diag": shock_diag,
        "div_signal": div_signal,
        "div_tone": div_tone,
        "flow_diag": flow_diag,
        "spx_px": spx_px,
        "spx_gap_7000": spx_gap_7000,
        "spx_guard": spx_guard,
        "btc_px": btc_px,
        "btc_gap_46k": btc_gap_46k,
        "btc_guard": btc_guard,
        "tw_light": tw_light,
        "tw_rule": tw_rule,
    }


def render_compact_weekly_radar_strip() -> None:
    """精簡版 V11.4 全球關鍵防線與下週央行日曆快覽（嵌入首頁美股抽屜，零佔位）."""
    _inject_macro_radar_css()
    snap = fetch_global_weekly_radar_snapshot()
    spx_txt, spx_tone = snap["spx_guard"]
    btc_txt, btc_tone = snap["btc_guard"]
    vix_row = snap["by_key"]["VIX"]
    jpy_row = snap["by_key"]["JPY"]
    # V11.7：即時值未取得時顯示 ★待核對，不再以 12/11 基準值冒充即時報價
    vix_txt = f"{vix_row['live_price']:.1f}" if vix_row["live_price"] is not None else "★待核對"
    jpy_txt = f"{jpy_row['live_price']:.1f}" if jpy_row["live_price"] is not None else "★待核對"
    live = snap.get("live", {})
    spx_val_txt = (f"{snap['spx_px']:,.1f} <span style=\"font-size:0.74rem;\">(距 7,000 {snap['spx_gap_7000']:+.2f}%)</span>"
                   if live.get("SPX") else "★待核對")
    btc_val_txt = (f"${snap['btc_px']:,.0f} <span style=\"font-size:0.74rem;\">(距 46,000 {snap['btc_gap_46k']:+.2f}%)</span>"
                   if live.get("BTC") else "★待核對")
    cal_note = calendar_status_note()
    cal_html = (f"<b>{cal_note}</b>" if cal_note else
                "<b>📆 下週三大高波動時點（台灣時間）</b>：12/16 (三) 21:30 美國零售銷售 ｜ 12/17 (四) 台灣／英國／歐洲央行 ｜ 12/18 (五) 日本央行 BOJ（1.25%→估1.5%）。")

    st.markdown(
        f"""
        <div class="mw-card">
            <div class="mw-hdr">
                <span>📅 全球關鍵防線與下週三大事件雷達</span>
                <span class="mw-pill mw-pill-wn">VIX {vix_txt} · 日圓 {jpy_txt}</span>
            </div>
            <div class="mw-grid-2">
                <div class="mw-box">
                    <div class="mw-lbl">標普 500 關鍵防線 (7,000)</div>
                    <div class="mw-val">{spx_val_txt}</div>
                    <div class="mw-sub"><span class="mw-pill mw-pill-{spx_tone}">{spx_txt}</span></div>
                </div>
                <div class="mw-box">
                    <div class="mw-lbl">BTC 流動性防線 (46,000)</div>
                    <div class="mw-val">{btc_val_txt}</div>
                    <div class="mw-sub"><span class="mw-pill mw-pill-{btc_tone}">{btc_txt}</span></div>
                </div>
            </div>
            <div class="mw-note">
                {cal_html}<br>
                <b>🛡️ 台股定調</b>：{snap['tw_light']}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_global_weekly_radar_panel() -> None:
    """完整版 V11.4 全球市場五維度週報雷達（掛載於 🏛️ 跨市研究台首頁分頁）."""
    _inject_macro_radar_css()

    h_c1, h_c2 = st.columns([2.2, 1.0])
    with h_c1:
        st.markdown("#### 📅 全球跨市場五維度週報雷達（本週總結 ✕ 資金流 ✕ 下週關鍵位）")
    with h_c2:
        if st.button("🔄 刷新全球週報", use_container_width=True, key="mw_btn_refresh_all"):
            fetch_global_weekly_radar_snapshot.clear()
            st.rerun()

    with st.spinner("正在同步標普、費半、美債、美元、日圓、油金與 BTC 即時跨市數據..."):
        snap = fetch_global_weekly_radar_snapshot()

    st.caption(
        f"🕒 即時連線更新：{snap['updated_at']} ｜ 週收盤對照基準：{WEEKLY_BASELINE_DATE}（僅供量化研究參考，非投資建議）"
    )
    if events_calendar_expired():
        # R11.4：下方「本週美股結構、升息、CPI、急殺導火線」是寫死的週報內容，過期後不能當作本週
        st.warning(f"⚠️ 下方文字是 {WEEKLY_MACRO_CONTEXT['period']} 那一週的週報整理，已過期，不是本週行情；"
                   "只有標示「即時」的數字是最新報價。")

    # 1. 台股實戰轉譯定調卡
    st.markdown(
        f"""
        <div class="mw-card">
            <div class="mw-hdr">
                <span>🧭 跨市訊號 ➔ 台股防禦定調</span>
                <span class="mw-pill mw-pill-wn">{snap['tw_light'].split('（')[0]}</span>
            </div>
            <div class="mw-line-item"><b>🛡️ 總控指令</b>：{snap['tw_light']}</div>
            <div class="mw-line-item"><b>📌 實戰紀律</b>：{snap['tw_rule']}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 2. 五維度精準拆解（對應：本週結構｜升息與催化｜利率油價背離｜資金避險流向｜下週事件與關鍵防守位）
    spx_txt, spx_tone = snap["spx_guard"]
    btc_txt, btc_tone = snap["btc_guard"]
    dxy_row = snap["by_key"]["DXY"]
    dxy_streak = dxy_row.get("week_streak", 0)
    dxy_streak_lbl = f"連漲 {dxy_streak} 週" if dxy_streak > 0 else (f"連跌 {abs(dxy_streak)} 週" if dxy_streak < 0 else "整理中")

    st.markdown(
        f"""
        <div class="mw-card">
            <div class="mw-hdr">
                <span>1️⃣ 本週美股結構與升息催化（{WEEKLY_MACRO_CONTEXT['period']}）</span>
                <span class="mw-pill mw-pill-acc">事件驅動解析</span>
            </div>
            <div class="mw-line-item"><b>📊 波動歸因</b>：{snap['shock_diag']}</div>
            <div class="mw-line-item"><b>🏛️ 聯準會決議</b>：{WEEKLY_MACRO_CONTEXT['fed_rate']}；{WEEKLY_MACRO_CONTEXT['dot_plot']}。</div>
            <div class="mw-line-item"><b>🧾 美國通膨 CPI</b>：{WEEKLY_MACRO_CONTEXT['cpi_nov']}。</div>
            <div class="mw-line-item"><b>⚡ 週四急殺導火線</b>：{WEEKLY_MACRO_CONTEXT['catalyst']}</div>
        </div>

        <div class="mw-card">
            <div class="mw-hdr">
                <span>2️⃣ 升息 × 殖利率 × 油價背離 ＆ 資金避險象限</span>
                <span class="mw-pill mw-pill-{snap['div_tone']}">跨資產背離監控</span>
            </div>
            <div class="mw-line-item"><b>📉 利率油價背離</b>：{snap['div_signal']}</div>
            <div class="mw-line-item"><b>🛢️ 細節拆解</b>：{WEEKLY_MACRO_CONTEXT['yield_oil']}</div>
            <div class="mw-line-item"><b>💵 資金流向判讀</b>：{snap['flow_diag']}（DXY 週線：{dxy_streak_lbl}）</div>
            <div class="mw-line-item"><b>🪙 黃金與 BTC 動態</b>：{WEEKLY_MACRO_CONTEXT['money_flow']}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 3. 兩大關鍵防守位即時監控卡
    st.markdown(
        f"""
        <div class="mw-card">
            <div class="mw-hdr">
                <span>3️⃣ 下週兩大關鍵多空防守位（守住 vs 跌破解讀分水嶺）</span>
                <span class="mw-pill mw-pill-acc">即時對照</span>
            </div>
            <div class="mw-grid-2">
                <div class="mw-box">
                    <div class="mw-lbl">標普 500 關鍵防線（7,000 / 7,037）</div>
                    <div class="mw-val">{snap['spx_px']:,.1f}（距 7,000：{snap['spx_gap_7000']:+.2f}%）</div>
                    <div class="mw-sub" style="margin-top:4px;"><span class="mw-pill mw-pill-{spx_tone}">{spx_txt}</span></div>
                    <div class="mw-sub" style="margin-top:4px;">7,037 為距高點 -10% 修正警戒線；守穩 7,000 屬事件急殺洗盤，失守恐觸發機構系統減倉。</div>
                </div>
                <div class="mw-box">
                    <div class="mw-lbl">BTC 風險流動性指標（46,000 / 46,400）</div>
                    <div class="mw-val">${snap['btc_px']:,.0f}（距 46,000：{snap['btc_gap_46k']:+.2f}%）</div>
                    <div class="mw-sub" style="margin-top:4px;"><span class="mw-pill mw-pill-{btc_tone}">{btc_txt}</span></div>
                    <div class="mw-sub" style="margin-top:4px;">週線收低於 46,400 將創連 10 週收黑；若跌破 46,000 代表全球高風險流動性持續退潮。</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 4. 下週三大高衝擊事件日曆（台灣時間）
    _cal_note = calendar_status_note()
    if _cal_note:
        st.warning(_cal_note)
    ev_html = []
    for ev in UPCOMING_MACRO_EVENTS:
        imp_cls = "mw-pill-up" if ev["impact"] == "極高" else "mw-pill-wn"
        ev_html.append(
            f'<div class="mw-ev-row">'
            f'  <div class="mw-ev-top">'
            f'    <span class="mw-ev-title">{ev["label"]} ｜ {ev["event"]}</span>'
            f'    <span class="mw-pill {imp_cls}">衝擊：{ev["impact"]}</span>'
            f'  </div>'
            f'  <div class="mw-ev-desc">{ev["watch"]}</div>'
            f'</div>'
        )
    st.markdown(
        f"""
        <div class="mw-card">
            <div class="mw-hdr">
                <span>4️⃣ 下週三大高波動時點日曆（台灣時間）</span>
                <span class="mw-pill mw-pill-up">超級央行週</span>
            </div>
            {"".join(ev_html)}
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 5. 9 大全球資產收盤基準對照表（12/11 基準 vs 即時最新價）
    st.markdown(f"##### 📋 5️⃣ 全球 9 大資產即時報價 vs {WEEKLY_BASELINE_DATE} 收盤基準對照表")
    tbl_rows = []
    for r in snap["bench_rows"]:
        fmt = r["fmt"]
        unit = r["unit"]
        base_str = f"{unit}{format(r['base'], fmt)}" if unit != "%" else f"{format(r['base'], fmt)}%"
        if r["live_price"] is not None:
            live_str = f"{unit}{format(r['live_price'], fmt)}" if unit != "%" else f"{format(r['live_price'], fmt)}%"
            diff_str = f"{r['vs_base_pct']:+.2f}%" if r["vs_base_pct"] is not None else "—"
        else:
            live_str, diff_str = "★待核對", "★待核對"
        tbl_rows.append(
            {
                "指標資產": r["name"],
                "12/11基準": base_str,
                "最新即時價": live_str,
                "較基準變動": diff_str,
                "觀察重點": r["note"],
            }
        )
    st.dataframe(pd.DataFrame(tbl_rows), use_container_width=True, hide_index=True)
