"""V11.12.0 R13.7 彭博平替 10 頁跨市場宏觀研究台（週報雷達 → 天氣 → 潮水 → 船）.

設計原則（Quiet Precision Terminal v2.0 + Taste-Design）：
1. 100% 手機 RWD 與亮暗雙主題適配：全站採用 CSS auto-fit 響應式網格與 CSS 設計變數，對比達 WCAG AA ≥ 4.5:1。
2. 全 10 頁即時連線與零捏造（data-quality-checker）：Yahoo Finance / FRED / TWSE 即時抓取，缺失嚴格標註 ★待核對；
   FRED 逾時時自動備援 Yahoo Finance (^TNX / 2YY=F) 並明確標示資料源。
3. 全互動 Plotly 動態圖表：10Y/2Y 殖利率曲線、10Y-2Y 利差、11 大類股強弱輪動、個股均線與相對績效、雙幣損益拆解、ADR 折溢價與節稅複利。
4. 硬性風控底線：台股紅漲綠跌；僅限現股零股 ROD 限價、不做空、零槓桿；已下市代號（2314）不給買賣點；絕不硬編個人持股張數。
5. 支援「一句話換股票 Skill」：讀取 research_desk_focus.json / data/research_desk_focus.json 自動連動最新指定研究標的。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import logging
import math
from pathlib import Path
import time
from typing import Any

import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

from desk_ui import macro_desk_ui as _mdui
from desk_ui import news_hub as _nh
from desk_ui import policy as _policy

try:
    from macro_weekly_radar import (
        fetch_global_weekly_radar_snapshot,
        get_live_macro_events,
        render_global_weekly_radar_panel,
    )
except Exception:
    fetch_global_weekly_radar_snapshot = None
    get_live_macro_events = None
    render_global_weekly_radar_panel = None

logging.getLogger("yfinance").setLevel(logging.CRITICAL)

BASE_DIR = Path(__file__).resolve().parent
TAIPEI_TZ = timezone(timedelta(hours=8))
REFRESH_REVISION = "11120-r154"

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


def _is_dark_mode() -> bool:
    try:
        ud = st.session_state.get("user_data", {})
        if isinstance(ud, dict):
            return "深空曜石" in str(ud.get("ui_theme", ""))
    except Exception:
        pass
    return False


def _safe_float(val: Any, default: float | None = None) -> float | None:
    if val is None or isinstance(val, bool):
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
                data = json.loads(focus_file.read_text(encoding="utf-8"))
                data["_path"] = str(focus_file.relative_to(BASE_DIR))
                return data
            except Exception:
                pass
    return {"symbol": "2330.TW", "updated_at": "", "note": "", "_path": ""}


def _inject_research_desk_css() -> None:
    st.markdown(
        """
        <style>
        /* Research Desk 亮暗雙主題 RWD 卡片系統（零左側粗色條） */
        .rd-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 0.6rem;
            width: 100%;
            margin-bottom: 0.85rem;
            box-sizing: border-box;
        }
        .rd-card {
            background: var(--qt-surface, #FFFFFF);
            border: 1px solid var(--qt-line, #E2E5E9);
            border-radius: 11px;
            padding: 0.8rem 0.95rem;
            box-sizing: border-box;
            min-width: 0;
            word-break: break-word;
            box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
        }
        .rd-card-title {
            font-size: 0.78rem;
            color: var(--qt-ink-2, #4A5460);
            font-weight: 600;
            margin-bottom: 0.28rem;
            line-height: 1.25;
        }
        .rd-card-val {
            font-size: 1.2rem;
            font-weight: 700;
            color: var(--qt-ink, #14171A);
            font-family: "JetBrains Mono", ui-monospace, monospace;
            font-variant-numeric: tabular-nums;
            line-height: 1.25;
            margin-bottom: 0.18rem;
        }
        .rd-card-sub {
            font-size: 0.76rem;
            color: var(--qt-ink-2, #4A5460);
            line-height: 1.38;
        }
        .rd-banner {
            background: var(--qt-surface, #FFFFFF);
            border-radius: 12px;
            padding: 0.95rem 1.15rem;
            margin-bottom: 0.8rem;
            border: 1px solid var(--qt-line, #E2E5E9);
            color: var(--qt-ink, #14171A);
            line-height: 1.55;
            word-break: break-word;
            box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
        }
        .rd-paper {
            background: var(--qt-surface, #FFFFFF);
            border: 1px solid var(--qt-line, #E2E5E9);
            border-radius: 12px;
            padding: 0.95rem 1.1rem;
            margin-bottom: 0.75rem;
            color: var(--qt-ink, #14171A);
            line-height: 1.65;
            word-break: break-word;
            box-shadow: 0 1px 2px rgba(20, 23, 26, 0.04);
        }
        .rd-paper-head {
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 8px;
            padding-bottom: 8px;
            margin-bottom: 8px;
            border-bottom: 1px solid var(--qt-line, #E2E5E9);
            font-weight: 800;
            font-size: 0.95rem;
        }
        .rd-up { color: var(--qt-up, #C8233F) !important; font-weight: 700; }
        .rd-dn { color: var(--qt-dn, #047857) !important; font-weight: 700; }
        .rd-flat { color: var(--qt-ink-2, #4A5460) !important; font-weight: 700; }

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
                padding: 0.65rem 0.72rem !important;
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
    for attempt in range(2):
        try:
            df = yf.Ticker(symbol).history(period=period)
            if df is None or df.empty:
                if attempt == 0:
                    time.sleep(0.25)
                    continue
                return None
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            df["Close"] = pd.to_numeric(df["Close"], errors="coerce")
            df = df.dropna(subset=["Close"])
            if not df.empty:
                return df
        except Exception:
            if attempt == 0:
                time.sleep(0.25)
    return None


@st.cache_data(ttl=240, show_spinner=False)
def _fetch_hist(symbol: str, period: str = "1y") -> pd.DataFrame | None:
    return _fetch_hist_raw(symbol, period=period)


@st.cache_data(ttl=300, show_spinner=False)
def _fetch_fred_series(series_id: str) -> pd.Series | None:
    """免費免 Key 抓取 FRED 公開 CSV（例如 DGS10、DGS2），3.5 秒逾時保護避免卡住畫面。"""
    try:
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=3.5)
        if r.status_code != 200 or len(r.text) < 50:
            return None
        df = pd.read_csv(StringIO(r.text))
        date_col = df.columns[0]
        val_col = df.columns[1]
        df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
        df[val_col] = pd.to_numeric(df[val_col], errors="coerce")
        df = df.dropna().set_index(date_col)
        return df[val_col].tail(260)
    except Exception:
        return None


def _normalize_date_index(idx: pd.Index) -> pd.DatetimeIndex:
    """將任意含時區／跨夏令時間的日期索引轉為純日期 DatetimeIndex，避免混用時區引發錯誤。"""
    return pd.to_datetime([str(x)[:10] for x in idx], errors="coerce")


@st.cache_data(ttl=240, show_spinner=False)
def _fetch_yield_curve_pack() -> dict[str, Any]:
    """取得 10Y 與 2Y 美債殖利率曲線（優先 FRED 官方；逾時則自動備援 Yahoo Finance ^TNX / 2YY=F）。"""
    dgs10 = _fetch_fred_series("DGS10")
    dgs2 = _fetch_fred_series("DGS2") if dgs10 is not None else None
    if dgs10 is not None and dgs2 is not None and not dgs10.empty and not dgs2.empty:
        ydf = pd.concat([dgs10.rename("10Y美債"), dgs2.rename("2Y美債")], axis=1).dropna()
        if not ydf.empty:
            ydf["10Y-2Y利差"] = ydf["10Y美債"] - ydf["2Y美債"]
            return {
                "ok": True,
                "source": "FRED 官方 (DGS10 / DGS2)",
                "is_fallback": False,
                "last_date": str(ydf.index[-1])[:10],
                "ydf": ydf,
            }

    # 自動備援：Yahoo Finance ^TNX (10Y) 與 2YY=F (2Y 期貨殖利率)
    fetched_y = _batch_fetch_hist(["^TNX", "2YY=F"], "1y")
    t10_df = fetched_y.get("^TNX")
    t2_df = fetched_y.get("2YY=F")
    if t10_df is not None and t2_df is not None and not t10_df.empty and not t2_df.empty:
        s10 = t10_df["Close"].copy()
        s2 = t2_df["Close"].copy()
        s10.index = _normalize_date_index(s10.index)
        s2.index = _normalize_date_index(s2.index)
        s10 = s10[~s10.index.duplicated(keep="last")]
        s2 = s2[~s2.index.duplicated(keep="last")]
        ydf = pd.concat([s10.rename("10Y美債"), s2.rename("2Y美債")], axis=1).dropna()
        if not ydf.empty:
            ydf["10Y-2Y利差"] = ydf["10Y美債"] - ydf["2Y美債"]
            return {
                "ok": True,
                "source": "Yahoo Finance 即時備援 (^TNX / 2YY=F)",
                "is_fallback": True,
                "last_date": str(ydf.index[-1])[:10],
                "ydf": ydf,
            }
    return {"ok": False, "source": "★待核對", "is_fallback": True, "last_date": "★待核對", "ydf": None}


_DEFAULT_FETCH_HIST_RAW = _fetch_hist_raw


def _batch_fetch_hist(symbols: list[str], period: str = "1y") -> dict[str, pd.DataFrame | None]:
    """分批極速抓取多檔標的日線（每批 ≤10 檔避免 Yahoo 節流）；單元測試替換 _fetch_hist_raw 時自動改走測試掛鉤。"""
    results: dict[str, pd.DataFrame | None] = {}
    if _fetch_hist_raw is _DEFAULT_FETCH_HIST_RAW and len(symbols) >= 2:
        for i in range(0, len(symbols), 10):
            chunk = symbols[i : i + 10]
            try:
                batch = yf.download(chunk, period=period, group_by="ticker", progress=False, threads=True)
                if batch is not None and not batch.empty and isinstance(batch.columns, pd.MultiIndex):
                    lvl0 = set(batch.columns.get_level_values(0))
                    for sym in chunk:
                        if sym in lvl0:
                            sub = batch[sym].copy()
                            if "Close" in sub.columns:
                                sub["Close"] = pd.to_numeric(sub["Close"], errors="coerce")
                                sub = sub.dropna(subset=["Close"])
                                if not sub.empty:
                                    results[sym] = sub
            except Exception:
                pass

    missing = [s for s in symbols if results.get(s) is None]
    if missing:
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {s: ex.submit(_fetch_hist_raw, s, period) for s in missing}
            for s, fut in futs.items():
                try:
                    results[s] = fut.result(timeout=10)
                except Exception:
                    results[s] = None
    return results


@st.cache_data(ttl=240, show_spinner=False)
def _fetch_market_thermometer() -> dict[str, Any]:
    """第 1–3 頁共用：市場溫度計（VIX + S&P500/加權 200MA 乖離 + 11 類股站上 20MA 寬度 + 近 60 日大宗商品序列）。"""
    core_syms = ["^VIX", "^GSPC", "^TWII", "^TNX", "DX-Y.NYB", "TWD=X", "GC=F", "CL=F"]
    syms = core_syms + [s for s, _ in SECTOR_ETFS]
    results = _batch_fetch_hist(syms, "1y")

    def _snap(sym: str) -> dict[str, Any]:
        df = results.get(sym)
        if df is None or len(df) < 2:
            return {
                "price": None,
                "pct": None,
                "ma200_gap": None,
                "above_ma20": None,
                "ret5": None,
                "ret20": None,
                "last_date": "★待核對",
            }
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
            "pct": round(pct, 2) if pct is not None else None,
            "ma200_gap": round(ma200_gap, 2) if ma200_gap is not None else None,
            "above_ma20": (last >= ma20) if ma20 else None,
            "ret5": round(ret5, 2) if ret5 is not None else None,
            "ret20": round(ret20, 2) if ret20 is not None else None,
            "last_date": str(c.index[-1])[:10],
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
                "收盤": round(sp["price"], 2) if sp["price"] is not None else None,
                "單日%": sp["pct"],
                "5日%": sp["ret5"],
                "20日%": sp["ret20"],
                "站上月線": "✅" if sp["above_ma20"] else ("❌" if sp["above_ma20"] is False else "★待核對"),
                "資料日": sp["last_date"],
            }
        )

    breadth_pct = (above_cnt / valid_sec * 100.0) if valid_sec else None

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

    # 60 日大宗商品與美元歸一化走勢（給第 2 頁用）
    macro_norm_df = None
    series_map = {}
    for sym, label in (("DX-Y.NYB", "美元指數 DXY"), ("GC=F", "黃金期貨"), ("CL=F", "WTI 原油")):
        df_s = results.get(sym)
        if df_s is not None and len(df_s) >= 10:
            s = df_s["Close"].tail(60).copy()
            s.index = _normalize_date_index(s.index)
            s = s[~s.index.duplicated(keep="last")]
            series_map[label] = s
    if len(series_map) >= 2:
        joined = pd.concat(series_map, axis=1).ffill().dropna()
        if len(joined) >= 5:
            macro_norm_df = (joined / joined.iloc[0] - 1.0) * 100.0

    all_dates = [
        d
        for d in (
            vix["last_date"],
            gspc["last_date"],
            twii["last_date"],
            tnx["last_date"],
            dxy["last_date"],
            twd["last_date"],
        )
        if d and d != "★待核對"
    ]
    live_core_cnt = sum(1 for x in (vix, gspc, twii, tnx, dxy, twd, gold, oil) if x["price"] is not None)

    return {
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S CST"),
        "latest_trade_date": max(all_dates) if all_dates else "★待核對",
        "live_core_cnt": live_core_cnt,
        "total_core_cnt": len(core_syms),
        "valid_sec_cnt": valid_sec,
        "total_sec_cnt": len(SECTOR_ETFS),
        "score": score,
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
        "macro_norm_df": macro_norm_df,
    }


@st.cache_data(ttl=240, show_spinner=False)
def _fetch_adr_premiums(fx_fallback: float | None = None) -> tuple[float | None, bool, list[dict[str, Any]]]:
    """批次極速抓取四大台股 ADR 與現貨，計算即時折溢價（回傳 fx_rate, fx_is_live, rows）。"""
    all_syms = ["TWD=X"] + [p["adr"] for p in ADR_PAIRS] + [p["tw"] for p in ADR_PAIRS]
    fetched = _batch_fetch_hist(all_syms, "5d")

    fx_df = fetched.get("TWD=X")
    if fx_df is not None and len(fx_df):
        fx_rate: float | None = float(fx_df["Close"].iloc[-1])
        fx_is_live = True
    elif fx_fallback is not None:
        fx_rate = float(fx_fallback)
        fx_is_live = True
    else:
        fx_rate = None
        fx_is_live = False

    rows = []
    for item in ADR_PAIRS:
        adr_df = fetched.get(item["adr"])
        tw_df = fetched.get(item["tw"])
        adr_p = float(adr_df["Close"].iloc[-1]) if adr_df is not None and len(adr_df) else None
        adr_pct = (
            (float(adr_df["Close"].iloc[-1]) / float(adr_df["Close"].iloc[-2]) - 1) * 100
            if adr_df is not None and len(adr_df) >= 2
            else None
        )
        tw_p = float(tw_df["Close"].iloc[-1]) if tw_df is not None and len(tw_df) else None
        implied_twd = (adr_p * fx_rate / item["ratio"]) if (adr_p is not None and fx_rate is not None) else None
        prem = ((implied_twd - tw_p) / tw_p * 100) if (implied_twd is not None and tw_p) else None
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
    return fx_rate, fx_is_live, rows


@st.cache_data(ttl=240, show_spinner=False)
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
    ma5_s = c.rolling(5).mean()
    ma20_s = c.rolling(20).mean()
    ma60_s = c.rolling(60).mean()
    ma5 = float(ma5_s.iloc[-1]) if len(c) >= 5 else last
    ma20 = float(ma20_s.iloc[-1]) if len(c) >= 20 else last
    ma60 = float(ma60_s.iloc[-1]) if len(c) >= 60 else last
    ma200 = float(c.rolling(200).mean().iloc[-1]) if len(c) >= 200 else float(c.mean())
    hi52 = float(c.max())
    lo52 = float(c.min())
    ret20 = (last / float(c.iloc[-21]) - 1) * 100 if len(c) >= 21 else None
    ret60 = (last / float(c.iloc[-61]) - 1) * 100 if len(c) >= 61 else None

    ma_df = pd.DataFrame({"Close": c, "MA5": ma5_s, "MA20": ma20_s, "MA60": ma60_s}).tail(60)

    bench_ret20 = None
    bench_ret60 = None
    rel_df = None
    if bench_df is not None and len(bench_df) >= 21:
        bc = bench_df["Close"]
        bench_ret20 = (float(bc.iloc[-1]) / float(bc.iloc[-21]) - 1) * 100
        if len(bc) >= 61:
            bench_ret60 = (float(bc.iloc[-1]) / float(bc.iloc[-61]) - 1) * 100
        s1 = c.tail(60).copy()
        s2 = bc.tail(60).copy()
        s1.index = _normalize_date_index(s1.index)
        s2.index = _normalize_date_index(s2.index)
        s1 = s1[~s1.index.duplicated(keep="last")]
        s2 = s2[~s2.index.duplicated(keep="last")]
        joined = pd.concat([s1.rename(sym), s2.rename(bench_name)], axis=1).dropna()
        if len(joined) >= 5:
            joined[sym] = (joined[sym] / joined[sym].iloc[0] - 1) * 100
            joined[bench_name] = (joined[bench_name] / joined[bench_name].iloc[0] - 1) * 100
            rel_df = joined.reset_index().rename(columns={"index": "Date"})

    # yfinance 殖利率正規化（新版有時已為百分比，例如 2.35 代表 2.35%）
    raw_dy = _safe_float(info.get("dividendYield"))
    div_yield_pct = (raw_dy * 100.0 if raw_dy < 0.25 else raw_dy) if (raw_dy is not None and raw_dy >= 0) else None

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
        "last_date": str(c.index[-1])[:10],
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
        "ma_df": ma_df,
        "rel_df": rel_df,
        "pe": _safe_float(info.get("trailingPE")),
        "fwd_pe": _safe_float(info.get("forwardPE")),
        "pb": _safe_float(info.get("priceToBook")),
        "gross_margin": _safe_float(info.get("grossMargins")),
        "roe": _safe_float(info.get("returnOnEquity")),
        "rev_growth": _safe_float(info.get("revenueGrowth")),
        "div_yield_pct": div_yield_pct,
        "target_mean": _safe_float(info.get("targetMeanPrice")),
        "is_restricted": code_clean in RESTRICTED_CODES,
        "is_isolated": code_clean in ISOLATED_CODES,
        "code": code_clean,
        "updated_at": datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S CST"),
    }


def _clear_all_research_desk_caches() -> None:
    """清除全部 10 頁研究台快取，強制重新即時連線抓取。"""
    for fn in (
        fetch_global_weekly_radar_snapshot,
        _fetch_market_thermometer,
        _fetch_fred_series,
        _fetch_yield_curve_pack,
        _fetch_adr_premiums,
        _fetch_stock_research_pack,
        _fetch_hist,
    ):
        if fn is not None and hasattr(fn, "clear"):
            try:
                fn.clear()
            except Exception:
                pass


def render_research_desk_hub_mode() -> None:
    """渲染 V11.12.0 跨市場 10 頁宏觀研究台（週報雷達 → 天氣 → 潮水 → 船｜100% 即時互動版）。"""
    _inject_research_desk_css()
    dark = _is_dark_mode()

    top_c1, top_c2 = st.columns([2.6, 1.0])
    with top_c1:
        st.subheader("🏛️ 跨市場 10 頁宏觀研究台（週報雷達 → 天氣 → 潮水 → 船）")
    with top_c2:
        if st.button("🔄 一鍵刷新全 10 頁", use_container_width=True, key="rd_btn_refresh_all"):
            _clear_all_research_desk_caches()
            st.rerun()

    st.caption("⚠️ 僅供量化研究與流程示範，非投資建議；所有標示「即時」之數據皆連線抓取，缺失一律標註 ★待核對。")

    # 初始化研究焦點標的（可與「一句話換股票 Skill」連動）
    focus = _load_focus_symbol()
    if "rd_active_symbol" not in st.session_state:
        st.session_state.rd_active_symbol = focus.get("symbol", "2330.TW")

    with st.spinner("正在即時同步跨市場溫度計、11 大類股寬度與總經指標..."):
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

    vix_p = thermo["vix"]["price"]
    gspc_gap = thermo["gspc"]["ma200_gap"]
    twii_p = thermo["twii"]["price"]
    twii_pct = thermo["twii"]["pct"]
    tnx_p = thermo["tnx"]["price"]
    twd_p = thermo["twd"]["price"]

    # ==================== Page 0: 全球五維度即時週報雷達 ====================
    with tabs[0]:
        if render_global_weekly_radar_panel is not None:
            render_global_weekly_radar_panel()
        else:
            st.warning("⚠️ 尚未載入 `macro_weekly_radar.py`，請確認已完整上傳至根目錄。")

    # ==================== Page 1: 今日總覽（市場溫度計） ====================
    with tabs[1]:
        st.markdown(
            _mdui.thermometer_hero_html(
                thermo["temp_emoji"],
                thermo["temp_label"],
                thermo["temp_desc"],
                thermo["score"],
                breadth_text=thermo["breadth_text"],
                breadth_pct=thermo["breadth_pct"],
                vix_price=vix_p,
                updated_at=thermo["updated_at"],
                dark=dark,
            ),
            unsafe_allow_html=True,
        )

        st.markdown(
            f"""
            <div class="rd-grid cl-enter">
                <div class="rd-card">
                    <div class="rd-card-title">恐慌指數 (VIX) · {thermo['vix']['last_date']}</div>
                    <div class="rd-card-val">{f"{vix_p:.2f}" if vix_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(thermo['vix']['pct'])} ｜ &lt;20平靜 / &gt;25警戒</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">台灣加權指數 · {thermo['twii']['last_date']}</div>
                    <div class="rd-card-val">{f"{twii_p:,.2f}" if twii_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(twii_pct)}</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">S&P 500 距 200MA · {thermo['gspc']['last_date']}</div>
                    <div class="rd-card-val">{f"{gspc_gap:+.2f}%" if gspc_gap is not None else "★待核對"}</div>
                    <div class="rd-card-sub">長線多空趨勢分水嶺</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">美股 11 類股寬度</div>
                    <div class="rd-card-val">{thermo['breadth_text']}</div>
                    <div class="rd-card-sub">站上月線 (20MA) 家數</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">10 年美債殖利率 · {thermo['tnx']['last_date']}</div>
                    <div class="rd-card-val">{f"{tnx_p:.2f}%" if tnx_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(thermo['tnx']['pct'])}</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">美元／新台幣 · {thermo['twd']['last_date']}</div>
                    <div class="rd-card-val">{f"{twd_p:.2f}" if twd_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">33.00 整數防線監控</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown("#### 📅 近期全球總經與休市即時倒數（自動剔除已過期事件）")
        live_evs = get_live_macro_events(limit=4) if get_live_macro_events is not None else []
        st.markdown(_mdui.upcoming_events_html(live_evs, dark=dark), unsafe_allow_html=True)
        st.info("🛡️ **台股防禦紀律**：維持 25%～40% 防禦現金、只做現股零股 ROD 限價、絕不做空、不當沖、零槓桿。")

    # ==================== Page 2: 總經與利率（天氣） ====================
    with tabs[2]:
        st.markdown("### 🌦️ 總經與利率（先看天氣：借錢貴不貴？）")
        yc = _fetch_yield_curve_pack()

        if yc["ok"] and yc["ydf"] is not None:
            ydf = yc["ydf"]
            latest_10 = float(ydf["10Y美債"].iloc[-1])
            latest_2 = float(ydf["2Y美債"].iloc[-1])
            latest_sp = float(ydf["10Y-2Y利差"].iloc[-1])
            inv_state = "🔴 倒掛警戒（景氣衰退歷史前兆）" if latest_sp < 0 else "🟢 正斜率（正常曲線）"
            weather_plain = (
                "長短利差為負值（殖利率倒掛），債市反映緊縮或景氣放緩預期，高本益比成長股宜控管部位。"
                if latest_sp < 0
                else (
                    "10Y 美債殖利率站上 5.0% 高檔，借錢成本偏貴，科技股估值承壓但無倒掛衰退訊號。"
                    if latest_10 >= 5.0
                    else "殖利率曲線維持正斜率且利率受控，市場定價溫和，資金可回歸基本面與財報動能。"
                )
            )
            st.caption(f"📡 殖利率資料源：{yc['source']} ｜ 最新資料日：`{yc['last_date']}`")
            st.markdown(
                f"""
                <div class="rd-banner cl-enter">
                    <b>☁️ 白話天氣解讀</b>：{weather_plain}
                </div>
                <div class="rd-grid cl-enter">
                    <div class="rd-card">
                        <div class="rd-card-title">美國 10 年期公債</div>
                        <div class="rd-card-val">{latest_10:.2f}%</div>
                        <div class="rd-card-sub">長天期無風險利率基準</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">美國 2 年期公債</div>
                        <div class="rd-card-val">{latest_2:.2f}%</div>
                        <div class="rd-card-sub">最貼近 Fed 政策利率預期</div>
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

            yc_c1, yc_c2 = st.columns([1.2, 1.0])
            with yc_c1:
                fig_yc = _mdui.plotly_yield_curve_fig(ydf, source_label=yc["source"], dark=dark)
                if fig_yc is not None:
                    st.plotly_chart(fig_yc, width="stretch", config={"displayModeBar": False})
            with yc_c2:
                fig_sp = _mdui.plotly_yield_spread_fig(ydf, dark=dark)
                if fig_sp is not None:
                    st.plotly_chart(fig_sp, width="stretch", config={"displayModeBar": False})
        else:
            st.warning("⚠️ 暫時無法連線 FRED 或 Yahoo Finance 取得 10Y/2Y 殖利率曲線（★待核對）。")

        gold_p = thermo["gold"]["price"]
        oil_p = thermo["oil"]["price"]
        dxy_p = thermo["dxy"]["price"]
        st.markdown(
            f"""
            <div class="rd-grid cl-enter">
                <div class="rd-card">
                    <div class="rd-card-title">美元指數 (DXY) · {thermo['dxy']['last_date']}</div>
                    <div class="rd-card-val">{f"{dxy_p:.2f}" if dxy_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(thermo['dxy']['pct'])} ｜ 近 5 日 {_fmt_pct_html(thermo['dxy']['ret5'])}</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">國際黃金期貨 · {thermo['gold']['last_date']}</div>
                    <div class="rd-card-val">{f"${gold_p:,.1f}" if gold_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(thermo['gold']['pct'])} ｜ 近 5 日 {_fmt_pct_html(thermo['gold']['ret5'])}</div>
                </div>
                <div class="rd-card">
                    <div class="rd-card-title">WTI 原油期貨 · {thermo['oil']['last_date']}</div>
                    <div class="rd-card-val">{f"${oil_p:.2f}" if oil_p is not None else "★待核對"}</div>
                    <div class="rd-card-sub">單日 {_fmt_pct_html(thermo['oil']['pct'])} ｜ 近 5 日 {_fmt_pct_html(thermo['oil']['ret5'])}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if thermo.get("macro_norm_df") is not None:
            norm_df = thermo["macro_norm_df"]
            fig_comm = _nh.plotly_ma_chart_fig(
                norm_df,
                list(norm_df.columns),
                title="美元指數 × 黃金 × WTI 原油近 60 日累積漲跌對比（%）",
                y_suffix="%",
                dark=dark,
            )
            if fig_comm is not None:
                st.plotly_chart(fig_comm, width="stretch", config={"displayModeBar": False})

    # ==================== Page 3: 大盤與類股（潮水） ====================
    with tabs[3]:
        st.markdown("### 🌊 大盤與 11 大類股相對強弱（再看潮水往哪流）")
        sec_df = pd.DataFrame(thermo["sectors"])
        if not sec_df.empty:
            metric_choice = st.radio(
                "切換輪動排行週期",
                ["20日%", "5日%", "單日%"],
                horizontal=True,
                key="rd_sector_metric",
            )
            sec_sorted = sec_df.sort_values(by=metric_choice, ascending=False, na_position="last")
            valid_sec = sec_sorted.dropna(subset=[metric_choice])

            if len(valid_sec) >= 3:
                top3 = "、".join(f"{r['類股']} ({r[metric_choice]:+.1f}%)" for _, r in valid_sec.head(3).iterrows())
                bot3 = "、".join(f"{r['類股']} ({r[metric_choice]:+.1f}%)" for _, r in valid_sec.tail(3).iterrows())
                st.markdown(
                    f"""
                    <div class="rd-grid cl-enter">
                        <div class="rd-card">
                            <div class="rd-card-title">🔥 資金湧入前 3 強（{metric_choice}）</div>
                            <div class="rd-card-sub"><span class="rd-up">{top3}</span></div>
                        </div>
                        <div class="rd-card">
                            <div class="rd-card-title">❄️ 資金撤出後 3 弱（{metric_choice}）</div>
                            <div class="rd-card-sub"><span class="rd-dn">{bot3}</span></div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            fig_sec = _mdui.plotly_sector_rotation_fig(sec_sorted, metric_choice, dark=dark)
            if fig_sec is not None:
                st.plotly_chart(fig_sec, width="stretch", config={"displayModeBar": False})

            st.dataframe(sec_sorted, use_container_width=True, hide_index=True)
        else:
            st.info("暫時無法取得類股 ETF 數據（★待核對）。")

    # ==================== Page 4: 個股研究（船・一鍵換股） ====================
    with tabs[4]:
        st.markdown("### 🚢 個股研究（輸入代碼整頁換・對比大盤與類股）")
        st.caption("支援台股（如 `2330`、`3231`、`7765`、`6690`）與美股（如 `NVDA`、`AVGO`、`AMZN`、`MU`）；輸入後按 Enter 或點擊切換即可同步第 4、5 頁。")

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
            clicked_switch = st.button("🔄 整頁切換", type="primary", use_container_width=True, key="rd_switch_btn")

        clean_input = sym_input.strip().upper()
        if clicked_switch or (clean_input and clean_input != st.session_state.rd_active_symbol):
            st.session_state.rd_active_symbol = clean_input or "2330.TW"
            st.rerun()

        # 快速切換列（2x3 手機友善排列）
        quick_syms = [
            ("2330.TW", "2330 台積電"),
            ("3231.TW", "3231 緯創"),
            ("7765.TW", "7765 中華資安"),
            ("NVDA", "NVDA 輝達"),
            ("AVGO", "AVGO 博通"),
            ("AMZN", "AMZN 亞馬遜"),
        ]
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

            ma_trend = (
                "🔺 多頭排列（站上月線與季線）"
                if (pack["price"] > pack["ma20"] > pack["ma60"])
                else ("🔻 空頭壓抑（跌破月線與季線）" if (pack["price"] < pack["ma20"] < pack["ma60"]) else "⚖️ 均線震盪整理")
            )
            dy_str = f"{pack['div_yield_pct']:.2f}%" if pack.get("div_yield_pct") is not None else "★待核對"
            st.markdown(
                f"""
                <div class="rd-banner cl-enter">
                    <div style="font-size:1.12rem; font-weight:800;">{pack['symbol']} — {pack['name']}</div>
                    <div style="font-size:0.84rem; opacity:0.86;">
                        產業：{pack['sector']} / {pack['industry']} ｜ 均線格局：{ma_trend} ｜ 最新交易日：{pack['last_date']}
                    </div>
                </div>
                <div class="rd-grid cl-enter">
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
                        <div class="rd-card-title">估值與股息 (PE / 殖利率)</div>
                        <div class="rd-card-val">{f"{pack['pe']:.1f}x" if pack['pe'] else "★待核對"}</div>
                        <div class="rd-card-sub">Fwd PE：{f"{pack['fwd_pe']:.1f}x" if pack['fwd_pe'] else "★待核對"} ｜ 殖利率：{dy_str}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            st.markdown(
                _mdui.range_52w_bar_html(pack["price"], pack["lo52"], pack["hi52"], currency=pack["currency"], dark=dark),
                unsafe_allow_html=True,
            )

            ch_c1, ch_c2 = st.columns(2)
            with ch_c1:
                fig_ma = _nh.plotly_ma_chart_fig(
                    pack["ma_df"],
                    ["Close", "MA5", "MA20", "MA60"],
                    title=f"{pack['symbol']} 近 60 日價格與均線（MA5/20/60）",
                    dark=dark,
                )
                if fig_ma is not None:
                    st.plotly_chart(fig_ma, width="stretch", config={"displayModeBar": False})
            with ch_c2:
                fig_rel = _mdui.plotly_stock_relative_fig(pack["rel_df"], pack["symbol"], pack["bench_name"], dark=dark)
                if fig_rel is not None:
                    st.plotly_chart(fig_rel, width="stretch", config={"displayModeBar": False})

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
            tgt_str = (
                f"{pack['target_mean']:,.2f}（潛在空間 {tgt_gap:+.1f}%；Yahoo 共識，未揭露券商與日期）"
                if tgt_gap is not None
                else "★待核對"
            )
            if tgt_gap is not None and (tgt_gap > 80 or tgt_gap < -45):  # R11.3：差距過大多為未調整除權或過時資料
                tgt_str = f"★待核對（{pack['target_mean']:,.2f} 與現價差距 {tgt_gap:+.0f}%，疑似過時，不採用）"

            from_hi_str = f"{(pack['price'] / pack['hi52'] - 1) * 100:+.1f}%" if pack["hi52"] > 0 else "★待核對"
            ma_ok = pack["price"] >= pack["ma20"] and pack["price"] >= pack["ma60"]
            p1_badge = '<span class="nh-tone-pill nh-tone-bull">✅ 均線站穩</span>' if ma_ok else '<span class="nh-tone-pill nh-tone-warn">⚠️ 均線整理中</span>'
            p2_badge = '<span class="nh-tone-pill nh-tone-risk">🛡️ 嚴守停損紀律</span>'
            p3_badge = (
                '<span class="nh-tone-pill nh-tone-bull">📈 跑贏大盤</span>'
                if (rel_alpha is not None and rel_alpha > 0)
                else '<span class="nh-tone-pill nh-tone-neu">⚖️ 觀察預期差</span>'
            )

            st.markdown(
                _mdui.range_52w_bar_html(pack["price"], pack["lo52"], pack["hi52"], currency=pack["currency"], dark=dark),
                unsafe_allow_html=True,
            )

            st.markdown(
                f"""
                <div class="rd-paper cl-enter">
                    <div class="rd-paper-head">
                        <span>📄 第 1 張紙｜核心論點支柱（{pack['symbol']} {pack['name']}）</span>
                        {p1_badge}
                    </div>
                    • <b>基本面品質</b>：毛利率 <b>{gm_str}</b>、ROE <b>{roe_str}</b>、最新營收年增率 <b>{rg_str}</b>。<br>
                    • <b>相對強弱（船 vs 潮水）</b>：近 20 日相對 {pack['bench_name']} 超額報酬 <b>{alpha_str}</b>。<br>
                    • <b>均線結構</b>：現價 {pack['price']:,.2f}，月線 20MA（{pack['ma20']:,.2f}）與季線 60MA（{pack['ma60']:,.2f}）。
                </div>
                <div class="rd-paper cl-enter">
                    <div class="rd-paper-head">
                        <span>🚫 第 2 張紙｜論點推翻條件（Invalidation Triggers）</span>
                        {p2_badge}
                    </div>
                    • <b>技術面失效</b>：帶量有效跌破月線 <b>{pack['ma20']:,.2f}</b> 或季線 <b>{pack['ma60']:,.2f}</b> 且 3 日無法站回。<br>
                    • <b>利多不漲警訊</b>：若公布亮眼營收／財報卻放量重挫（News Reaction Failure），視為機構逢高派發，嚴禁接急跌刀。<br>
                    • <b>風控底線</b>：僅限現股零股 ROD 限價、絕不攤平槓桿、高檔爆量留長上影線時暫停加碼。
                </div>
                <div class="rd-paper cl-enter">
                    <div class="rd-paper-head">
                        <span>⚡ 第 3 張紙｜市場預期差（Expectation Gap）</span>
                        {p3_badge}
                    </div>
                    • <b>估值對照</b>：Trailing P/E <b>{f"{pack['pe']:.1f}x" if pack['pe'] else "★待核對"}</b> vs. Forward P/E <b>{f"{pack['fwd_pe']:.1f}x" if pack['fwd_pe'] else "★待核對"}</b>（Fwd PE 低於 Trailing PE 代表市場預期獲利成長）。<br>
                    • <b>華爾街共識參考價</b>：{tgt_str}（僅供預期差參照，非目標價建議）。<br>
                    • <b>52 週位階</b>：高點 {pack['hi52']:,.2f} / 低點 {pack['lo52']:,.2f}，距年高 <b>{from_hi_str}</b>。
                </div>
                """,
                unsafe_allow_html=True,
            )

    # ==================== Page 6: 我的持股（雙幣別匯率損益純本機試算） ====================
    with tabs[6]:
        st.markdown("### 💼 美元／台幣雙幣別匯率損益試算（純本機保密・不上雲）")
        st.caption("回答：「台幣升貶值時，我的美股到底是股票賺，還是匯率賠？」（資料僅在您瀏覽器當下計算，不寫入任何伺服器）")

        live_fx_raw = thermo["twd"]["price"]
        fx_is_live = live_fx_raw is not None
        live_fx = float(live_fx_raw) if fx_is_live else 33.0
        fx_tag = f"即時 {live_fx:.2f}" if fx_is_live else "★待核對（暫以 33.00 試算）"
        if not fx_is_live:
            st.warning("⚠️ 即時 USD/TWD 匯率目前★待核對，下方暫以 33.00 作為試算基準。")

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
            stock_pnl_twd = pnl_usd * h_buy_fx
            fx_impact_twd = val_usd * (live_fx - h_buy_fx)

            st.markdown(
                f"""
                <div class="rd-grid cl-enter">
                    <div class="rd-card">
                        <div class="rd-card-title">{h_sym} 美元現值 / 損益</div>
                        <div class="rd-card-val">${val_usd:,.2f}</div>
                        <div class="rd-card-sub">現價 ${h_now:,.2f} ｜ 損益 ${pnl_usd:+,.2f} ({_fmt_pct_html(pnl_usd_pct)})</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">股票價差貢獻（台幣）</div>
                        <div class="rd-card-val">NT${stock_pnl_twd:+,.0f}</div>
                        <div class="rd-card-sub">以買入匯率 {h_buy_fx:.2f} 換算</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">匯率波動貢獻（{fx_tag}）</div>
                        <div class="rd-card-val">NT${fx_impact_twd:+,.0f}</div>
                        <div class="rd-card-sub">{h_buy_fx:.2f} → {live_fx:.2f}</div>
                    </div>
                    <div class="rd-card">
                        <div class="rd-card-title">折合台幣現值 / 淨總損益</div>
                        <div class="rd-card-val">NT${val_twd:,.0f}</div>
                        <div class="rd-card-sub">總損益 NT${pnl_twd:+,.0f} ({_fmt_pct_html(pnl_twd_pct)})</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            dc_c1, dc_c2 = st.columns([1.2, 1.0])
            with dc_c1:
                fig_dc = _mdui.plotly_dual_currency_bar_fig(stock_pnl_twd, fx_impact_twd, pnl_twd, dark=dark)
                st.plotly_chart(fig_dc, width="stretch", config={"displayModeBar": False})
            with dc_c2:
                sens_rows = []
                for delta in (-2.0, -1.0, 0.0, 1.0, 2.0):
                    test_fx = round(live_fx + delta, 2)
                    t_pnl = val_usd * test_fx - cost_twd
                    t_pct = (t_pnl / cost_twd * 100.0) if cost_twd else 0.0
                    sens_rows.append(
                        {
                            "假設匯率": f"{test_fx:.2f}" + (" (現價)" if delta == 0 else ""),
                            "匯率損益(NT$)": f"{val_usd * (test_fx - h_buy_fx):+,.0f}",
                            "台幣總損益(NT$)": f"{t_pnl:+,.0f}",
                            "總報酬%": f"{t_pct:+.2f}%",
                        }
                    )
                st.caption("📐 匯率敏感度模擬（若台幣升貶 ±1～2 元）")
                st.dataframe(pd.DataFrame(sens_rows), use_container_width=True, hide_index=True)
        else:
            st.warning("無法取得該美股現價（★待核對），請確認代碼。")

    # ==================== Page 7: 台灣投資人專頁（ADR 溢價 ✕ 股利稅後） ====================
    with tabs[7]:
        st.markdown("### 🇹🇼 台灣投資人專頁：四大 ADR 即時折溢價 ✕ 美股股利稅後試算")
        fx_used, adr_fx_live, adr_rows = _fetch_adr_premiums(thermo["twd"]["price"])
        if fx_used is not None:
            st.caption(f"換算匯率基準：USD/TWD = `{fx_used:.3f}`（{'即時連線' if adr_fx_live else '★待核對'}；正數＝ADR 溢價，負數＝折價）")
        else:
            st.warning("⚠️ 無法取得即時 USD/TWD 匯率，ADR 折溢價標示為 ★待核對。")

        fig_adr = _mdui.plotly_adr_premium_fig(adr_rows, dark=dark)
        if fig_adr is not None:
            st.plotly_chart(fig_adr, width="stretch", config={"displayModeBar": False})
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
            <div class="rd-grid cl-enter">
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
        fig_tax = _mdui.plotly_tax_savings_fig(div_gross, years=10, dark=dark)
        st.plotly_chart(fig_tax, width="stretch", config={"displayModeBar": False})

    # ==================== Page 8: 每日推送到手機 ====================
    with tabs[8]:
        st.markdown("### 📲 每日 06:30 晨報精簡版（一鍵複製 LINE / Telegram）")
        st.caption("解決 LINE 免費額度上限：可搭配免費 Telegram Bot 每日 06:30 自動推送，或直接複製／下載下方即時晨報。")

        radar_snap = fetch_global_weekly_radar_snapshot() if fetch_global_weekly_radar_snapshot is not None else None
        tw_def_line = radar_snap["tw_light"] if radar_snap else "★待核對"
        next_ev_list = get_live_macro_events(limit=2) if get_live_macro_events is not None else []
        ev_line = (
            " ｜ ".join(f"{e['label']} {e['event']}({e.get('countdown', '')})" for e in next_ev_list)
            if next_ev_list
            else "無近期排定事件"
        )
        sec_df_p8 = pd.DataFrame(thermo["sectors"]).dropna(subset=["20日%"]).sort_values(by="20日%", ascending=False)
        top_sec_str = (
            f"{sec_df_p8.iloc[0]['類股']}({sec_df_p8.iloc[0]['20日%']:+.1f}%)" if not sec_df_p8.empty else "★待核對"
        )
        bot_sec_str = (
            f"{sec_df_p8.iloc[-1]['類股']}({sec_df_p8.iloc[-1]['20日%']:+.1f}%)" if not sec_df_p8.empty else "★待核對"
        )

        line_digest = (
            f"📌【跨市場研究台晨間摘要｜{thermo['updated_at']}】\n"
            f"⚠️ 僅供量化研究參考，非投資建議。\n"
            f"🌡️ 市場溫度計：{thermo['temp_emoji']} {thermo['temp_label']}\n"
            f"🛡️ 跨市防禦定調：{tw_def_line}\n"
            f"• VIX 恐慌：{f'{vix_p:.2f}' if vix_p is not None else '★待核對'}｜10Y美債：{f'{tnx_p:.2f}%' if tnx_p is not None else '★待核對'}｜台幣：{f'{twd_p:.2f}' if twd_p is not None else '★待核對'}\n"
            f"• 加權指數：{f'{twii_p:,.2f}' if twii_p is not None else '★待核對'}｜美股 11 類股站上月線：{thermo['breadth_text']}\n"
            f"• 類股最強／最弱（20日）：{top_sec_str} ／ {bot_sec_str}\n"
            f"• 近期關鍵時點：{ev_line}\n"
            f"• 當前焦點研究股：{st.session_state.rd_active_symbol}\n"
            f"🛡️ 紀律：只做現股零股 ROD 限價、不做空、零槓桿、保留防禦現金。"
        )
        st.code(line_digest, language="text")
        st.download_button(
            "📥 下載晨報純文字檔 (.txt)",
            data=line_digest.encode("utf-8"),
            file_name=f"macro_morning_brief_{datetime.now(TAIPEI_TZ).strftime('%Y%m%d')}.txt",
            mime="text/plain",
            key="rd_dl_brief_txt",
        )

    # ==================== Page 9: 資料來源與品管稽核 ====================
    with tabs[9]:
        st.markdown("### 🔍 資料來源與即時品管稽核頁（Data Quality Checker）")
        radar_snap_p9 = fetch_global_weekly_radar_snapshot() if fetch_global_weekly_radar_snapshot is not None else None
        yc_p9 = _fetch_yield_curve_pack()

        audit_checks: list[dict[str, Any]] = [
            {
                "name": "第 0 頁｜全球 9 大跨市場週報雷達",
                "status": "ok" if (radar_snap_p9 and radar_snap_p9["all_live"]) else ("warn" if (radar_snap_p9 and radar_snap_p9["live_count"] > 0) else "off"),
                "source": "Yahoo Finance 即時連線（每 3 分鐘自動快取）",
                "detail": (
                    f"已連線 {radar_snap_p9['live_count']}/{radar_snap_p9['total_count']} 項 · 最新市場日 {radar_snap_p9['latest_trade_date']}"
                    if radar_snap_p9
                    else "模組未載入"
                ),
            },
            {
                "name": "第 1 & 3 頁｜市場溫度計 ＋ 11 大類股",
                "status": "ok" if (thermo["live_core_cnt"] == thermo["total_core_cnt"] and thermo["valid_sec_cnt"] == thermo["total_sec_cnt"]) else ("warn" if thermo["live_core_cnt"] > 0 else "off"),
                "source": "Yahoo Finance 平行抓取（每 4 分鐘快取）",
                "detail": f"核心指標 {thermo['live_core_cnt']}/{thermo['total_core_cnt']} · 類股 ETF {thermo['valid_sec_cnt']}/{thermo['total_sec_cnt']} · 最新日 {thermo['latest_trade_date']}",
            },
            {
                "name": "第 2 頁｜美債 10Y / 2Y 殖利率曲線",
                "status": "ok" if (yc_p9["ok"] and not yc_p9["is_fallback"]) else ("warn" if yc_p9["ok"] else "off"),
                "source": yc_p9["source"],
                "detail": f"最新資料日 {yc_p9['last_date']}" + ("（FRED 逾時，已啟用 Yahoo 即時備援）" if yc_p9["ok"] and yc_p9["is_fallback"] else ""),
            },
            {
                "name": "第 4 & 5 頁｜焦點個股與連動設定檔",
                "status": "ok" if focus.get("_path") else "warn",
                "source": focus.get("_path") or "預設值 2330.TW（未偵測到 focus JSON）",
                "detail": f"目前研究標的：{st.session_state.rd_active_symbol}（可於第 4 頁隨時切換）",
            },
        ]
        st.markdown(_mdui.data_health_cards_html(audit_checks, dark=dark), unsafe_allow_html=True)

        src_table = pd.DataFrame([
            {"模組資料": "全球 9 大跨市資產（第 0 頁週報雷達）", "權威來源": "Yahoo Finance 即時日線與週線（含重試）", "更新頻率": "每 3 分鐘自動刷新／支援一鍵重抓"},
            {"模組資料": "美股指數 / 11大類股 / 個股 / 四大 ADR", "權威來源": "Yahoo Finance 平行 API", "更新頻率": "每 4 分鐘快取刷新"},
            {"模組資料": "美債 10Y / 2Y 殖利率與利差", "權威來源": "FRED 官方 (DGS10/DGS2) ＋ Yahoo (^TNX/2YY=F) 自動備援", "更新頻率": "每日官方更新／備援即時更新"},
            {"模組資料": "台股大盤 / 五檔 / 官方盤後總結算", "權威來源": "臺灣證券交易所 TWSE / 櫃買中心 TPEx", "更新頻率": "盤中每 5 秒 / 盤後官方定格"},
            {"模組資料": "全球財經外電與法說日曆", "權威來源": "Bloomberg / Reuters / LINE TODAY RSS ＋ 滾動時程表", "更新頻率": "即時抓取／過期自動過濾"},
        ])
        st.dataframe(src_table, use_container_width=True, hide_index=True)

        if st.button("🧹 清除全部研究台快取並立即重新稽核", use_container_width=True, key="rd_btn_audit_clear"):
            _clear_all_research_desk_caches()
            st.rerun()

        st.success(f"✅ 標示「即時」的數字取自上表來源（最後稽核時間：`{thermo['updated_at']}`）；已過期週報已收合至歷史存檔。查無資料一律標 `★待核對`。")
