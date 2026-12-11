"""V10.28 行動即時籌碼與三竹微觀決策中心（手機單手優先・iOS/Android 雙平台・局部刷新不閃爍）.

整合設計優勢：
- 吸納《股市籌碼K線》優點：首屏一秒定多空防線雷達卡、主副圖垂直時間軸對齊互動圖、雙排緊湊自選股卡片（SVG Sparkline）、族群熱力格。
- 吸納《三竹股市》優點：上下五檔掛單量能與委買賣比例條、盤中增量逐筆／分時成交明細（支援只看大單高亮）。
- 完整保留本系統 V10.27 既有核心：TWSE/TPEx 即時報價引擎、2.0x ATR 防插針防守線、永久禁區（3443/3037/3374/5274）與風險隔離（2314/76101）攔截、00631L 禁加碼攤平提醒、資料缺失一律標註 ★待核對（絕不捏造）。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from typing import Any, Callable

_REPO_ROOT = str(Path(__file__).resolve().parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

from ui_mobile import (
    init_mobile_state,
    inject_mobile_css,
    refresh_ticks_if_due,
    render_aligned_chip_chart,
    render_live_radar_header,
    render_live_tick_tape,
    render_orderbook_depth_card,
    render_sector_heatmap_cards,
    render_watchlist_cards,
    render_elliott_wave_panel,
    safe_segmented_control,
)

TAIPEI_TZ = timezone(timedelta(hours=8))
RESTRICTED_CODES = {"3443", "3037", "3374", "5274"}
ISOLATED_CODES = {"2314", "76101"}

DEFAULT_MOBILE_UNIVERSE: list[tuple[str, str]] = [
    ("2330.TW", "台積電"),
    ("2454.TW", "聯發科"),
    ("2317.TW", "鴻海"),
    ("2382.TW", "廣達"),
    ("2308.TW", "台達電"),
    ("3017.TW", "奇鋐"),
    ("2603.TW", "長榮"),
    ("2881.TW", "富邦金"),
    ("0050.TW", "元大台灣50"),
    ("0056.TW", "元大高股息"),
]

SECTOR_GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    ("晶圓代工", [("2330.TW", "2330 台積電"), ("2303.TW", "2303 聯電")]),
    ("AI 伺服器", [("2317.TW", "2317 鴻海"), ("2382.TW", "2382 廣達"), ("3231.TW", "3231 緯創")]),
    ("IC 設計", [("2454.TW", "2454 聯發科"), ("2379.TW", "2379 瑞昱"), ("3034.TW", "3034 聯詠")]),
    ("散熱電源", [("2308.TW", "2308 台達電"), ("3017.TW", "3017 奇鋐"), ("3324.TW", "3324 雙鴻")]),
    ("重電能源", [("1519.TW", "1519 華城"), ("1513.TW", "1513 中興電")]),
    ("航運族群", [("2603.TW", "2603 長榮"), ("2609.TW", "2609 陽明"), ("2615.TW", "2615 萬海")]),
    ("金控權值", [("2881.TW", "2881 富邦金"), ("2882.TW", "2882 國泰金"), ("2891.TW", "2891 中信金")]),
    ("高息／市值 ETF", [("0050.TW", "0050 台50"), ("0056.TW", "0056 高股息"), ("00878.TW", "00878 國泰高息")]),
]


def _clean_code(ticker: str) -> str:
    return str(ticker or "").strip().upper().replace(".TW", "").replace(".TWO", "")


def _to_yf_ticker(code: str, stock_names: dict[str, str]) -> str:
    c = _clean_code(code)
    if f"{c}.TWO" in stock_names:
        return f"{c}.TWO"
    if f"{c}.TW" in stock_names:
        return f"{c}.TW"
    if code.upper().endswith((".TW", ".TWO")):
        return code.upper()
    return f"{c}.TW" if c and c[0].isdigit() else c


@st.cache_data(ttl=1800, show_spinner=False)
def _fetch_twse_t86_latest_map() -> tuple[dict[str, dict[str, int]], str]:
    """抓取證交所最新一個交易日三大法人買賣超彙總（T86），失敗或查無回傳空字典."""
    now_tw = datetime.now(TAIPEI_TZ)
    headers = {"User-Agent": "Mozilla/5.0"}
    for offset in range(0, 7):
        dt = now_tw - timedelta(days=offset)
        if dt.weekday() >= 5:
            continue
        date_str = dt.strftime("%Y%m%d")
        url = f"https://www.twse.com.tw/rwd/zh/fund/T86?date={date_str}&selectType=ALLBUT0999&response=json"
        try:
            resp = requests.get(url, headers=headers, timeout=(2.0, 4.0))
            if resp.status_code != 200:
                continue
            payload = resp.json()
            if payload.get("stat") != "OK" or not payload.get("data"):
                continue
            fields = payload.get("fields", [])
            rows = payload.get("data", [])

            def _to_lots(val: Any) -> int:
                s = str(val or "0").replace(",", "").strip()
                try:
                    return int(round(float(s) / 1000.0))
                except Exception:
                    return 0

            # 欄位定位（容錯）
            idx_code = 0
            idx_foreign = next((i for i, f in enumerate(fields) if "外陸資買賣超" in f), 4)
            idx_trust = next((i for i, f in enumerate(fields) if "投信買賣超" in f), 10)
            idx_total = next((i for i, f in enumerate(fields) if "三大法人買賣超" in f), len(fields) - 1)

            result: dict[str, dict[str, int]] = {}
            for r in rows:
                if len(r) <= max(idx_code, idx_foreign, idx_trust, idx_total):
                    continue
                c = str(r[idx_code]).strip()
                result[c] = {
                    "foreign_lots": _to_lots(r[idx_foreign]),
                    "trust_lots": _to_lots(r[idx_trust]),
                    "total_lots": _to_lots(r[idx_total]),
                }
            if result:
                return result, f"{date_str[:4]}/{date_str[4:6]}/{date_str[6:]}"
        except Exception:
            continue
    return {}, "★待核對"


def _download_symbol_history_raw(yf_ticker: str) -> tuple[str, pd.DataFrame | None]:
    """純執行緒安全下載單一標的 6 個月日線（若台股 .TW 查無自動備援嘗試 .TWO 上櫃）."""
    candidates = [yf_ticker]
    if yf_ticker.upper().endswith(".TW"):
        candidates.append(yf_ticker[:-3] + ".TWO")
    for sym in candidates:
        try:
            hist = yf.Ticker(sym).history(period="6mo")
            if hist is not None and not hist.empty and len(hist) >= 10:
                return sym, hist
        except Exception:
            continue
    return yf_ticker, None


def _compute_history_pack_from_df(hist: pd.DataFrame | None, resolved_ticker: str) -> dict[str, Any]:
    """純確定性計算日線指標、防守線（20MA / 2.0x ATR）與副圖量價欄位（不觸及 Streamlit 狀態）."""
    empty_pack = {
        "df": None,
        "defense_price": None,
        "target_price": None,
        "spark": [],
        "prev_close": None,
        "last_close": None,
        "resolved_ticker": resolved_ticker,
    }
    if hist is None or hist.empty or len(hist) < 10:
        return empty_pack
    try:
        h = hist.copy()
        if isinstance(h.columns, pd.MultiIndex):
            h.columns = h.columns.get_level_values(0)

        df = h[["Open", "High", "Low", "Close", "Volume"]].dropna().copy()
        df = df[df["Close"] > 0]
        if len(df) < 10:
            return empty_pack

        df["ma5"] = df["Close"].rolling(5, min_periods=3).mean()
        df["ma20"] = df["Close"].rolling(20, min_periods=10).mean()
        df["ma60"] = df["Close"].rolling(60, min_periods=30).mean()

        hl = df["High"] - df["Low"]
        hc = (df["High"] - df["Close"].shift()).abs()
        lc = (df["Low"] - df["Close"].shift()).abs()
        tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
        df["atr14"] = tr.rolling(14, min_periods=7).mean()

        ema12 = df["Close"].ewm(span=12, adjust=False).mean()
        ema26 = df["Close"].ewm(span=26, adjust=False).mean()
        dif = ema12 - ema26
        macd = dif.ewm(span=9, adjust=False).mean()
        df["dif"] = dif
        df["macd"] = macd
        df["osc"] = dif - macd

        df["volume_lots"] = (df["Volume"] / 1000.0).round(0)
        day_range = (df["High"] - df["Low"]).replace(0, np.nan)
        clv = (((df["Close"] - df["Low"]) - (df["High"] - df["Close"])) / day_range).fillna(0.0)
        df["signed_flow_lots"] = (clv * df["volume_lots"]).round(0)

        out_df = pd.DataFrame(
            {
                "date": [idx.strftime("%y/%m/%d") for idx in df.index],
                "open": df["Open"].values,
                "high": df["High"].values,
                "low": df["Low"].values,
                "close": df["Close"].values,
                "ma5": df["ma5"].values,
                "ma20": df["ma20"].values,
                "ma60": df["ma60"].values,
                "volume_lots": df["volume_lots"].values,
                "signed_flow_lots": df["signed_flow_lots"].values,
                "dif": df["dif"].values,
                "macd": df["macd"].values,
                "osc": df["osc"].values,
            }
        )

        last_close = float(df["Close"].iloc[-1])
        prev_close = float(df["Close"].iloc[-2]) if len(df) >= 2 else last_close
        ma20_val = float(df["ma20"].iloc[-1]) if pd.notna(df["ma20"].iloc[-1]) else last_close * 0.96
        atr_val = float(df["atr14"].iloc[-1]) if pd.notna(df["atr14"].iloc[-1]) else last_close * 0.025
        atr_floor = max(0.01, last_close - 2.0 * atr_val)

        defense_price = round(min(ma20_val, atr_floor) if ma20_val > last_close else max(ma20_val, atr_floor), 2)
        recent_high = float(df["High"].tail(30).max())
        target_price = round(max(recent_high, defense_price * 1.08), 2)
        spark = [round(float(x), 2) for x in df["Close"].tail(12).tolist()]

        return {
            "df": out_df,
            "defense_price": defense_price,
            "target_price": target_price,
            "spark": spark,
            "prev_close": prev_close,
            "last_close": last_close,
            "ma5": float(df["ma5"].iloc[-1]) if pd.notna(df["ma5"].iloc[-1]) else None,
            "ma20": ma20_val,
            "resolved_ticker": resolved_ticker,
        }
    except Exception:
        return empty_pack


@st.cache_data(ttl=240, show_spinner=False)
def _load_symbol_history_pack(yf_ticker: str) -> dict[str, Any]:
    """快取載入單一個股歷史日線（主執行緒安全快取介面）."""
    resolved, hist = _download_symbol_history_raw(yf_ticker)
    return _compute_history_pack_from_df(hist, resolved)


@st.cache_data(ttl=120, show_spinner=False)
def _fetch_intraday_bar_tape(yf_ticker: str) -> list[dict]:
    """當非盤中或尚無逐筆增量時，以最近 5 分 K 真實量價做為分時量能參考."""
    try:
        candidates = [yf_ticker]
        if yf_ticker.upper().endswith(".TW"):
            candidates.append(yf_ticker[:-3] + ".TWO")
        df = None
        for sym in candidates:
            tmp = yf.Ticker(sym).history(period="1d", interval="5m")
            if tmp is not None and not tmp.empty:
                df = tmp
                break
        if df is None or df.empty:
            return []
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        rows = []
        for idx, r in df.tail(15).iloc[::-1].iterrows():
            vol_lots = int(round(float(r.get("Volume", 0)) / 1000.0))
            if vol_lots <= 0:
                continue
            c = float(r.get("Close", 0))
            o = float(r.get("Open", c))
            side = "外盤偏多" if c >= o else "內盤偏空"
            rows.append(
                {
                    "time": idx.strftime("%H:%M"),
                    "price": c,
                    "side": side,
                    "vol": vol_lots,
                }
            )
        return rows
    except Exception:
        return []


@st.cache_data(ttl=120, show_spinner=False)
def _fetch_sector_heatmap_snapshot() -> list[dict]:
    """平行抓取台股 8 大核心族群代表股近 2 日報酬，產出族群熱力格."""
    all_tickers = [t for _, members in SECTOR_GROUPS for t, _ in members]

    def _one_pct(tk: str) -> tuple[str, float | None]:
        try:
            h = yf.Ticker(tk).history(period="5d")
            if h is None or len(h) < 2:
                return tk, None
            if isinstance(h.columns, pd.MultiIndex):
                h.columns = h.columns.get_level_values(0)
            c0 = float(h["Close"].iloc[-2])
            c1 = float(h["Close"].iloc[-1])
            if c0 <= 0:
                return tk, None
            return tk, round(((c1 - c0) / c0) * 100.0, 2)
        except Exception:
            return tk, None

    pct_map: dict[str, float | None] = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for tk, val in ex.map(_one_pct, all_tickers):
            pct_map[tk] = val

    sectors_out = []
    for sec_name, members in SECTOR_GROUPS:
        valid = [(lbl, pct_map.get(tk)) for tk, lbl in members if pct_map.get(tk) is not None]
        if not valid:
            sectors_out.append(
                {
                    "name": sec_name,
                    "pct_change": None,
                    "flow_tag": "★待核對",
                    "leader": members[0][1],
                }
            )
            continue
        avg_pct = round(sum(p for _, p in valid) / len(valid), 2)
        best_leader, _ = max(valid, key=lambda x: x[1])
        flow_tag = "資金流入" if avg_pct >= 0.8 else ("相對抗跌" if avg_pct >= 0 else ("短線整理" if avg_pct > -1.0 else "資金流出"))
        sectors_out.append(
            {
                "name": sec_name,
                "pct_change": avg_pct,
                "flow_tag": flow_tag,
                "leader": best_leader,
            }
        )
    return sectors_out


def _build_initial_watchlist(
    favorites: list[str],
    stock_names: dict[str, str],
) -> list[dict]:
    """整合使用者既有自選股與預設權值清單（自動排除永久禁區）."""
    seen: set[str] = set()
    ordered: list[tuple[str, str]] = []

    for fav in favorites or []:
        c = _clean_code(fav)
        if not c or not c[0].isdigit() or c in RESTRICTED_CODES or c in seen:
            continue
        seen.add(c)
        yf_tk = _to_yf_ticker(fav, stock_names)
        name = stock_names.get(yf_tk, stock_names.get(c, c))
        ordered.append((yf_tk, name))

    for yf_tk, name in DEFAULT_MOBILE_UNIVERSE:
        c = _clean_code(yf_tk)
        if c in seen or c in RESTRICTED_CODES:
            continue
        seen.add(c)
        ordered.append((yf_tk, name))

    items: list[dict] = []
    for yf_tk, name in ordered[:10]:
        c = _clean_code(yf_tk)
        items.append(
            {
                "code": c,
                "yf_ticker": yf_tk,
                "name": name,
                "price": None,
                "pct_change": None,
                "tags": ["載入中"],
                "spark_prices": [],
                "status_label": "",
            }
        )
    return items


def _record_live_tick_delta(code: str, twse_live: dict | None) -> None:
    """於盤中即時刷新時記錄真實增量成交張數與內外盤研判."""
    if not twse_live or not twse_live.get("is_trading"):
        return
    lots = int(twse_live.get("lots", 0))
    px = float(twse_live.get("match_price", 0.0))
    if lots <= 0 or px <= 0:
        return

    prev_map = st.session_state.setdefault("mc_prev_lots", {})
    tape_map = st.session_state.setdefault("mc_tick_tape", {})
    prev_lots = prev_map.get(code)
    prev_map[code] = lots

    if prev_lots is None or lots <= prev_lots:
        return

    delta = lots - prev_lots
    ask_prices = twse_live.get("ask_prices") or []
    bid_prices = twse_live.get("bid_prices") or []
    best_ask = ask_prices[0] if ask_prices else 0.0
    best_bid = bid_prices[0] if bid_prices else 0.0

    if best_ask > 0 and px >= best_ask:
        side = "外盤"
    elif best_bid > 0 and px <= best_bid:
        side = "內盤"
    else:
        side = "外盤" if px >= float(twse_live.get("yesterday_close", px)) else "內盤"

    tape = tape_map.setdefault(code, [])
    tape.insert(
        0,
        {
            "time": twse_live.get("time") or datetime.now(TAIPEI_TZ).strftime("%H:%M:%S"),
            "price": px,
            "side": side,
            "vol": delta,
        },
    )
    tape_map[code] = tape[:25]


def render_mobile_chip_hub_mode(
    fetch_twse_realtime_fn: Callable[[str], dict | None],
    stock_names: dict[str, str],
    tw_favorites: list[str] | None = None,
) -> None:
    """第 14 大主導覽介面：📱 行動即時籌碼決策室（籌碼K線 × 三竹五檔 × 局部刷新）."""
    inject_mobile_css()

    st.markdown(
        '<div class="mc-disclaimer">'
        '⚠️ <b>僅供量化研究參考，非投資建議，最終決策由使用者自行負責。</b>'
        '全面嚴守「不建議做空、不建議放空、不建議當沖、零槓桿」底線，缺失數據一律標註 ★待核對。'
        '</div>',
        unsafe_allow_html=True,
    )

    initial_wl = _build_initial_watchlist(tw_favorites or [], stock_names)
    default_code = initial_wl[0]["code"] if initial_wl else "2330"
    init_mobile_state(default_code=default_code, initial_watchlist=initial_wl)

    # 頂部快速代號切換與局部刷新開關（手機雙欄緊湊列）
    c_in, c_ctl = st.columns([1.35, 1.0])
    with c_in:
        custom_in = st.text_input(
            "輸入台股代號（如 2330 / 0050）",
            value=st.session_state["mc_selected_code"],
            key="mc_quick_code_input",
            label_visibility="collapsed",
            placeholder="輸入台股代號如 2330",
        )
    with c_ctl:
        if st.button("🔎 切換標的", use_container_width=True, key="mc_btn_switch_code"):
            new_c = _clean_code(custom_in)
            if new_c:
                st.session_state["mc_selected_code"] = new_c
                # 若尚未在清單內則加入自訂檢視列（禁區股仍會於雷達頂部紅框攔截）
                if not any(x["code"] == new_c for x in st.session_state["mc_watchlist"]):
                    yf_tk = _to_yf_ticker(new_c, stock_names)
                    st.session_state["mc_watchlist"].insert(
                        0,
                        {
                            "code": new_c,
                            "yf_ticker": yf_tk,
                            "name": stock_names.get(yf_tk, stock_names.get(new_c, new_c)),
                            "price": None,
                            "pct_change": None,
                            "tags": ["自訂檢視"],
                            "spark_prices": [],
                            "status_label": "",
                        },
                    )
                st.session_state["mc_last_tick_pull_ts"] = 0.0
                st.rerun()

    # 判斷是否在台股盤中（09:00-13:35）作為自動刷新預設參考
    now_tw = datetime.now(TAIPEI_TZ)
    in_market_hours = (now_tw.weekday() < 5) and ("08:55" <= now_tw.strftime("%H:%M") <= "13:40")

    r_ctl1, r_ctl2 = st.columns([1.25, 1.0])
    with r_ctl1:
        live_auto = st.toggle(
            "⏱️ 局部即時自動刷新 (10秒)",
            value=in_market_hours,
            key="mc_live_auto_toggle",
        )
    with r_ctl2:
        manual_refresh = st.button("🔄 立即局部刷新", use_container_width=True, key="mc_btn_manual_refresh")

    t86_map, t86_date = _fetch_twse_t86_latest_map()

    def _pull_live_watchlist(wl: list[dict]) -> list[dict]:
        """平行刷新自選股即時價與歷史防線標籤（執行緒隔離：不於背景執行緒操作 st.session_state）."""

        # 先於主執行緒從快取取得歷史封包，避免背景執行緒缺少 ScriptRunContext 警告
        hist_cache_map: dict[str, dict[str, Any]] = {}
        for item in wl:
            c = item["code"]
            yf_tk = item.get("yf_ticker") or _to_yf_ticker(c, stock_names)
            hist_cache_map[c] = _load_symbol_history_pack(yf_tk)

        def _fetch_live_only(item: dict) -> tuple[dict, dict | None]:
            row = dict(item)
            c = row["code"]
            hist_pack = hist_cache_map.get(c, {})
            yf_tk = hist_pack.get("resolved_ticker") or row.get("yf_ticker") or _to_yf_ticker(c, stock_names)
            row["yf_ticker"] = yf_tk

            twse_live = fetch_twse_realtime_fn(yf_tk)
            if (not twse_live or twse_live.get("match_price", 0) <= 0) and yf_tk.upper().endswith(".TW"):
                twse_live_otc = fetch_twse_realtime_fn(yf_tk[:-3] + ".TWO")
                if twse_live_otc and twse_live_otc.get("match_price", 0) > 0:
                    twse_live = twse_live_otc
                    row["yf_ticker"] = yf_tk[:-3] + ".TWO"

            if twse_live and twse_live.get("match_price", 0) > 0:
                px = float(twse_live["match_price"])
                y_close = float(twse_live.get("yesterday_close") or hist_pack.get("prev_close") or px)
                pct = round(((px - y_close) / y_close) * 100.0, 2) if y_close > 0 else 0.0
                row["name"] = twse_live.get("name") or row["name"]
                row["price"] = px
                row["pct_change"] = pct
                row["status_label"] = twse_live.get("status_label", "")
                row["twse_live"] = twse_live
            elif hist_pack.get("last_close"):
                px = float(hist_pack["last_close"])
                y_close = float(hist_pack.get("prev_close") or px)
                pct = round(((px - y_close) / y_close) * 100.0, 2) if y_close > 0 else 0.0
                row["price"] = px
                row["pct_change"] = pct
                row["status_label"] = "⚪ 日線收盤參考"
                row["twse_live"] = None

            spark = list(hist_pack.get("spark") or [])
            if row.get("price") and spark:
                spark = spark[:-1] + [float(row["price"])]
            row["spark_prices"] = spark

            tags: list[str] = []
            def_px = hist_pack.get("defense_price")
            if row.get("price") and def_px:
                dist = ((float(row["price"]) - float(def_px)) / float(def_px)) * 100.0
                if dist < 0:
                    tags.append("破防守警戒")
                elif dist <= 1.8:
                    tags.append("近防守線")
                else:
                    tags.append("站穩防線")

            inst_rec = t86_map.get(c)
            if inst_rec:
                tot = inst_rec["total_lots"]
                if tot > 0:
                    tags.append(f"法人+{tot:,}張")
                elif tot < 0:
                    tags.append(f"法人{tot:,}張")
            elif hist_pack.get("ma5") and hist_pack.get("ma20"):
                tags.append("多頭排列" if hist_pack["ma5"] >= hist_pack["ma20"] else "整理偏弱")

            row["tags"] = tags[:2] if tags else ["資料待核對"]
            return row, twse_live

        with ThreadPoolExecutor(max_workers=5) as ex:
            results = list(ex.map(_fetch_live_only, wl))

        # 回到主執行緒安全寫入 st.session_state 盤中逐筆增量
        updated_rows: list[dict] = []
        for row, twse_live in results:
            if twse_live:
                _record_live_tick_delta(row["code"], twse_live)
            updated_rows.append(row)
        return updated_rows

    if manual_refresh or st.session_state.get("mc_last_tick_pull_ts") is None:
        refresh_ticks_if_due(_pull_live_watchlist, min_interval_sec=0.0, force=True)

    # === 區塊 A：頂部首屏雷達卡 ＋ 主副圖對齊圖表 ＋ 三竹五檔／逐筆 ===
    def _render_top_section() -> None:
        sel_code = st.session_state["mc_selected_code"]
        cur_check = next((x for x in st.session_state["mc_watchlist"] if x["code"] == sel_code), None)
        need_force = cur_check is not None and cur_check.get("price") is None
        refresh_ticks_if_due(_pull_live_watchlist, min_interval_sec=8.0, force=need_force)
        wl = st.session_state["mc_watchlist"]
        cur = next((x for x in wl if x["code"] == sel_code), None)
        if cur is None:
            yf_tk = _to_yf_ticker(sel_code, stock_names)
            cur = {
                "code": sel_code,
                "yf_ticker": yf_tk,
                "name": stock_names.get(yf_tk, stock_names.get(sel_code, sel_code)),
                "price": None,
                "pct_change": None,
                "tags": [],
                "spark_prices": [],
                "status_label": "",
            }

        yf_tk = cur.get("yf_ticker") or _to_yf_ticker(sel_code, stock_names)
        hist_pack = _load_symbol_history_pack(yf_tk)
        twse_live = cur.get("twse_live") or fetch_twse_realtime_fn(yf_tk)
        if twse_live:
            _record_live_tick_delta(sel_code, twse_live)

        render_live_radar_header(
            symbol_info=cur,
            defense_price=hist_pack.get("defense_price"),
            target_price=hist_pack.get("target_price"),
            updated_at=st.session_state["mc_last_tick_str"],
            status_label=cur.get("status_label", ""),
        )

        # 顯示官方三大法人（T86）摘要
        inst_rec = t86_map.get(sel_code)
        if inst_rec:
            st.caption(
                f"🏦 證交所三大法人（{t86_date}）：外資 {inst_rec['foreign_lots']:+,} 張 ｜ "
                f"投信 {inst_rec['trust_lots']:+,} 張 ｜ 合計 {inst_rec['total_lots']:+,} 張"
            )
        else:
            st.caption(f"🏦 證交所三大法人（{t86_date}）：★待核對（上櫃／ETF 或非營業日）")

        render_aligned_chip_chart(
            history_df=hist_pack.get("df"),
            defense_price=hist_pack.get("defense_price"),
            live_price=cur.get("price"),
            key_prefix=f"mc_chart_{sel_code}",
        )

        # 三竹股市微觀區：五檔掛單 ＋ 逐筆明細（折疊不佔首屏）
        bids = list(zip(twse_live.get("bid_prices", []), twse_live.get("bid_vols", []))) if twse_live else []
        asks = list(zip(twse_live.get("ask_prices", []), twse_live.get("ask_vols", []))) if twse_live else []

        tab_depth, tab_tape, tab_ew = st.tabs(["📊 三竹五檔量能", "⚡ 逐筆／分時大單", "🌊 艾略特波浪結構"])
        with tab_depth:
            render_orderbook_depth_card(bids=bids, asks=asks)
        with tab_tape:
            live_tape = st.session_state.get("mc_tick_tape", {}).get(sel_code, [])
            tape_to_show = live_tape if live_tape else _fetch_intraday_bar_tape(yf_tk)
            render_live_tick_tape(ticks=tape_to_show, big_lot_threshold=50, key_prefix=f"mc_tape_{sel_code}")
        with tab_ew:
            render_elliott_wave_panel(history_df=hist_pack.get("df"), key_prefix=f"mc_ew_{sel_code}")

    # === 區塊 B：底部拇指分頁（自選股雙排卡片 ＋ 族群熱力格） ===
    def _render_bottom_section() -> None:
        tab_wl, tab_sec = st.tabs(["📱 自選股緊湊卡片", "🔥 族群資金熱力格"])
        with tab_wl:
            picked = render_watchlist_cards(
                watchlist=st.session_state["mc_watchlist"],
                selected_code=st.session_state["mc_selected_code"],
                key_prefix="mc_wl_main",
            )
            if picked and picked != st.session_state["mc_selected_code"]:
                st.session_state["mc_selected_code"] = picked
                st.session_state["mc_quick_code_input"] = picked
                st.rerun()
        with tab_sec:
            st.caption("台股 8 大核心族群代表股平均漲跌幅與領漲指標（紅漲綠跌）")
            sectors = _fetch_sector_heatmap_snapshot()
            render_sector_heatmap_cards(sectors)

    if hasattr(st, "fragment") and live_auto:
        @st.fragment(run_every=10)
        def _live_top_fragment() -> None:
            _render_top_section()

        @st.fragment(run_every=15)
        def _live_bottom_fragment() -> None:
            _render_bottom_section()

        _live_top_fragment()
        st.write("")
        _live_bottom_fragment()
    else:
        _render_top_section()
        st.write("")
        _render_bottom_section()
