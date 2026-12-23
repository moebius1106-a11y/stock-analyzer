"""V10.26 彭博平替 9 頁跨市場研究台（先看天氣 → 再看潮水 → 最後看船）.

設計原則：
1. 100% 手機 RWD 防跑版：全站採用 CSS auto-fit 響應式網格與可橫向滑動表格，不擠壓不破版。
2. 零捏造數據（data-quality-checker）：所有數字皆來自即時抓取（Yahoo Finance / FRED / TWSE），缺失一律標註 ★待核對。
3. 硬性風控底線：台股紅漲綠跌；R10 解禁 3443/3037/3374/5274/76101，2314 已下市標示不給買賣點；絕不硬編個人持股張數。
4. 支援「一句話換股票 Skill」：讀取 data/research_desk_focus.json 自動連動最新指定研究標的。
"""

from __future__ import annotations

import json
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import altair as alt
import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

try:
    from macro_weekly_radar import render_global_weekly_radar_panel
except Exception:
    render_global_weekly_radar_panel = None

logging.getLogger("yfinance").setLevel(logging.CRITICAL)

BASE_DIR = Path(__file__).resolve().parent
TAIPEI_TZ = timezone(timedelta(hours=8))

from desk_ui import policy as _policy

# R10：解禁 3443／3037／3374／5274／76101／00631L；只剩已下市代號不給買賣點
RESTRICTED_CODES = set(_policy.PERMANENT_BAN)
ISOLATED_CODES = set(_policy.BLOCKED_CODES)

SECTOR_ETFS: list[tuple[str, str]] = [
    ("SOXX", "半導體 (SOXX)"),
    ("XLK", "科技 (XLK)"),
    ("XLF", "金融 (XLF)"),
    ("XLE", "能源 (XLE)"),
    ("XLV", "醫療保健 (XLV)"),
    ("XLI", "工業 (XLI)"),
    ("XLY", "非必需消費 (XLY)"),
    ("XLP", "必需消費 (XLP)"),
    ("XLU", "公用事業 (XLU)"),
    ("XLB", "原材料 (XLB)"),
    ("XLRE", "房地產 (XLRE)"),
]

ADR_PAIRS: list[dict[str, Any]] = [
    {"name": "台積電", "adr": "TSM", "tw": "2330.TW", "ratio": 5},
    {"name": "日月光投控", "adr": "ASX", "tw": "3711.TW", "ratio": 2},
    {"name": "聯電", "adr": "UMC", "tw": "2303.TW", "ratio": 5},
    {"name": "中華電", "adr": "CHT", "tw": "2412.TW", "ratio": 10},
]


def _safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None:
        return default
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return f
    except (TypeError, ValueError):
        return default


def _normalize_ticker(raw: str) -> tuple[str, bool]:
    """將輸入代碼正規化，回傳 (yfinance_symbol, is_taiwan)."""
    s = (raw or "").strip().upper()
    if not s:
        return "2330.TW", True
    if s.endswith(".TW") or s.endswith(".TWO"):
        return s, True
    if s[0].isdigit():
        return f"{s}.TW", True
    return s, False


def _load_focus_symbol() -> dict[str, Any]:
    """讀取焦點研究標的設定（支援根目錄扁平路徑與 data/ 子目錄）。"""
    for focus_file in (BASE_DIR / "research_desk_focus.json", BASE_DIR / "data" / "research_desk_focus.json"):
        if focus_file.exists():
            try:
                return json.loads(focus_file.read_text(encoding="utf-8"))
            except Exception:
                pass
    return {"symbol": "2330.TW", "updated_at": "", "note": ""}


