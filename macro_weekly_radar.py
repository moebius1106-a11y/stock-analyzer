"""V11.12.0 R13.7 全球跨市場五維度週報雷達 × 即時動態結構 × 未來事件倒數 × 關鍵防守位監控模組.

核心功能（模組 39 & 40 — 全面即時化升級）：
1. 100% 即時五維度結構診斷：自動抓取全球 10 大跨市場最新報價與 3 個月日線（含自動重試防逾時），
   即時計算 S&P 500 近 5 日漲跌分布、單日最大衝擊比重、週線連漲跌週數、20MA/60MA 動態位階。
2. 即時利率 × 油價 × 跨資產避險流向：以最新連線數字自動生成白話結構解讀，不再讓已過期的 12/11 靜態週報文字佔據主畫面
   （舊版 2026/12/07–12/11 筆記收合至歷史存檔折疊區）。
3. 動態未來事件倒數時間軸：自動過濾已過期事件，整合休市與下一波關鍵總經／法說時點並計算即時倒數。
4. 互動式 Plotly 動態視覺化：S&P 500 近 5 日衝擊柱狀圖 ＋ 全球 9 大資產「單日 vs 近 5 日」分歧動能條狀圖。
5. 嚴格防呆與誠實標示：缺即時報價一律標註 ★待核對，絕不以歷史基準價冒充即時值；台股紀律維持不做空、不當沖、零槓桿。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import math
import time
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

from desk_ui import macro_desk_ui as _mdui

TAIPEI_TZ = timezone(timedelta(hours=8))
REFRESH_REVISION = "11120-r162"

# 2026/12/11 全球跨市場週收盤歷史對照表（僅作長波段參考，最新數值一律以即時連線為準）
WEEKLY_BASELINE_DATE = "2026/12/11"
WEEKLY_BASELINE_TABLE: list[dict[str, Any]] = [
    {"key": "SPX", "name": "標普 500", "symbol": "^GSPC", "base": 7066.0, "unit": "", "fmt": ",.1f", "key_level": 7000.0, "note": "7,000 關鍵防線 / 7,037 修正觀察線"},
    {"key": "SOX", "name": "費城半導體", "symbol": "^SOX", "base": 9168.0, "unit": "", "fmt": ",.1f", "key_level": None, "note": "台股 AI／半導體領先風向"},
    {"key": "VIX", "name": "恐慌指數 VIX", "symbol": "^VIX", "base": 23.30, "unit": "", "fmt": ".2f", "key_level": 25.0, "note": ">=25 進入高警戒防禦區"},
    {"key": "TNX", "name": "10 年美債殖利率", "symbol": "^TNX", "base": 4.88, "unit": "%", "fmt": ".2f", "key_level": 5.00, "note": "突破 5.0% 易壓抑高估值科技股"},
    {"key": "DXY", "name": "美元指數 DXY", "symbol": "DX-Y.NYB", "base": 105.50, "unit": "", "fmt": ".2f", "key_level": 105.0, "note": "強勢美元通常伴隨外資匯出壓力"},
    {"key": "JPY", "name": "美元兌日圓", "symbol": "JPY=X", "base": 161.40, "unit": "", "fmt": ".2f", "key_level": 160.0, "note": "160 以上留意干預與套利平倉波動"},
    {"key": "GOLD", "name": "黃金期貨", "symbol": "GC=F", "base": 3744.0, "unit": "$", "fmt": ",.1f", "key_level": None, "note": "避險需求與美元流動性溫度計"},
    {"key": "WTI", "name": "WTI 原油", "symbol": "CL=F", "base": 77.20, "unit": "$", "fmt": ".2f", "key_level": 75.0, "note": "通膨預期與能源通縮訊號"},
    {"key": "BTC", "name": "比特幣 BTC", "symbol": "BTC-USD", "base": 46600.0, "unit": "$", "fmt": ",.0f", "key_level": 46000.0, "note": "46,000 全球高風險流動性風向"},
]

# 歷史週報事件（保留相容性與過期檢核測試用）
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

# 即時滾動全球總經與台美休市時程（台灣時間；自動過濾已過期事件，不顯示過時訊息）
LIVE_MACRO_SCHEDULE: list[dict[str, str]] = [
    {
        "dt": "2026-12-25 02:00",
        "label": "12/25 (五) 02:00",
        "event": "🇺🇸 美股平安夜提前收盤（美東 13:00）",
        "impact": "中",
        "watch": "外資放假成交量縮減，盤面易受零星單筆掛單影響，切忌追高殺低。",
    },
    {
        "dt": "2026-12-25 09:00",
        "label": "12/25 (五)",
        "event": "🇹🇼 台股休市（行憲紀念日）＋ 🇺🇸 美股聖誕節休市",
        "impact": "休市",
        "watch": "台美股同步休市一日，留倉部位請先確認收盤防守價與現金水位。",
    },
    {
        "dt": "2027-01-01 09:00",
        "label": "2027/01/01 (五)",
        "event": "🇹🇼 台股・🇺🇸 美股元旦休市",
        "impact": "休市",
        "watch": "跨年連假前夕留意機構作帳與獲利調節賣壓，以 ROD 限價分批為宜。",
    },
    {
        "dt": "2027-01-08 21:30",
        "label": "2027/01/08 (五) 21:30",
        "event": "🇺🇸 美國 12 月非農就業報告 (NFP)",
        "impact": "極高",
        "watch": "新年首份關鍵就業數據，牽動美債殖利率與 1 月 FOMC 利率定價。",
    },
    {
        "dt": "2027-01-13 21:30",
        "label": "2027/01/13 (三) 21:30",
        "event": "🇺🇸 美國 12 月消費者物價指數 (CPI)",
        "impact": "極高",
        "watch": "檢驗通膨黏性是否降溫；若高於預期恐推升 10Y 殖利率壓抑科技股。",
    },
    {
        "dt": "2027-01-15 14:00",
        "label": "2027/01 月中旬（依公司公告為準）",
        "event": "🇹🇼 台積電 (2330) Q4 法說會視窗",
        "impact": "極高",
        "watch": "聚焦 2027 資本支出、AI 先進封裝 CoWoS 產能與毛利率財測指引。",
    },
    {
        "dt": "2027-01-28 03:00",
        "label": "2027/01/28 (四) 03:00",
        "event": "🇺🇸 聯準會 FOMC 利率決議（2027 首場）",
        "impact": "極高",
        "watch": "觀察鮑爾／新任主席會後談話與美債 2Y/10Y 利差即時反應。",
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


def get_live_macro_events(now_dt: datetime | None = None, *, limit: int = 6) -> list[dict[str, str]]:
    """即時計算尚未結束的全球總經與休市事件清單，並附帶距離倒數標籤（自動剔除已過期項目）。"""
    ref = (now_dt or datetime.now(TAIPEI_TZ)).astimezone(TAIPEI_TZ)
    combined: list[dict[str, str]] = [*UPCOMING_MACRO_EVENTS, *LIVE_MACRO_SCHEDULE]
    try:
        from daily_warroom_report import WARROOM_CALENDAR

        combined.extend(WARROOM_CALENDAR)
    except Exception:
        pass

    out: list[tuple[datetime, dict[str, str]]] = []
    seen_keys: set[str] = set()
    for ev in combined:
        try:
            dt_obj = datetime.strptime(ev["dt"], "%Y-%m-%d %H:%M").replace(tzinfo=TAIPEI_TZ)
        except (KeyError, ValueError):
            continue
        if dt_obj + timedelta(hours=2) < ref:
            continue
        dedup_key = f"{ev['dt'][:10]}::{ev.get('event', '')[:12]}"
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        diff_sec = (dt_obj - ref).total_seconds()
        if diff_sec <= 0:
            cd = "進行中／剛結束"
        elif diff_sec < 3600:
            cd = f"{max(1, int(diff_sec // 60))} 分鐘後"
        elif diff_sec < 86400:
            cd = f"{int(diff_sec // 3600)} 小時後"
        else:
            days = max(1, int(round(diff_sec / 86400.0)))
            cd = "明天" if days == 1 else f"{days} 天後"

        out.append((dt_obj, {**ev, "countdown": cd}))

    out.sort(key=lambda item: item[0])
    return [ev for _, ev in out[:limit]]


# 歷史核心宏觀事實存檔（12/7–12/11 全球市場筆記，已收合至歷史折疊區）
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
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _inject_macro_radar_css() -> None:
    """注入 Quiet Precision Terminal 全球週報雷達雙主題響應式樣式（零左側粗色條）."""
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
            padding: 13px 15px;
            margin-bottom: 10px;
            color: {c['txt_s']};
            box-shadow: {c['shadow']};
        }}
        .mw-hdr {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
            font-size: 0.88rem;
            font-weight: 700;
            letter-spacing: -0.015em;
            color: {c['txt_p']};
            padding-bottom: 8px;
            margin-bottom: 9px;
            border-bottom: 1px solid {c['sub_bdr']};
        }}
        .mw-pill {{
            font-size: 0.72rem;
            font-weight: 700;
            padding: 2px 9px;
            border-radius: 999px;
            white-space: nowrap;
        }}
        .mw-pill-acc {{ background: {c['acc_bg']}; color: {c['acc']}; border: 1px solid {c['acc_bdr']}; }}
        .mw-pill-up {{ background: {c['up_bg']}; color: {c['up_txt']}; border: 1px solid rgba(200,35,63,0.28); }}
        .mw-pill-dn {{ background: {c['dn_bg']}; color: {c['dn_txt']}; border: 1px solid rgba(3,125,88,0.28); }}
        .mw-pill-wn {{ background: {c['wn_bg']}; color: {c['wn_txt']}; border: 1px solid rgba(161,92,7,0.30); }}

        .mw-grid-2 {{
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 10px;
            margin-top: 4px;
        }}
        .mw-box {{
            background: {c['sub_bg']};
            border: 1px solid {c['sub_bdr']};
            border-radius: 9px;
            padding: 10px 12px;
            min-width: 0;
        }}
        .mw-lbl {{ font-size: 0.75rem; color: {c['txt_m']}; font-weight: 600; }}
        .mw-val {{ font-size: 1.08rem; font-weight: 700; color: {c['txt_p']}; margin-top: 2px; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}
        .mw-sub {{ font-size: 0.75rem; color: {c['txt_s']}; margin-top: 3px; line-height: 1.45; font-family: "JetBrains Mono", ui-monospace, monospace; font-variant-numeric: tabular-nums; }}

        .mw-note {{
            background: {c['wn_bg']};
            border: 1px solid rgba(180, 83, 9, 0.30);
            border-radius: 10px;
            padding: 9px 12px;
            font-size: 0.78rem;
            color: {c['txt_p']};
            line-height: 1.55;
            margin-top: 8px;
        }}
        .mw-line-item {{
            font-size: 0.82rem;
            line-height: 1.58;
            color: {c['txt_s']};
            padding: 3px 0;
        }}
        .mw-line-item b {{ color: {c['txt_p']}; }}

        @media (max-width: 520px) {{
            .mw-grid-2 {{ grid-template-columns: 1fr; }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _extract_window_from_df(symbol: str, hist: pd.DataFrame | None) -> dict[str, Any]:
    """從單一資產的 OHLCV DataFrame 抽出近 5 日報酬、週線連漲跌與 20MA/60MA."""
    try:
        if hist is None or hist.empty:
            return {"ok": False, "symbol": symbol}
        if isinstance(hist.columns, pd.MultiIndex):
            hist = hist.copy()
            hist.columns = hist.columns.get_level_values(0)
        closes = pd.to_numeric(hist["Close"], errors="coerce").dropna()
        if len(closes) < 2:
            return {"ok": False, "symbol": symbol}

        last_px = float(closes.iloc[-1])
        prev_px = float(closes.iloc[-2])
        day_pct = ((last_px - prev_px) / prev_px * 100.0) if prev_px > 0 else 0.0

        tail6 = closes.tail(6)
        week_pct = ((float(tail6.iloc[-1]) / float(tail6.iloc[0]) - 1.0) * 100.0) if len(tail6) >= 6 else day_pct
        daily_rets = (tail6.pct_change().dropna() * 100.0).tolist()
        daily_dates = [idx.strftime("%m/%d") for idx in tail6.index[1:]]

        ma20 = float(closes.rolling(20).mean().iloc[-1]) if len(closes) >= 20 else None
        ma60 = float(closes.rolling(60).mean().iloc[-1]) if len(closes) >= 60 else None
        low20 = float(closes.tail(20).min()) if len(closes) >= 5 else None
        high20 = float(closes.tail(20).max()) if len(closes) >= 5 else None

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
            "ma20": round(ma20, 2) if ma20 is not None else None,
            "ma60": round(ma60, 2) if ma60 is not None else None,
            "low20": round(low20, 2) if low20 is not None else None,
            "high20": round(high20, 2) if high20 is not None else None,
            "last_date": str(closes.index[-1])[:10],
        }
    except Exception:
        return {"ok": False, "symbol": symbol}


def _fetch_asset_window_raw(symbol: str) -> dict[str, Any]:
    """純執行緒安全抓取單一跨市場資產近 3 個月日線（含自動重試與動態 20MA/60MA 計算）."""
    hist = None
    for attempt in range(2):
        try:
            cand = yf.Ticker(symbol).history(period="3mo", interval="1d")
            if cand is not None and not cand.empty:
                hist = cand
                break
        except Exception:
            pass
        if attempt == 0:
            time.sleep(0.35)
    return _extract_window_from_df(symbol, hist)


_DEFAULT_FETCH_ASSET_WINDOW_RAW = _fetch_asset_window_raw


def _fmt_move(val: float | None) -> str:
    return f"{val:+.2f}%" if val is not None else "★待核對"


@st.cache_data(ttl=180, show_spinner=False)
def fetch_global_weekly_radar_snapshot() -> dict[str, Any]:
    """批次極速抓取 10 大跨市場基準（含布蘭特原油）並即時動態生成五維度宏觀結構分析."""
    symbols = [item["symbol"] for item in WEEKLY_BASELINE_TABLE] + ["BZ=F"]
    raw_map: dict[str, dict[str, Any]] = {}

    # 正式執行時優先使用單次批次 yf.download（<1 秒且無多執行緒鎖衝突）；單元測試替換 _fetch_asset_window_raw 時沿用原路徑
    if _fetch_asset_window_raw is _DEFAULT_FETCH_ASSET_WINDOW_RAW:
        try:
            batch = yf.download(symbols, period="3mo", interval="1d", group_by="ticker", progress=False, threads=True)
            if batch is not None and not batch.empty:
                for sym in symbols:
                    try:
                        sub = batch[sym] if isinstance(batch.columns, pd.MultiIndex) and sym in batch.columns.get_level_values(0) else None
                        res = _extract_window_from_df(sym, sub)
                        if res.get("ok"):
                            raw_map[sym] = res
                    except Exception:
                        pass
        except Exception:
            pass

    missing = [s for s in symbols if not raw_map.get(s, {}).get("ok")]
    if missing:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for sym, res in zip(missing, ex.map(_fetch_asset_window_raw, missing)):
                raw_map[sym] = res

    # 1. 整理 9 大基準表（即時值 ＋ 單日% ＋ 近 5 日% ＋ 動態 20MA/60MA ＋ vs 基準對照）
    bench_rows: list[dict[str, Any]] = []
    by_key: dict[str, dict[str, Any]] = {}
    live_dates: list[str] = []
    for item in WEEKLY_BASELINE_TABLE:
        snap = raw_map.get(item["symbol"], {})
        ok = bool(snap.get("ok"))
        live_px = _safe_num(snap.get("price")) if ok else None
        base_px = float(item["base"])
        vs_base_pct = round(((live_px - base_px) / base_px) * 100.0, 2) if (live_px is not None and base_px > 0) else None
        last_dt = str(snap.get("last_date") or "★待核對") if ok else "★待核對"
        if ok and last_dt != "★待核對":
            live_dates.append(last_dt)
        row = {
            **item,
            "live_price": live_px,
            "day_pct": snap.get("day_pct") if ok else None,
            "week_pct": snap.get("week_pct") if ok else None,
            "week_streak": snap.get("week_streak", 0) if ok else 0,
            "daily_rets": snap.get("daily_rets", []) if ok else [],
            "daily_dates": snap.get("daily_dates", []) if ok else [],
            "ma20": _safe_num(snap.get("ma20")) if ok else None,
            "ma60": _safe_num(snap.get("ma60")) if ok else None,
            "low20": _safe_num(snap.get("low20")) if ok else None,
            "high20": _safe_num(snap.get("high20")) if ok else None,
            "vs_base_pct": vs_base_pct,
            "last_date": last_dt,
        }
        bench_rows.append(row)
        by_key[item["key"]] = row

    brent_raw = raw_map.get("BZ=F", {})
    brent_px = _safe_num(brent_raw.get("price")) if brent_raw.get("ok") else None
    brent_wk = _safe_num(brent_raw.get("week_pct")) if brent_raw.get("ok") else None
    latest_trade_date = max(live_dates) if live_dates else "★待核對"

    # 2. 標普 500 單日衝擊集中度分析（完全由最新 5 日日線即時計算）
    spx = by_key["SPX"]
    spx_px = spx["live_price"] if spx["live_price"] is not None else spx["base"]
    spx_rets = spx.get("daily_rets") or [-1.02, 0.48, 0.01, -2.91, 0.28]
    spx_dates = spx.get("daily_dates") or []
    spx_wk = spx["week_pct"] if spx["week_pct"] is not None else -3.20
    worst_day = min(spx_rets) if spx_rets else -2.91
    best_day = max(spx_rets) if spx_rets else 0.0
    conc_ratio = (abs(worst_day) / max(abs(spx_wk), 0.1)) * 100.0 if spx_wk < 0 else 0.0
    if spx_wk < -1.5 and conc_ratio >= 65.0:
        shock_diag = f"⚡ 事件型單日急殺結構（最大單日 {worst_day:+.2f}% 佔近 5 日跌幅 {min(conc_ratio, 100.0):.0f}%，非全面連跌）"
    elif spx_wk < -1.5:
        shock_diag = f"🔻 趨勢性連續修正結構（近 5 日累積 {spx_wk:+.2f}%，賣壓分散於多日）"
    elif spx_wk > 1.5:
        shock_diag = f"🚀 多頭推進結構（近 5 日累積 {spx_wk:+.2f}%，最強單日 {best_day:+.2f}%）"
    else:
        shock_diag = f"⚖️ 震盪整理結構（近 5 日累積 {spx_wk:+.2f}%，單日區間 {worst_day:+.2f}%～{best_day:+.2f}%）"

    # 3. 利率 × 殖利率 × 油價背離分析
    tnx_row = by_key["TNX"]
    wti_row = by_key["WTI"]
    tnx_px = tnx_row["live_price"] if tnx_row["live_price"] is not None else tnx_row["base"]
    wti_px = wti_row["live_price"] if wti_row["live_price"] is not None else wti_row["base"]
    if tnx_px < 4.95 and wti_px < 80.0:
        div_signal = "📉 長債殖利率低於 4.95% 且油價低於 80（債市定價溫和／成長放緩，無通膨失控訊號）"
        div_tone = "wn"
    elif tnx_px >= 5.00 and wti_px >= 85.0:
        div_signal = "🔥 10Y 殖利率破 5% 且油價站上 85（通膨與利率雙重夾擊，壓抑科技股估值）"
        div_tone = "up"
    elif tnx_px >= 5.00:
        div_signal = "⚠️ 10Y 殖利率觸及／站上 5.0% 警戒線（油價溫和，但高利率仍牽制高估值成長股）"
        div_tone = "wn"
    else:
        div_signal = "⚖️ 殖利率與油價處區間拉鋸（持續緊盯美債 5.0% 與 WTI 80 關卡）"
        div_tone = "acc"

    # 4. 資金避險象限研判
    dxy_row = by_key["DXY"]
    jpy_row = by_key["JPY"]
    btc_row = by_key["BTC"]
    vix_row = by_key["VIX"]
    gold_row = by_key["GOLD"]
    sox_row = by_key["SOX"]

    dxy_px = dxy_row["live_price"] if dxy_row["live_price"] is not None else dxy_row["base"]
    jpy_px = jpy_row["live_price"] if jpy_row["live_price"] is not None else jpy_row["base"]
    btc_px = btc_row["live_price"] if btc_row["live_price"] is not None else btc_row["base"]
    vix_px = vix_row["live_price"] if vix_row["live_price"] is not None else vix_row["base"]

    if dxy_px >= 104.5 and tnx_px < 4.95:
        flow_diag = "💵 避險資金集中湧入「美元現金 ＋ 美債」，風險資產波動放大"
    elif btc_px >= 48000 and vix_px < 20.0:
        flow_diag = "🚀 風險偏好回溫，資金回流高 Beta 科技與加密資產"
    else:
        flow_diag = "⚖️ 跨資產資金分歧避險，美元與日圓匯率波動成為股市關鍵干擾因子"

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
        btc_guard = ("🟡 跌破 46,400（警戒轉弱區）", "wn")
    else:
        btc_guard = ("🔴 失守 46,000 關卡（全球風險流動性收緊）", "up")

    # 6. 即時未來事件（供動態台股紀律引用，不再寫死 12/18）
    next_events = get_live_macro_events(limit=5)
    next_ev_hint = (
        f"下個關鍵時點為 {next_events[0]['label']}（{next_events[0]['event']}）"
        if next_events
        else "留意美債 5.0% 與外資期貨籌碼變化"
    )

    # 7. 台股實戰防禦燈號轉譯
    if vix_px >= 25.0 or spx_px < 7000.0:
        tw_light = "🔴 紅燈高防禦（建議保留 35%～40% 防禦現金）"
        tw_rule = f"標普跌破 7,000 或 VIX 破 25，嚴禁早盤接刀與追高；{next_ev_hint}，靜待月線站穩再分批評估。"
    elif vix_px >= 20.0 or jpy_px >= 160.0 or tnx_px >= 5.00:
        tw_light = "🟡 黃燈警戒防禦（建議保留 30%～35% 防禦現金）"
        tw_rule = f"波動／匯率／利率指標偏緊，{next_ev_hint}；僅限現股零股 ROD 限價分批，絕不做空與零槓桿。"
    else:
        tw_light = "🟢 綠燈常態控管（建議保留 25%～30% 防禦現金）"
        tw_rule = f"跨市場波動受控，{next_ev_hint}；可依月線與 2.0×ATR 防守線分批布局基本面強勢股。"

    # 8. V11.7 誠實原則：任何判讀若用到未取得即時值的基準價，一律明確標示 ★待核對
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

    # 9. 即時生成的白話動態摘要（取代舊版 12/11 靜態文字）
    period_str = (
        f"{spx_dates[0]} – {spx_dates[-1]}（最新收盤 {latest_trade_date}）"
        if len(spx_dates) >= 2
        else f"最新市場日 {latest_trade_date}"
    )
    sox_str = (
        f"{sox_row['live_price']:,.1f}（單日 {_fmt_move(sox_row['day_pct'])}｜近 5 日 {_fmt_move(sox_row['week_pct'])}）"
        if live["SOX"]
        else "★待核對"
    )
    spx_ma_txt = (
        f"現價 {spx['live_price']:,.1f} {'站上' if spx['live_price'] >= spx['ma20'] else '低於'} 20 日均線（{spx['ma20']:,.1f}）"
        if (live["SPX"] and spx["ma20"] is not None)
        else "均線位階★待核對"
    )
    live_yield_oil = (
        f"10Y 美債即時 <b>{tnx_row['live_price']:.2f}%</b>（近 5 日 {_fmt_move(tnx_row['week_pct'])}）；"
        f"WTI 原油 <b>${wti_row['live_price']:.2f}</b>（近 5 日 {_fmt_move(wti_row['week_pct'])}）"
        + (f"｜布蘭特 <b>${brent_px:.2f}</b>（近 5 日 {_fmt_move(brent_wk)}）" if brent_px is not None else "")
        if (live["TNX"] and live["WTI"])
        else "10Y 美債或 WTI 原油部分即時報價★待核對，請點擊上方「刷新即時數據」重試。"
    )
    dxy_streak = dxy_row.get("week_streak", 0)
    dxy_streak_lbl = f"連漲 {dxy_streak} 週" if dxy_streak > 0 else (f"連跌 {abs(dxy_streak)} 週" if dxy_streak < 0 else "週線整理")
    live_money_flow = (
        f"美元 DXY <b>{dxy_row['live_price']:.2f}</b>（{dxy_streak_lbl}，近 5 日 {_fmt_move(dxy_row['week_pct'])}）｜"
        f"日圓 <b>{jpy_row['live_price']:.2f}</b>（近 5 日 {_fmt_move(jpy_row['week_pct'])}）｜"
        f"黃金 <b>${gold_row['live_price']:,.1f}</b>（近 5 日 {_fmt_move(gold_row['week_pct'])}）｜"
        f"BTC <b>${btc_row['live_price']:,.0f}</b>（近 5 日 {_fmt_move(btc_row['week_pct'])}）"
        if (live["DXY"] and live["JPY"] and live["GOLD"] and live["BTC"])
        else "部分匯率／商品即時報價★待核對（僅顯示已連線項，絕不以舊價填補）。"
    )

    return {
        "live": live,
        "live_count": sum(1 for v in live.values() if v),
        "total_count": len(live),
        "all_live": all(live.values()),
        "latest_trade_date": latest_trade_date,
        "live_period": period_str,
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M CST"),
        "bench_rows": bench_rows,
        "by_key": by_key,
        "shock_diag": shock_diag,
        "spx_ma_txt": spx_ma_txt,
        "sox_live_txt": sox_str,
        "div_signal": div_signal,
        "div_tone": div_tone,
        "live_yield_oil": live_yield_oil,
        "flow_diag": flow_diag,
        "live_money_flow": live_money_flow,
        "spx_px": spx_px,
        "spx_gap_7000": spx_gap_7000,
        "spx_guard": spx_guard,
        "btc_px": btc_px,
        "btc_gap_46k": btc_gap_46k,
        "btc_guard": btc_guard,
        "tw_light": tw_light,
        "tw_rule": tw_rule,
        "next_events": next_events,
    }


def render_compact_weekly_radar_strip() -> None:
    """精簡版全球關鍵防線與最新事件快覽（嵌入首頁美股抽屜，零佔位，100% 即時事件連動）."""
    _inject_macro_radar_css()
    snap = fetch_global_weekly_radar_snapshot()
    spx_txt, spx_tone = snap["spx_guard"]
    btc_txt, btc_tone = snap["btc_guard"]
    vix_row = snap["by_key"]["VIX"]
    jpy_row = snap["by_key"]["JPY"]

    # V11.7：即時值未取得時嚴格顯示 ★待核對，不再以 12/11 基準值冒充即時報價
    vix_txt = f"{vix_row['live_price']:.1f}" if vix_row["live_price"] is not None else "★待核對"
    jpy_txt = f"{jpy_row['live_price']:.1f}" if jpy_row["live_price"] is not None else "★待核對"
    live = snap.get("live", {})
    spx_val_txt = (
        f"{snap['spx_px']:,.1f} <span style=\"font-size:0.74rem;\">(距 7,000 {snap['spx_gap_7000']:+.2f}%)</span>"
        if live.get("SPX")
        else "★待核對"
    )
    btc_val_txt = (
        f"${snap['btc_px']:,.0f} <span style=\"font-size:0.74rem;\">(距 46,000 {snap['btc_gap_46k']:+.2f}%)</span>"
        if live.get("BTC")
        else "★待核對"
    )

    next_evs = snap.get("next_events") or get_live_macro_events(limit=3)
    if next_evs:
        ev_summary = " ｜ ".join(f"{e['label']} {e['event']}（{e.get('countdown', '')}）" for e in next_evs[:3])
        cal_html = f"<b>📆 近期關注時點（台灣時間）</b>：{ev_summary}"
    else:
        cal_note = calendar_status_note()
        cal_html = f"<b>{cal_note or '目前無待公布重大事件'}</b>"

    st.markdown(
        f"""
        <div class="mw-card">
            <div class="mw-hdr">
                <span>📅 全球關鍵防線與即時事件雷達</span>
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
    """完整版全球市場五維度即時週報雷達（掛載於 🏛️ 跨市研究台第 0 頁，全即時連線＋互動圖表）."""
    _inject_macro_radar_css()
    dark = _is_dark_mode()

    h_c1, h_c2 = st.columns([2.4, 1.0])
    with h_c1:
        st.markdown("#### 📅 全球跨市場五維度即時週報雷達（近 5 日結構 ✕ 資金流 ✕ 動態防線）")
    with h_c2:
        if st.button("🔄 刷新即時週報", use_container_width=True, key="mw_btn_refresh_all"):
            fetch_global_weekly_radar_snapshot.clear()
            st.rerun()

    with st.spinner("正在即時同步標普、費半、VIX、美債、美元、日圓、油金與 BTC 跨市數據..."):
        snap = fetch_global_weekly_radar_snapshot()

    # 頂部即時連線狀態列
    st.markdown(
        _mdui.live_status_strip_html(
            snap["live_count"],
            snap["total_count"],
            snap["latest_trade_date"],
            snap["updated_at"],
            dark=dark,
            subtitle="本頁數據與解讀皆依最新即時連線動態生成（每 3 分鐘自動更新，點右側按鈕立即重抓）",
        ),
        unsafe_allow_html=True,
    )

    # 1. 台股實戰轉譯定調卡
    tw_badge = snap["tw_light"].split("（")[0]
    tw_pill_cls = "mw-pill-up" if "紅燈" in tw_badge else ("mw-pill-dn" if "綠燈" in tw_badge else "mw-pill-wn")
    st.markdown(
        f"""
        <div class="mw-card cl-enter">
            <div class="mw-hdr">
                <span>🧭 即時跨市訊號 ➔ 台股防禦定調</span>
                <span class="mw-pill {tw_pill_cls}">{tw_badge}</span>
            </div>
            <div class="mw-line-item"><b>🛡️ 總控指令</b>：{snap['tw_light']}</div>
            <div class="mw-line-item"><b>📌 即時操作紀律</b>：{snap['tw_rule']}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 2. 視覺互動雙圖：S&P 500 近 5 日衝擊柱狀圖 ＋ 全球 9 大資產即時動能橫條圖
    spx_row = snap["by_key"]["SPX"]
    c_left, c_right = st.columns([1.0, 1.25])
    with c_left:
        fig_spx = _mdui.plotly_spx_5d_shock_fig(
            spx_row.get("daily_dates") or [],
            spx_row.get("daily_rets") or [],
            dark=dark,
        )
        if fig_spx is not None:
            st.plotly_chart(fig_spx, width="stretch", config={"displayModeBar": False})
        else:
            st.info("S&P 500 近 5 日走勢★待核對（請點擊上方刷新按鈕重試）。")
    with c_right:
        fig_9 = _mdui.plotly_global_9assets_fig(snap["bench_rows"], dark=dark)
        if fig_9 is not None:
            st.plotly_chart(fig_9, width="stretch", config={"displayModeBar": False})
        else:
            st.info("全球 9 大資產即時動能★待核對。")

    # 3. 即時五維度動態文字拆解（100% 由最新即時數據生成，無過期 12/11 靜態文本）
    dxy_row = snap["by_key"]["DXY"]
    dxy_streak = dxy_row.get("week_streak", 0)
    dxy_streak_lbl = f"連漲 {dxy_streak} 週" if dxy_streak > 0 else (f"連跌 {abs(dxy_streak)} 週" if dxy_streak < 0 else "整理中")

    st.markdown(
        f"""
        <div class="mw-card cl-enter">
            <div class="mw-hdr">
                <span>1️⃣ 即時近 5 日美股與半導體結構（{snap['live_period']}）</span>
                <span class="mw-pill mw-pill-acc">即時運算</span>
            </div>
            <div class="mw-line-item"><b>📊 標普波動結構</b>：{snap['shock_diag']}</div>
            <div class="mw-line-item"><b>📈 標普均線位階</b>：{snap['spx_ma_txt']}</div>
            <div class="mw-line-item"><b>🔌 費城半導體（台股領先指標）</b>：{snap['sox_live_txt']}</div>
        </div>

        <div class="mw-card cl-enter">
            <div class="mw-hdr">
                <span>2️⃣ 即時殖利率 × 油價背離 ＆ 跨資產資金流向</span>
                <span class="mw-pill mw-pill-{snap['div_tone']}">即時跨市監控</span>
            </div>
            <div class="mw-line-item"><b>📉 利率油價訊號</b>：{snap['div_signal']}</div>
            <div class="mw-line-item"><b>🛢️ 即時數據拆解</b>：{snap['live_yield_oil']}</div>
            <div class="mw-line-item"><b>💵 資金避險象限</b>：{snap['flow_diag']}（DXY 週線：{dxy_streak_lbl}）</div>
            <div class="mw-line-item"><b>🌐 匯率・黃金・BTC 即時</b>：{snap['live_money_flow']}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 4. 兩大關鍵防守位即時動態進度卡（修掉離線時誤顯示基準價的 bug，並加入動態 20MA/60MA）
    spx_txt, spx_tone = snap["spx_guard"]
    btc_txt, btc_tone = snap["btc_guard"]
    btc_row = snap["by_key"]["BTC"]
    d_c1, d_c2 = st.columns(2)
    with d_c1:
        st.markdown(
            _mdui.defense_card_html(
                "標普 500 關鍵防線（7,000 / 7,037）",
                spx_row["live_price"],
                7000.0,
                7037.0,
                prefix="",
                fmt=",.1f",
                guard_text=spx_txt,
                guard_tone=spx_tone,
                ma20=spx_row.get("ma20"),
                ma60=spx_row.get("ma60"),
                note="守穩 7,000 與 20MA 屬健康多頭／洗盤；有效跌破 7,000 警戒機構減倉。",
                dark=dark,
            ),
            unsafe_allow_html=True,
        )
    with d_c2:
        st.markdown(
            _mdui.defense_card_html(
                "BTC 風險流動性防線（46,000 / 46,400）",
                btc_row["live_price"],
                46000.0,
                46400.0,
                prefix="$",
                fmt=",.0f",
                guard_text=btc_txt,
                guard_tone=btc_tone,
                ma20=btc_row.get("ma20"),
                ma60=btc_row.get("ma60"),
                note="BTC 為全球高風險流動性領先指標，同步觀察即時 20MA／60MA 支撐力道。",
                dark=dark,
            ),
            unsafe_allow_html=True,
        )

    # 5. 即時未來總經與休市事件倒數時間軸（自動排除已過期 12/16-12/18 事件）
    st.markdown("##### 📅 3️⃣ 近期全球總經數據與台美休市倒數時間軸（台灣時間）")
    st.markdown(
        _mdui.upcoming_events_html(snap.get("next_events") or get_live_macro_events(), dark=dark),
        unsafe_allow_html=True,
    )

    # 6. 全球 9 大資產完整即時報價表（以單日% / 近5日% / 週線連漲跌 / 資料日期為主）
    st.markdown(f"##### 📋 4️⃣ 全球 9 大跨市場資產即時報價明細（最新日 {snap['latest_trade_date']}）")
    tbl_rows = []
    for r in snap["bench_rows"]:
        fmt = r["fmt"]
        unit = r["unit"]
        base_str = f"{unit}{format(r['base'], fmt)}" if unit != "%" else f"{format(r['base'], fmt)}%"
        if r["live_price"] is not None:
            live_str = f"{unit}{format(r['live_price'], fmt)}" if unit != "%" else f"{format(r['live_price'], fmt)}%"
            day_str = f"{r['day_pct']:+.2f}%" if r["day_pct"] is not None else "★待核對"
            wk_str = f"{r['week_pct']:+.2f}%" if r["week_pct"] is not None else "★待核對"
            diff_str = f"{r['vs_base_pct']:+.2f}%" if r["vs_base_pct"] is not None else "—"
            stk = r.get("week_streak", 0)
            stk_str = f"連漲 {stk} 週" if stk > 0 else (f"連跌 {abs(stk)} 週" if stk < 0 else "平盤")
        else:
            live_str = day_str = wk_str = diff_str = stk_str = "★待核對"
        tbl_rows.append(
            {
                "指標資產": r["name"],
                "最新即時價": live_str,
                "單日%": day_str,
                "近 5 日%": wk_str,
                "週線動能": stk_str,
                "資料日期": r["last_date"],
                f"vs {WEEKLY_BASELINE_DATE}": diff_str,
                "觀察重點": r["note"],
            }
        )
    st.dataframe(pd.DataFrame(tbl_rows), use_container_width=True, hide_index=True)

    # 7. 歷史週報存檔折疊區（保留 12/07–12/11 歷史記錄，明確標示已過期不干擾即時畫面）
    if events_calendar_expired():
        with st.expander(f"📜 歷史週報存檔（{WEEKLY_MACRO_CONTEXT['period']} — 已過期，不是本週行情）", expanded=False):
            st.caption(f"⚠️ 下方文字是 {WEEKLY_MACRO_CONTEXT['period']} 那一週的週報整理，已過期，不是本週行情；僅供回顧對照。")
            st.markdown(
                f"- **聯準會決議**：{WEEKLY_MACRO_CONTEXT['fed_rate']}；{WEEKLY_MACRO_CONTEXT['dot_plot']}\n"
                f"- **美國 11 月 CPI**：{WEEKLY_MACRO_CONTEXT['cpi_nov']}\n"
                f"- **急殺導火線**：{WEEKLY_MACRO_CONTEXT['catalyst']}\n"
                f"- **利率油價筆記**：{WEEKLY_MACRO_CONTEXT['yield_oil']}\n"
                f"- **資金流向筆記**：{WEEKLY_MACRO_CONTEXT['money_flow']}"
            )