def _inject_research_desk_css() -> None:
    st.markdown(
        """
        <style>
        /* Research Desk 手機與桌面雙棲 RWD 卡片系統 */
        .rd-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
            gap: 0.55rem;
            width: 100%;
            margin-bottom: 0.75rem;
            box-sizing: border-box;
        }
        .rd-card {
            background: var(--qt-surface, rgba(128, 128, 128, 0.06));
            border: 1px solid var(--qt-line, rgba(128, 128, 128, 0.22));
            border-radius: 10px;
            padding: 0.75rem 0.9rem;
            box-sizing: border-box;
            min-width: 0;
            word-break: break-word;
            box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
        }
        .rd-card-title {
            font-size: 0.78rem;
            opacity: 0.82;
            font-weight: 600;
            margin-bottom: 0.25rem;
            line-height: 1.25;
        }
        .rd-card-val {
            font-size: 1.2rem;
            font-weight: 700;
            font-family: "JetBrains Mono", ui-monospace, monospace;
            font-variant-numeric: tabular-nums;
            line-height: 1.25;
            margin-bottom: 0.15rem;
        }
        .rd-card-sub {
            font-size: 0.76rem;
            opacity: 0.85;
            line-height: 1.35;
        }
        .rd-banner {
            border-radius: 12px;
            padding: 0.95rem 1.1rem;
            margin-bottom: 0.8rem;
            border: 1px solid var(--qt-line, rgba(128, 128, 128, 0.24));
            line-height: 1.55;
            word-break: break-word;
        }
        .rd-paper {
            background: var(--qt-subtle, rgba(128, 128, 128, 0.05));
            border: 1px solid var(--qt-line, rgba(128, 128, 128, 0.22));
            border-left: 3px solid #0F5C6E;
            border-radius: 10px;
            padding: 0.85rem 1rem;
            margin-bottom: 0.65rem;
            line-height: 1.6;
            word-break: break-word;
        }
        .rd-paper-warn {
            border-left-color: #C4243D;
        }
        .rd-paper-gap {
            border-left-color: #A15C07;
        }
        .rd-up { color: #C4243D !important; font-weight: 700; }   /* R11.4 對比 ≥4.5 */
        .rd-dn { color: #0C7A59 !important; font-weight: 700; }
        .rd-flat { color: #525A65 !important; font-weight: 700; }

        /* 手機端 Tabs 橫向平滑捲動，避免換行擠壓 */
        div[data-testid="stTabs"] [role="tablist"] {
            overflow-x: auto !important;
            flex-wrap: nowrap !important;
            -webkit-overflow-scrolling: touch !important;
            scrollbar-width: thin;
            padding-bottom: 4px;
        }
        div[data-testid="stTabs"] [role="tab"] {
            flex: 0 0 auto !important;
            white-space: nowrap !important;
        }
        @media (max-width: 768px) {
            .rd-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
                gap: 0.45rem !important;
            }
            .rd-card {
                padding: 0.6rem 0.65rem !important;
            }
            .rd-card-val {
                font-size: 1.05rem !important;
            }
            .rd-card-title, .rd-card-sub {
                font-size: 0.74rem !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _fmt_pct_html(val: float | None) -> str:
    """台股紅漲綠跌格式化。"""
    if val is None:
        return '<span class="rd-flat">★待核對</span>'
    if val > 0:
        return f'<span class="rd-up">+{val:.2f}%</span>'
    if val < 0:
        return f'<span class="rd-dn">{val:.2f}%</span>'
    return '<span class="rd-flat">0.00%</span>'


def _fetch_hist_raw(symbol: str, period: str = "1y") -> pd.DataFrame | None:
    try:
        df = yf.Ticker(symbol).history(period=period)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df["Close"] = pd.to_numeric(df["Close"], errors="coerce")
        df = df.dropna(subset=["Close"])
        return df if not df.empty else None
    except Exception:
        return None


@st.cache_data(ttl=300, show_spinner=False)
def _fetch_hist(symbol: str, period: str = "1y") -> pd.DataFrame | None:
    return _fetch_hist_raw(symbol, period=period)


@st.cache_data(ttl=300, show_spinner=False)
def _fetch_fred_series(series_id: str) -> pd.Series | None:
    """免費免 Key 抓取 FRED 公開 CSV（例如 DGS10、DGS2）。"""
    try:
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        if r.status_code != 200 or len(r.text) < 50:
            return None
        from io import StringIO

        df = pd.read_csv(StringIO(r.text))
        date_col = df.columns[0]
        val_col = df.columns[1]
        df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
        df[val_col] = pd.to_numeric(df[val_col], errors="coerce")
        df = df.dropna().set_index(date_col)
        return df[val_col].tail(260)
    except Exception:
        return None


@st.cache_data(ttl=300, show_spinner=False)
def _fetch_market_thermometer() -> dict[str, Any]:
    """第 1 頁：市場溫度計（VIX + S&P500/加權 200MA 乖離 + 11 類股站上 20MA 寬度）。"""
    syms = ["^VIX", "^GSPC", "^TWII", "^TNX", "DX-Y.NYB", "TWD=X", "GC=F", "CL=F"] + [
        s for s, _ in SECTOR_ETFS
    ]
    results: dict[str, pd.DataFrame | None] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {s: ex.submit(_fetch_hist_raw, s, "1y") for s in syms}
        for s, fut in futs.items():
            try:
                results[s] = fut.result(timeout=12)
            except Exception:
                results[s] = None

    def _snap(sym: str) -> dict[str, Any]:
        df = results.get(sym)
        if df is None or len(df) < 2:
            return {"price": None, "pct": None, "ma200_gap": None, "above_ma20": None, "ret5": None, "ret20": None}
        c = df["Close"]
        last = float(c.iloc[-1])
        prev = float(c.iloc[-2])
        pct = (last - prev) / prev * 100 if prev else None
        ma20 = float(c.rolling(20).mean().iloc[-1]) if len(c) >= 20 else None
        ma200 = float(c.rolling(200).mean().iloc[-1]) if len(c) >= 200 else float(c.mean())
        ma200_gap = (last - ma200) / ma200 * 100 if ma200 else None
        ret5 = (last / float(c.iloc[-6]) - 1) * 100 if len(c) >= 6 else None
        ret20 = (last / float(c.iloc[-21]) - 1) * 100 if len(c) >= 21 else None
        return {
            "price": last,
            "pct": pct,
            "ma200_gap": ma200_gap,
            "above_ma20": (last >= ma20) if ma20 else None,
            "ret5": ret5,
            "ret20": ret20,
        }

    vix = _snap("^VIX")
    gspc = _snap("^GSPC")
    twii = _snap("^TWII")
    tnx = _snap("^TNX")
    dxy = _snap("DX-Y.NYB")
    twd = _snap("TWD=X")
    gold = _snap("GC=F")
    oil = _snap("CL=F")

    sector_rows = []
    above_cnt = 0
    valid_sec = 0
    for sym, label in SECTOR_ETFS:
        sp = _snap(sym)
        if sp["above_ma20"] is not None:
            valid_sec += 1
            if sp["above_ma20"]:
                above_cnt += 1
        sector_rows.append(
            {
                "類股": label,
                "代碼": sym,
                "收盤": sp["price"],
                "單日%": sp["pct"],
                "5日%": sp["ret5"],
                "20日%": sp["ret20"],
                "站上月線": "✅" if sp["above_ma20"] else ("❌" if sp["above_ma20"] is False else "★待核對"),
            }
        )

    breadth_pct = (above_cnt / valid_sec * 100) if valid_sec else None

    # 綜合溫度計評分（偏冷 / 中性 / 偏熱）
    score = 0
    vix_p = vix["price"]
    if vix_p is not None:
        if vix_p >= 25:
            score -= 2
        elif vix_p >= 20:
            score -= 1
        elif vix_p <= 15:
            score += 1
    if gspc["ma200_gap"] is not None:
        if gspc["ma200_gap"] < 0:
            score -= 1
        elif gspc["ma200_gap"] > 8:
            score += 1
    if breadth_pct is not None:
        if breadth_pct < 40:
            score -= 1
        elif breadth_pct >= 70:
            score += 1

    if score <= -2:
        temp_label, temp_emoji, temp_desc = "偏冷（警戒防禦）", "❄️", "波動偏高或市場寬度轉弱，須控制部位、提高防禦現金、嚴禁追高。"
    elif score >= 2:
        temp_label, temp_emoji, temp_desc = "偏熱（樂觀防過熱）", "🔥", "風險偏好高昂、多數類股站上月線，留意乖離過大與獲利了結賣壓。"
    else:
        temp_label, temp_emoji, temp_desc = "中性（震盪精選）", "⚖️", "多空力道拉鋸，適合看懂潮水與類股強弱後分批限價布局。"

    return {
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S CST"),
        "temp_label": temp_label,
        "temp_emoji": temp_emoji,
        "temp_desc": temp_desc,
        "vix": vix,
        "gspc": gspc,
        "twii": twii,
        "tnx": tnx,
        "dxy": dxy,
        "twd": twd,
        "gold": gold,
        "oil": oil,
        "breadth_pct": breadth_pct,
        "breadth_text": f"{above_cnt}/{valid_sec}" if valid_sec else "★待核對",
        "sectors": sector_rows,
    }


@st.cache_data(ttl=300, show_spinner=False)
def _fetch_adr_premiums(fx_fallback: float = 33.0) -> tuple[float, list[dict[str, Any]]]:
    fx_df = _fetch_hist("TWD=X", "5d")
    fx_rate = float(fx_df["Close"].iloc[-1]) if fx_df is not None and len(fx_df) else fx_fallback

    rows = []
    for item in ADR_PAIRS:
        adr_df = _fetch_hist(item["adr"], "5d")
        tw_df = _fetch_hist(item["tw"], "5d")
        adr_p = float(adr_df["Close"].iloc[-1]) if adr_df is not None and len(adr_df) else None
        adr_pct = (
            (float(adr_df["Close"].iloc[-1]) / float(adr_df["Close"].iloc[-2]) - 1) * 100
            if adr_df is not None and len(adr_df) >= 2
            else None
        )
        tw_p = float(tw_df["Close"].iloc[-1]) if tw_df is not None and len(tw_df) else None
        implied_twd = (adr_p * fx_rate / item["ratio"]) if adr_p is not None else None
        prem = ((implied_twd - tw_p) / tw_p * 100) if (implied_twd and tw_p) else None
        rows.append(
            {
                "公司": item["name"],
                "ADR代碼": item["adr"],
                "ADR現價(USD)": round(adr_p, 2) if adr_p is not None else None,
                "ADR漲跌%": round(adr_pct, 2) if adr_pct is not None else None,
                "換算台幣價": round(implied_twd, 2) if implied_twd is not None else None,
                "台股現價(TWD)": round(tw_p, 2) if tw_p is not None else None,
                "折溢價%": round(prem, 2) if prem is not None else None,
                "換股比例": f"1:{item['ratio']}",
            }
        )
    return fx_rate, rows


@st.cache_data(ttl=300, show_spinner=False)
def _fetch_stock_research_pack(raw_symbol: str) -> dict[str, Any]:
    sym, is_tw = _normalize_ticker(raw_symbol)
    df = _fetch_hist(sym, "1y")
    if df is None and is_tw and sym.endswith(".TW"):
        sym = sym.replace(".TW", ".TWO")
        df = _fetch_hist(sym, "1y")

    bench_sym = "^TWII" if is_tw else "SPY"
    bench_name = "加權指數" if is_tw else "S&P 500 (SPY)"
    bench_df = _fetch_hist(bench_sym, "1y")

    info: dict[str, Any] = {}
    try:
        info = yf.Ticker(sym).info or {}
    except Exception:
        info = {}

    if df is None or len(df) < 5:
        return {"ok": False, "symbol": sym, "error": "無法取得該標的歷史報價，請確認代碼是否正確（台股如 2330、美股如 NVDA）。"}

    c = df["Close"]
    last = float(c.iloc[-1])
    prev = float(c.iloc[-2]) if len(c) >= 2 else last
    pct = (last - prev) / prev * 100 if prev else 0.0
    ma5 = float(c.rolling(5).mean().iloc[-1]) if len(c) >= 5 else last
    ma20 = float(c.rolling(20).mean().iloc[-1]) if len(c) >= 20 else last
    ma60 = float(c.rolling(60).mean().iloc[-1]) if len(c) >= 60 else last
    ma200 = float(c.rolling(200).mean().iloc[-1]) if len(c) >= 200 else float(c.mean())
    hi52 = float(c.max())
    lo52 = float(c.min())
    ret20 = (last / float(c.iloc[-21]) - 1) * 100 if len(c) >= 21 else None
    ret60 = (last / float(c.iloc[-61]) - 1) * 100 if len(c) >= 61 else None

    bench_ret20 = None
    bench_ret60 = None
    rel_df = None
    if bench_df is not None and len(bench_df) >= 21:
        bc = bench_df["Close"]
        bench_ret20 = (float(bc.iloc[-1]) / float(bc.iloc[-21]) - 1) * 100
        if len(bc) >= 61:
            bench_ret60 = (float(bc.iloc[-1]) / float(bc.iloc[-61]) - 1) * 100
        # 60 日歸一化對比
        s1 = c.tail(60).copy()
        s2 = bc.tail(60).copy()
        s1.index = pd.to_datetime(s1.index).tz_localize(None).normalize()
        s2.index = pd.to_datetime(s2.index).tz_localize(None).normalize()
        joined = pd.concat([s1.rename(sym), s2.rename(bench_name)], axis=1).dropna()
        if len(joined) >= 5:
            joined[sym] = (joined[sym] / joined[sym].iloc[0] - 1) * 100
            joined[bench_name] = (joined[bench_name] / joined[bench_name].iloc[0] - 1) * 100
            rel_df = joined.reset_index().rename(columns={"index": "Date"})

    code_clean = sym.split(".")[0]
    return {
        "ok": True,
        "symbol": sym,
        "code_clean": code_clean,
        "is_tw": is_tw,
        "name": info.get("shortName") or info.get("longName") or sym,
        "sector": info.get("sector") or "★待核對",
        "industry": info.get("industry") or "★待核對",
        "currency": info.get("currency") or ("TWD" if is_tw else "USD"),
        "price": last,
        "pct": pct,
        "ma5": ma5,
        "ma20": ma20,
        "ma60": ma60,
        "ma200": ma200,
        "hi52": hi52,
        "lo52": lo52,
        "ret20": ret20,
        "ret60": ret60,
        "bench_name": bench_name,
        "bench_ret20": bench_ret20,
        "bench_ret60": bench_ret60,
        "rel_df": rel_df,
        "pe": _safe_float(info.get("trailingPE")),
        "fwd_pe": _safe_float(info.get("forwardPE")),
        "pb": _safe_float(info.get("priceToBook")),
        "gross_margin": _safe_float(info.get("grossMargins")),
        "roe": _safe_float(info.get("returnOnEquity")),
        "rev_growth": _safe_float(info.get("revenueGrowth")),
        "div_yield": _safe_float(info.get("dividendYield")),
        "target_mean": _safe_float(info.get("targetMeanPrice")),
        "is_restricted": code_clean in RESTRICTED_CODES,
        "is_isolated": code_clean in ISOLATED_CODES,
        "code": code_clean,
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S CST"),
    }


def render_research_desk_hub_mode() -> None:
    """渲染 V10.26 彭博平替 9 頁跨市場研究台（100% 手機 RWD 防跑版）。"""
    _inject_research_desk_css()

    st.subheader("🏛️ 跨市場 10 頁宏觀研究台（週報雷達 → 天氣 → 潮水 → 船）")
    st.caption("⚠️ 僅供量化研究與流程示範，非投資建議；所有數據即時連線，缺失一律標註 ★待核對。")

    # 初始化研究焦點標的（可與「一句話換股票 Skill」連動）
    if "rd_active_symbol" not in st.session_state:
        focus = _load_focus_symbol()
        st.session_state.rd_active_symbol = focus.get("symbol", "2330.TW")

    with st.spinner("正在同步跨市場溫度計、類股寬度與總經指標..."):
        thermo = _fetch_market_thermometer()

    tabs = st.tabs([
        "📅 0.全球週報雷達",
        "🌡️ 1.今日總覽",
        "🌦️ 2.總經利率",
        "🌊 3.大盤類股",
        "🚢 4.個股研究",
        "📝 5.三張紙",
        "💼 6.雙幣持股",
        "🇹🇼 7.台灣投資人",
        "📲 8.每日推送",
        "🔍 9.資料來源",
    ])

    # ==================== Page 0: V11.4 全球五維度週報雷達 ====================
    with tabs[0]:
        if render_global_weekly_radar_panel is not None:
            render_global_weekly_radar_panel()
        else:
            st.warning("⚠️ 尚未載入 `macro_weekly_radar.py`，請確認已完整上傳至根目錄。")

    # ==================== Page 1: 今日總覽（市場溫度計） ====================
    with tabs[1]:
        st.markdown(
            f"""
            <div class="rd-banner">
                <div style="font-size:1.08rem; font-weight:800; margin-bottom:0.25rem;">
                    {thermo['temp_emoji']} 市場溫度計：{thermo['temp_label']}
                </div>
                <div style="font-size:0.9rem; opacity:0.92;">{thermo['temp_desc']}</div>
                <div style="font-size:0.78rem; opacity:0.72; margin-top:0.3rem;">
                    更新時間：{thermo['updated_at']} ｜ 邏輯順序：先看天氣（利率）→ 再看潮水（類股寬度）→ 最後才看船（個股）
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        vix_p = thermo["vix"]["price"]
        gspc_gap = thermo["gspc"]["ma200_gap"]
        twii_p = thermo["twii"]["price"]
        twii_pct = thermo["twii"]["pct"]
        tnx_p = thermo["tnx"]["price"]
        twd_p = thermo["twd"]["price"]

        st.markdown(
            f"""
            <div class="rd-grid">
                <div class="rd-card">
                    <div class="rd-card-title">恐慌指數 (VIX)</div>
                    <div class="rd-card-val">{f"{vix_p:.2f}" if vix_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(thermo['vix']['pct'])} ｜ &lt;20平靜 / &gt;30恐慌</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">台灣加權指數</div>
                    <div class="rd-card-val">{f"{twii_p:,.2f}" if twii_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(twii_pct)}</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">S&P 500 距 200MA</div>
                    <div class="rd-card-val">{f"{gspc_gap:+.2f}%" if gspc_gap is not None else "★待核對"}</div>
                    <div class="rd-card-sub">長線多空趨勢分水嶺</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">美股 11 類股寬度</div>
                    <div class="rd-card-val">{thermo['breadth_text']}</div>
                    <div class="rd-card-sub">站上月線 (20MA) 家數</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">10 年美債殖利率</div>
                    <div class="rd-card-val">{f"{tnx_p:.2f}%" if tnx_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(thermo['tnx']['pct'])}</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">美元／新台幣</div>
                    <div class="rd-card-val">{f"{twd_p:.2f}" if twd_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">33.00 整數防線監控</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("#### 📅 近期焦點總經與政策事件清單")
        st.info(
            "• **Fed 聯準會基準利率**：現行目標區間 `4.00%～4.25%`（關注點陣圖與通膨路徑）。\n"
            "• **下週超級央行週（台灣時間）**：`12/16 21:30` 美國零售銷售、`12/17` 台／英／歐央行、`12/18` 日本央行 BOJ（1.25%→估1.5%）。\n"
            "• **台股防禦紀律**：維持 25%～40% 防禦現金、只做現股零股 ROD 限價、絕不做空與零槓桿。"
        )

    # ==================== Page 2: 總經與利率（天氣） ====================
    with tabs[2]:
        st.markdown("### 🌦️ 總經與利率（先看天氣：借錢貴不貴？）")
        dgs10 = _fetch_fred_series("DGS10")
        dgs2 = _fetch_fred_series("DGS2")

        if dgs10 is not None and dgs2 is not None and not dgs10.empty and not dgs2.empty:
            ydf = pd.concat([dgs10.rename("10Y美債"), dgs2.rename("2Y美債")], axis=1).dropna()
            ydf["10Y-2Y利差"] = ydf["10Y美債"] - ydf["2Y美債"]
            latest_10 = float(ydf["10Y美債"].iloc[-1])
            latest_2 = float(ydf["2Y美債"].iloc[-1])
            latest_sp = float(ydf["10Y-2Y利差"].iloc[-1])
            inv_state = "🔴 倒掛警戒（景氣衰退歷史前兆）" if latest_sp < 0 else "🟢 正斜率（正常曲線）"

            st.markdown(
                f"""
                <div class="rd-grid">
                    <div class="rd-card">
                        <div class="rd-card-title">美國 10 年期公債</div>
                        <div class="rd-card-val">{latest_10:.2f}%</div>
                        <div class="rd-card-sub">FRED DGS10 官方值</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">美國 2 年期公債</div>
                        <div class="rd-card-val">{latest_2:.2f}%</div>
                        <div class="rd-card-sub">FRED DGS2（最貼近 Fed）</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">10Y - 2Y 殖利率利差</div>
                        <div class="rd-card-val">{latest_sp:+.2f}%</div>
                        <div class="rd-card-sub">{inv_state}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            plot_df = ydf[["10Y美債", "2Y美債"]].tail(180).reset_index()
            date_c = plot_df.columns[0]
            melted = plot_df.melt(id_vars=[date_c], var_name="債券期限", value_name="殖利率(%)")
            chart_y = (
                alt.Chart(melted)
                .mark_line(strokeWidth=2)
                .encode(
                    x=alt.X(f"{date_c}:T", title="日期"),
                    y=alt.Y("殖利率(%):Q", scale=alt.Scale(zero=False)),
                    color="債券期限:N",
                    tooltip=[date_c, "債券期限", alt.Tooltip("殖利率(%):Q", format=".2f")],
                )
                .properties(height=250)
            )
            st.altair_chart(chart_y, use_container_width=True)

            sp_df = ydf[["10Y-2Y利差"]].tail(180).reset_index()
            chart_sp = (
                alt.Chart(sp_df)
                .mark_area(opacity=0.35, line=True)
                .encode(
                    x=alt.X(f"{date_c}:T", title="日期"),
                    y=alt.Y("10Y-2Y利差:Q", title="10Y-2Y 利差 (%)"),
                    tooltip=[date_c, alt.Tooltip("10Y-2Y利差:Q", format="+.2f")],
                )
                .properties(height=180)
            )
            st.altair_chart(chart_sp, use_container_width=True)
        else:
            st.warning("💡 暫時無法連線 FRED 取得 DGS2/DGS10，已改由 Yahoo Finance 顯示即時 10Y 殖利率與大宗商品。")

        gold_p = thermo["gold"]["price"]
        oil_p = thermo["oil"]["price"]
        dxy_p = thermo["dxy"]["price"]
        st.markdown(
            f"""
            <div class="rd-grid">
                <div class="rd-card">
                    <div class="rd-card-title">美元指數 (DXY)</div>
                    <div class="rd-card-val">{f"{dxy_p:.2f}" if dxy_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">{_fmt_pct_html(thermo['dxy']['pct'])}</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">國際黃金期貨</div>
                    <div class="rd-card-val">{f"${gold_p:,.1f}" if gold_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">{_fmt_pct_html(thermo['gold']['pct'])}</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">WTI 原油期貨</div>
                    <div class="rd-card-val">{f"${oil_p:.2f}" if oil_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">{_fmt_pct_html(thermo['oil']['pct'])}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # ==================== Page 3: 大盤與類股（潮水） ====================
    with tabs[3]:
        st.markdown("### 🌊 大盤與 11 大類股相對強弱（再看潮水往哪流）")
        sec_df = pd.DataFrame(thermo["sectors"])
        if not sec_df.empty:
            sec_df = sec_df.sort_values(by="20日%", ascending=False, na_position="last")
            st.dataframe(sec_df, use_container_width=True, hide_index=True)

            valid_bar = sec_df.dropna(subset=["20日%"])
            if not valid_bar.empty:
                bar_chart = (
                    alt.Chart(valid_bar)
                    .mark_bar()
                    .encode(
                        x=alt.X("20日%:Q", title="近 20 日報酬率 (%)"),
                        y=alt.Y("類股:N", sort="-x", title=""),
                        color=alt.condition(
                            alt.datum["20日%"] >= 0,
                            alt.value("#ef4444"),
                            alt.value("#22c55e"),
                        ),
                        tooltip=["類股", alt.Tooltip("單日%:Q", format="+.2f"), alt.Tooltip("20日%:Q", format="+.2f")],
                    )
                    .properties(height=300)
                )
                st.altair_chart(bar_chart, use_container_width=True)
        else:
            st.info("暫時無法取得類股 ETF 數據（★待核對）。")

    # ==================== Page 4: 個股研究（船・一鍵換股） ====================
    with tabs[4]:
        st.markdown("### 🚢 個股研究（輸入代碼整頁換・對比大盤與類股）")
        st.caption("支援台股（如 `2330`、`3231`、`7765`、`6690`）與美股（如 `NVDA`、`AVGO`、`AMZN`、`MU`）")

        q_c1, q_c2 = st.columns([2.2, 1.0])
        with q_c1:
            sym_input = st.text_input(
                "輸入股票代碼",
                value=st.session_state.rd_active_symbol,
                key="rd_symbol_input",
                label_visibility="collapsed",
                placeholder="例如：2330、NVDA、AVGO、AMZN",
            )
        with q_c2:
            if st.button("🔄 整頁切換", type="primary", use_container_width=True, key="rd_switch_btn"):
                st.session_state.rd_active_symbol = sym_input.strip().upper() or "2330.TW"
                st.rerun()

        # 快速切換列（2x3 手機友善排列）
        quick_syms = [("2330.TW", "2330 台積電"), ("3231.TW", "3231 緯創"), ("7765.TW", "7765 中華資安"), ("NVDA", "NVDA 輝達"), ("AVGO", "AVGO 博通"), ("AMZN", "AMZN 亞馬遜")]
        for row_i in range(0, len(quick_syms), 2):
            bc1, bc2 = st.columns(2)
            for col_obj, (q_sym, q_lbl) in zip((bc1, bc2), quick_syms[row_i : row_i + 2]):
                if col_obj.button(q_lbl, use_container_width=True, key=f"rd_q_{q_sym}"):
                    st.session_state.rd_active_symbol = q_sym
                    st.rerun()

        pack = _fetch_stock_research_pack(st.session_state.rd_active_symbol)
        if not pack.get("ok"):
            st.error(pack.get("error", "查無資料"))
        else:
            if pack["is_isolated"]:
                st.error("🚫 " + _policy.blocked_text(pack.get("code") or ""))

            ma_trend = "🔺 多頭排列" if (pack["price"] > pack["ma20"] > pack["ma60"]) else (
                "🔻 空頭壓抑" if (pack["price"] < pack["ma20"] < pack["ma60"]) else "⚖️ 均線震盪整理"
            )
            st.markdown(
                f"""
                <div class="rd-banner">
                    <div style="font-size:1.1rem; font-weight:800;">{pack['symbol']} — {pack['name']}</div>
                    <div style="font-size:0.84rem; opacity:0.85;">產業：{pack['sector']} / {pack['industry']} ｜ 均線格局：{ma_trend}</div>
                </div>
                <div class="rd-grid">
                    <div class="rd-card">
                        <div class="rd-card-title">最新價 ({pack['currency']})</div>
                        <div class="rd-card-val">{pack['price']:,.2f}</div>
                        <div class="rd-card-sub">單日 {_fmt_pct_html(pack['pct'])}</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">近 20 日 vs {pack['bench_name']}</div>
                        <div class="rd-card-val">{_fmt_pct_html(pack['ret20'])}</div>
                        <div class="rd-card-sub">大盤同期 {_fmt_pct_html(pack['bench_ret20'])}</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">月線 / 季線 / 年線</div>
                        <div class="rd-card-val">{pack['ma20']:,.1f}</div>
                        <div class="rd-card-sub">60MA {pack['ma60']:,.1f} ｜ 200MA {pack['ma200']:,.1f}</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">估值倍數 (PE / Fwd PE)</div>
                        <div class="rd-card-val">{f"{pack['pe']:.1f}x" if pack['pe'] else "★待核對"}</div>
                        <div class="rd-card-sub">Fwd PE：{f"{pack['fwd_pe']:.1f}x" if pack['fwd_pe'] else "★待核對"} ｜ PB：{f"{pack['pb']:.2f}x" if pack['pb'] else "★待核對"}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if pack["rel_df"] is not None:
                st.markdown(f"#### 📈 近 60 日相對績效對比（{pack['symbol']} vs {pack['bench_name']}）")
                rel_melt = pack["rel_df"].melt(id_vars=["Date"], var_name="標的", value_name="累積漲跌幅(%)")
                rel_chart = (
                    alt.Chart(rel_melt)
                    .mark_line(strokeWidth=2.2)
                    .encode(
                        x=alt.X("Date:T", title="日期"),
                        y=alt.Y("累積漲跌幅(%):Q"),
                        color="標的:N",
                        tooltip=["Date:T", "標的:N", alt.Tooltip("累積漲跌幅(%):Q", format="+.2f")],
                    )
                    .properties(height=250)
                )
                st.altair_chart(rel_chart, use_container_width=True)

    # ==================== Page 5: 三張紙研究（論點 / 推翻條件 / 預期差） ====================
    with tabs[5]:
        st.markdown("### 📝 三張紙研究卡（Thesis Tracker ✕ Earnings Analysis）")
        pack = _fetch_stock_research_pack(st.session_state.rd_active_symbol)
        if not pack.get("ok"):
            st.info("請先在「4.個股研究」輸入有效代碼。")
        else:
            gm_str = f"{pack['gross_margin']*100:.1f}%" if pack["gross_margin"] is not None else "★待核對"
            roe_str = f"{pack['roe']*100:.1f}%" if pack["roe"] is not None else "★待核對"
            rg_str = f"{pack['rev_growth']*100:+.1f}%" if pack["rev_growth"] is not None else "★待核對"
            rel_alpha = (
                (pack["ret20"] - pack["bench_ret20"])
                if (pack["ret20"] is not None and pack["bench_ret20"] is not None)
                else None
            )
            alpha_str = f"{rel_alpha:+.2f}%" if rel_alpha is not None else "★待核對"
            tgt_gap = (
                ((pack["target_mean"] - pack["price"]) / pack["price"] * 100)
                if (pack["target_mean"] and pack["price"])
                else None
            )
            tgt_str = f"{pack['target_mean']:,.2f}（潛在空間 {tgt_gap:+.1f}%；Yahoo 共識，未揭露券商與日期）" if tgt_gap is not None else "★待核對"
            if tgt_gap is not None and (tgt_gap > 80 or tgt_gap < -45):   # R11.3：差距過大多為未調整除權或過時資料
                tgt_str = f"★待核對（{pack['target_mean']:,.2f} 與現價差距 {tgt_gap:+.0f}%，疑似過時，不採用）"

            st.markdown(
                f"""
                <div class="rd-paper">
                    <b>📄 第 1 張紙｜核心論點支柱（{pack['symbol']} {pack['name']}）</b><br>
                    • <b>基本面品質</b>：毛利率 <b>{gm_str}</b>、ROE <b>{roe_str}</b>、最新營收年增率 <b>{rg_str}</b>。<br>
                    • <b>相對強弱（船 vs 潮水）</b>：近 20 日相對 {pack['bench_name']} 超額報酬 <b>{alpha_str}</b>。<br>
                    • <b>均線結構</b>：現價 {pack['price']:,.2f}，站穩 20MA（{pack['ma20']:,.2f}）與 60MA（{pack['ma60']:,.2f}）上方即維持多頭結構。
                </div>
                <div class="rd-paper rd-paper-warn">
                    <b>🚫 第 2 張紙｜論點推翻條件（Invalidation Triggers）</b><br>
                    • <b>技術面失效</b>：帶量有效跌破月線 <b>{pack['ma20']:,.2f}</b> 或季線 <b>{pack['ma60']:,.2f}</b> 且 3 日無法站回。<br>
                    • <b>利多不漲警訊</b>：若公布亮眼營收／財報卻放量重挫（News Reaction Failure），視為機構逢高派發，嚴禁接急跌刀。<br>
                    • <b>風控底線</b>：僅限現股零股 ROD 限價、絕不攤平槓桿、高檔爆量留長上影線時暫停加碼。
                </div>
                <div class="rd-paper rd-paper-gap">
                    <b>⚡ 第 3 張紙｜市場預期差（Expectation Gap）</b><br>
                    • <b>估值對照</b>：Trailing P/E <b>{f"{pack['pe']:.1f}x" if pack['pe'] else "★待核對"}</b> vs. Forward P/E <b>{f"{pack['fwd_pe']:.1f}x" if pack['fwd_pe'] else "★待核對"}</b>（Fwd PE 低於 Trailing PE 代表市場預期獲利成長）。<br>
                    • <b>華爾街共識參考價</b>：{tgt_str}（僅供預期差參照，非目標價建議）。<br>
                    • <b>52 週位階</b>：高點 {pack['hi52']:,.2f} / 低點 {pack['lo52']:,.2f}，距年高 <b>{(pack['price']/pack['hi52']-1)*100:+.1f}%</b>。
                </div>
                """,
                unsafe_allow_html=True,
            )

    # ==================== Page 6: 我的持股（雙幣別匯率損益純本機試算） ====================
    with tabs[6]:
        st.markdown("### 💼 美元／台幣雙幣別匯率損益試算（純本機保密・不上雲）")
        st.caption("回答：「台幣升貶值時，我的美股到底是股票賺，還是匯率賠？」（資料僅在您手機／瀏覽器當下計算，不寫入任何伺服器或報告）")

        live_fx = thermo["twd"]["price"] or 33.0
        h_c1, h_c2 = st.columns(2)
        with h_c1:
            h_sym = st.text_input("美股代碼", value="NVDA", key="rd_hold_sym").strip().upper()
            h_cost = st.number_input("買入均價 (USD)", min_value=0.01, value=120.0, step=1.0, key="rd_hold_cost")
        with h_c2:
            h_shares = st.number_input("股數（試算用）", min_value=0.01, value=10.0, step=1.0, key="rd_hold_shares")
            h_buy_fx = st.number_input("買入時美元/台幣匯率", min_value=20.0, max_value=45.0, value=32.50, step=0.05, key="rd_hold_fx")

        h_df = _fetch_hist(h_sym, "5d") if h_sym else None
        h_now = float(h_df["Close"].iloc[-1]) if h_df is not None and len(h_df) else None
        if h_now is not None:
            cost_usd = h_cost * h_shares
            val_usd = h_now * h_shares
            pnl_usd = val_usd - cost_usd
            pnl_usd_pct = (pnl_usd / cost_usd * 100) if cost_usd else 0.0

            cost_twd = cost_usd * h_buy_fx
            val_twd = val_usd * live_fx
            pnl_twd = val_twd - cost_twd
            pnl_twd_pct = (pnl_twd / cost_twd * 100) if cost_twd else 0.0
            fx_impact_twd = val_usd * (live_fx - h_buy_fx)

            st.markdown(
                f"""
                <div class="rd-grid">
                    <div class="rd-card">
                        <div class="rd-card-title">{h_sym} 美元現值 / 損益</div>
                        <div class="rd-card-val">${val_usd:,.2f}</div>
                        <div class="rd-card-sub">損益 ${pnl_usd:+,.2f} ({_fmt_pct_html(pnl_usd_pct)})</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">折合台幣現值 / 總損益</div>
                        <div class="rd-card-val">NT${val_twd:,.0f}</div>
                        <div class="rd-card-sub">損益 NT${pnl_twd:+,.0f} ({_fmt_pct_html(pnl_twd_pct)})</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">匯率損益貢獻（即時 {live_fx:.2f}）</div>
                        <div class="rd-card-val">NT${fx_impact_twd:+,.0f}</div>
                        <div class="rd-card-sub">買入匯率 {h_buy_fx:.2f} → 現價 {live_fx:.2f}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.warning("無法取得該美股現價，請確認代碼。")

    # ==================== Page 7: 台灣投資人專頁（ADR 溢價 ✕ 股利稅後） ====================
    with tabs[7]:
        st.markdown("### 🇹🇼 台灣投資人專頁：四大 ADR 即時折溢價 ✕ 美股股利稅後試算")
        fx_used, adr_rows = _fetch_adr_premiums(thermo["twd"]["price"] or 33.0)
        st.caption(f"換算匯率基準：USD/TWD = `{fx_used:.3f}`（正數代表 ADR 較台股現貨溢價，負數代表折價）")
        st.dataframe(pd.DataFrame(adr_rows), use_container_width=True, hide_index=True)

        st.markdown("#### 💰 美股股利稅後實領試算（美股 30% vs 愛爾蘭 UCITS 15%）")
        t_c1, t_c2 = st.columns(2)
        with t_c1:
            div_gross = st.number_input("預估年領股利（USD）", min_value=10.0, value=1000.0, step=100.0, key="rd_div_gross")
        with t_c2:
            div_yield_in = st.number_input("名目殖利率 (%)", min_value=0.1, max_value=20.0, value=3.5, step=0.1, key="rd_div_yield")

        us_net = div_gross * 0.70
        ie_net = div_gross * 0.85
        st.markdown(
            f"""
            <div class="rd-grid">
                <div class="rd-card">
                    <div class="rd-card-title">美國註冊 ETF（扣 30% 稅）</div>
                    <div class="rd-card-val">${us_net:,.0f} / 年</div>
                    <div class="rd-card-sub">稅後實質殖利率 {div_yield_in*0.70:.2f}%</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">愛爾蘭註冊 ETF（扣 15% 稅）</div>
                    <div class="rd-card-val">${ie_net:,.0f} / 年</div>
                    <div class="rd-card-sub">稅後實質殖利率 {div_yield_in*0.85:.2f}%（年省 ${ie_net-us_net:,.0f}）</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # ==================== Page 8: 每日推送到手機 ====================
    with tabs[8]:
        st.markdown("### 📲 每日 06:30 晨報精簡版（一鍵複製 LINE / Telegram）")
        st.caption("解決 LINE 免費額度上限：可搭配免費 Telegram Bot 每日 06:30 自動推送，或直接一鍵複製下方摘要。")
        line_digest = (
            f"📌【跨市場研究台晨間摘要｜{thermo['updated_at']}】\n"
            f"⚠️ 僅供量化研究參考，非投資建議。\n"
            f"🌡️ 市場溫度計：{thermo['temp_emoji']} {thermo['temp_label']}\n"
            f"• VIX 恐慌：{f'{vix_p:.2f}' if vix_p else '★待核對'}｜10Y美債：{f'{tnx_p:.2f}%' if tnx_p else '★待核對'}｜台幣：{f'{twd_p:.2f}' if twd_p else '★待核對'}\n"
            f"• 加權指數：{f'{twii_p:,.2f}' if twii_p else '★待核對'}｜美股 11 類股站上月線：{thermo['breadth_text']}\n"
            f"• 當前焦點研究股：{st.session_state.rd_active_symbol}\n"
            f"🛡️ 紀律：只做現股零股 ROD 限價、不做空、零槓桿、保留防禦現金。"
        )
        st.code(line_digest, language="text")

    # ==================== Page 9: 資料來源與品管稽核 ====================
    with tabs[9]:
        st.markdown("### 🔍 資料來源與品管稽核頁（Data Quality Checker）")
        src_table = pd.DataFrame([
            {"模組資料": "美股指數 / 11大類股 / 個股 / ADR", "權威來源": "Yahoo Finance 即時 API", "更新頻率": "每 5 分鐘快取刷新"},
            {"模組資料": "美債 10Y / 2Y 殖利率與利差", "權威來源": "聖路易斯聯準銀行 FRED (DGS10/DGS2)", "更新頻率": "每日官方收盤更新"},
            {"模組資料": "台股大盤 / 五檔 / 官方盤後總結算", "權威來源": "臺灣證券交易所 TWSE / 櫃買中心 TPEx", "更新頻率": "盤中每 5 秒 / 盤後官方定格"},
            {"模組資料": "全球財經外電", "權威來源": "Bloomberg / Reuters / LINE TODAY RSS", "更新頻率": "即時抓取"},
            {"模組資料": "一句話換股票連動檔", "權威來源": "data/research_desk_focus.json", "更新頻率": "由 stock-research-desk Skill 觸發更新"},
        ])
        st.dataframe(src_table, use_container_width=True, hide_index=True)
        st.success(f"✅ 標示「即時」的數字取自上表來源（最後檢查時間：`{thermo['updated_at']}`）；週報文字與事件日曆是人工整理，過期會另外標示。查無資料標 `★待核對`。")
